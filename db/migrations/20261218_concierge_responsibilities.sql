-- Optional after Concierge chat. Install before enabling either worker switch.
begin;
create table if not exists public.concierge_requirement_policy (
  tenant_id uuid primary key references public.tenants(id) on delete cascade,
  user_id uuid not null,
  revision integer not null default 1,
  mode text not null check(mode in ('off','notify','draft','auto')),
  standing boolean not null default false,
  rules jsonb not null,
  check (mode <> 'off' or not standing)
);
create table if not exists public.concierge_responsibilities (
  id uuid primary key default gen_random_uuid(),
  tenant_id uuid not null references public.tenants(id) on delete cascade,
  user_id uuid not null,
  booking_id uuid not null,
  standing boolean not null default false,
  mode text not null check(mode in ('notify','draft','auto')),
  rules jsonb not null,
  status text not null default 'watching' check(status in
    ('watching','paused','draft','sending','uncertain','review','completed','cancelled','expired','escalated')),
  revision integer not null default 1,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  next_at timestamptz default now(),
  evidence jsonb not null default '{}',
  draft jsonb,
  sent integer not null default 0 check(sent between 0 and 3),
  last_sent timestamptz,
  contact_at timestamptz,
  contact_kind text,
  outcome text not null default 'Monitoring booking requirements',
  notice text,
  history jsonb not null default '[]',
  unique(tenant_id,booking_id),
  check (status='review' or (status in ('watching','draft','sending')) = (next_at is not null)),
  check ((status in ('draft','sending','uncertain')) = (draft is not null)),
  check (status <> 'completed' or evidence->>'result' is not distinct from 'complete')
);
create index if not exists responsibilities_due on public.concierge_responsibilities(next_at,id)
  where next_at is not null;
create index if not exists responsibilities_owner on public.concierge_responsibilities(tenant_id,user_id,updated_at desc);
alter table public.concierge_requirement_policy enable row level security;
alter table public.concierge_responsibilities enable row level security;
revoke all on public.concierge_requirement_policy,public.concierge_responsibilities from public,anon,authenticated;
grant select,insert,update on public.concierge_requirement_policy,public.concierge_responsibilities to service_role;

create or replace function public.record_responsibility() returns trigger
language plpgsql set search_path = pg_catalog, public as $$
begin
  if tg_op='INSERT' then
    if new.status <> 'watching' or new.sent <> 0 or not exists
      (select from public.bookings where id=new.booking_id and tenant_id=new.tenant_id and status='confirmed')
    then raise exception 'A confirmed booking in this business is required'; end if;
  else
    if (new.contact_at,new.contact_kind) is distinct from (old.contact_at,old.contact_kind)
       and (to_jsonb(new)-'contact_at'-'contact_kind') = (to_jsonb(old)-'contact_at'-'contact_kind')
       then return new; end if;
    if (new.id,new.tenant_id,new.user_id,new.booking_id,new.standing,new.created_at)
       is distinct from (old.id,old.tenant_id,old.user_id,old.booking_id,old.standing,old.created_at)
       or old.status in ('completed','cancelled','expired')
       or (old.status='sending' and new.status not in ('watching','review','uncertain'))
       or (old.status='uncertain' and new.status not in ('review','cancelled'))
       or (new.status='sending' and (old.status <> 'draft' or new.draft is distinct from old.draft))
       or (new.sent <> old.sent and (old.status not in ('sending','uncertain') or new.sent <> old.sent+1))
    then raise exception 'Invalid responsibility transition'; end if;
    new.revision := old.revision+1;
    new.updated_at := now();
    new.history := old.history;
    if (new.status,new.outcome,new.evidence,new.rules,new.mode,new.sent)
       is not distinct from (old.status,old.outcome,old.evidence,old.rules,old.mode,old.sent)
       and new.notice is null then
      new.updated_at := old.updated_at;
      -- A polling heartbeat must not invalidate an unchanged approval card.
      new.revision := old.revision;
      return new;
    end if;
  end if;
  new.history := new.history || jsonb_build_array(jsonb_build_object(
    'at',now(),'status',new.status,'outcome',new.outcome,'mode',new.mode,'sent',new.sent,
    'result',new.evidence->>'result','fingerprint',new.evidence->>'fingerprint'));
  if new.notice is not null then
    insert into public.concierge_messages(tenant_id,user_id,role,content)
      values(new.tenant_id,new.user_id,'assistant',new.notice);
    new.notice := null;
  end if;
  return new;
end $$;
revoke execute on function public.record_responsibility() from public,anon,authenticated;
drop trigger if exists record_responsibility on public.concierge_responsibilities;
create trigger record_responsibility before insert or update on public.concierge_responsibilities
  for each row execute function public.record_responsibility();
-- Serialize overlapping reminder jobs for watched bookings. Existing reminder
-- types keep their own cadence. This lock only arbitrates across the two paths.
create or replace function public.reserve_requirement_contact(p_tenant uuid,p_booking uuid,p_kind text)
returns boolean language plpgsql set search_path=pg_catalog,public as $$
declare r public.concierge_responsibilities;
begin
  if p_kind not in ('requirement','reminder') then raise exception 'Unknown kind'; end if;
  select * into r from public.concierge_responsibilities
    where tenant_id=p_tenant and booking_id=p_booking for update;
  if not found then return p_kind='reminder'; end if;
  if p_kind='requirement' and r.status <> 'sending' then return false; end if;
  if r.contact_at > now()-interval '1 hour' and (p_kind='requirement' or r.contact_kind='requirement')
    then return false; end if;
  if p_kind='reminder' and r.status not in ('watching','draft','sending','uncertain') then return true; end if;
  if p_kind='reminder' and r.status in ('sending','uncertain') then return false; end if;
  update public.concierge_responsibilities set contact_at=now(),contact_kind=p_kind where id=r.id;
  return true;
end $$;
revoke execute on function public.reserve_requirement_contact(uuid,uuid,text) from public,anon,authenticated;
grant execute on function public.reserve_requirement_contact(uuid,uuid,text) to service_role;
commit;
