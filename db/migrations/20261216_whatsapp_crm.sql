-- Optional, isolated review worker only. Baseline CRM including SMS and sequences.
begin;

-- The baseline requires email even for phone contacts. Remember whether this
-- migration relaxed it so rollback never tightens an already nullable column.
do $$
begin
  if exists (select 1 from pg_attribute where attrelid='public.crm_contacts'::regclass
             and attname='email' and attnotnull) then
    alter table public.crm_contacts add constraint crm_whatsapp_contact_address
      check (email is not null or nullif(btrim(phone),'') is not null);
    alter table public.crm_contacts alter column email drop not null;
  end if;
end $$;

-- Return no names, email, notes, booking references or conversation contents.
create or replace function public.whatsapp_caller(p_tenant uuid, p_phone text)
returns jsonb language plpgsql security invoker set search_path = public, pg_temp as $$
declare
  ids uuid[];
  named boolean;
  prior boolean;
begin
  if p_tenant is null or p_phone is null or p_phone !~ '^\+[1-9][0-9]{7,14}$' then
    raise exception 'Invalid caller scope';
  end if;
  -- Include legacy UK display formats. Never resolve a collision by picking
  -- the first record, even when one candidate is already in E.164 format.
  select array_agg(id) into ids from (
    select id from crm_contacts
    where tenant_id=p_tenant and phone is not null
      and regexp_replace(phone,'[[:space:]().-]','','g') in (
        p_phone, substr(p_phone,2), '00'||substr(p_phone,2),
        case when p_phone like '+44%' then '0'||substr(p_phone,4) end,
        case when p_phone like '+44%' then '+440'||substr(p_phone,4) end)
    limit 2
  ) candidates;
  if ids is null then return '{"state":"new"}'; end if;
  if cardinality(ids) <> 1 then return '{"state":"ambiguous"}'; end if;
  select nullif(btrim(name),'') is not null into named from crm_contacts
    where tenant_id=p_tenant and id=ids[1];
  select exists(select 1 from crm_activities where tenant_id=p_tenant and contact_id=ids[1]
    and activity_type='voice_call' and source_id like 'wa:%') into prior;
  return jsonb_build_object('state',case when prior then 'returning' else 'known' end,
                            'id',ids[1],'named',named);
end $$;

create or replace function public.whatsapp_enquiry(
  p_tenant uuid, p_phone text, p_expected uuid, p_call text, p_at timestamptz,
  p_name text, p_topics text[], p_task uuid)
returns text language plpgsql security invoker set search_path = public, pg_temp as $$
declare
  snapshot jsonb;
  target uuid;
  existing text;
  first_call boolean;
  origin text := 'wa:'||p_call;
begin
  if p_call is null or p_call !~ '^[0-9a-f]{64}$' or p_at is null
     or p_at > now() + interval '1 minute' or p_at < now() - interval '24 hours'
     or coalesce(cardinality(p_topics),0) not between 1 and 8
     or not (p_topics <@ array['pricing','availability','services','opening hours',
                               'location','quotation','booking','product information'])
     or (p_name is not null and p_name !~ '^[[:alpha:]][[:alpha:]''-]{1,39}$') then
    raise exception 'Invalid enquiry';
  end if;
  perform pg_advisory_xact_lock(hashtextextended(p_tenant::text||p_phone,0));
  if exists(select 1 from crm_activities where tenant_id=p_tenant
            and activity_type='voice_call' and source_id=origin and direction='inbound') then
    return 'duplicate';
  end if;
  snapshot := whatsapp_caller(p_tenant,p_phone);
  target := (snapshot->>'id')::uuid;
  if snapshot->>'state'='ambiguous' or target is distinct from p_expected then
    return 'unresolved';
  end if;
  first_call := target is null;
  if first_call then
    insert into crm_contacts(tenant_id,phone,name,first_seen_at,do_not_sequence)
      values(p_tenant,p_phone,p_name,p_at,true) returning id into target;
  else
    select nullif(btrim(name),'') into existing from crm_contacts
      where tenant_id=p_tenant and id=target for update;
    if not found or (p_name is not null and existing is not null
        and lower(split_part(existing,' ',1)) <> lower(p_name)) then
      return 'unresolved';
    end if;
  end if;
  -- Recheck after taking the row lock. Roll back a new contact too on conflict.
  if (whatsapp_caller(p_tenant,p_phone)->>'id')::uuid is distinct from target then
    raise exception 'Caller match changed';
  end if;
  insert into crm_activities(tenant_id,contact_id,activity_type,source_id,direction,subject,summary,occurred_at)
    values(p_tenant,target,'voice_call',origin,'inbound',
           case when first_call then 'WhatsApp enquiry · New prospect' else 'WhatsApp enquiry' end,
           'WhatsApp call about '||array_to_string(p_topics,', ')||'.',p_at);
  update crm_contacts set last_activity_at=greatest(last_activity_at,p_at), updated_at=now(),
    name=case when existing is null and snapshot->>'state'='returning' and p_name is not null
              then p_name else name end
    where tenant_id=p_tenant and id=target;
  if p_task is not null then
    update crm_tasks set contact_id=target, updated_at=now()
      where tenant_id=p_tenant and id=p_task and contact_id is null and source='whatsapp'
        and status='open' and starts_with(description,'Caller '||p_phone||' requested ');
  end if;
  return case when first_call then 'created' else 'linked' end;
end $$;

revoke all on function public.whatsapp_caller(uuid,text),
  public.whatsapp_enquiry(uuid,text,uuid,text,timestamptz,text,text[],uuid)
  from public,anon,authenticated;
grant execute on function public.whatsapp_caller(uuid,text),
  public.whatsapp_enquiry(uuid,text,uuid,text,timestamptz,text,text[],uuid)
  to service_role;
commit;
