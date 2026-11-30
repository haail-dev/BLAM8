-- Cleared active cards must not reuse immutable history revisions.
-- No tenant data, prior receipt or business setting is changed by this migration.
begin;
create or replace function read_setup_cards(p_tenant uuid)
returns jsonb language sql stable security invoker set search_path=public as $$
  select coalesce((select coalesce(c.setup_cards,'{}'::jsonb) || coalesce((
    select jsonb_object_agg(h.page,jsonb_build_object(
      'page',h.page,'id',h.card->>'id','revision',h.revision,
      'created_at',h.created_at,'updated_at',h.created_at,
      'source_turn','history-revision','status','left','lines','[]'::jsonb))
    from (
      select distinct on (page) page,revision,card,created_at
      from setup_card_revisions
      where tenant_id=p_tenant and not coalesce(c.setup_cards,'{}'::jsonb) ? page
      order by page,revision desc
    ) h
  ),'{}'::jsonb)
  from tenant_config c where c.tenant_id=p_tenant),'{}'::jsonb);
$$;
revoke all on function read_setup_cards(uuid) from public;
do $$ begin
  if exists(select 1 from pg_roles where rolname='authenticated') then
    grant execute on function read_setup_cards(uuid) to authenticated;
  end if;
  if exists(select 1 from pg_roles where rolname='service_role') then
    grant execute on function read_setup_cards(uuid) to service_role;
  end if;
end $$;

-- The candidate revision is checked against history under the existing office
-- advisory lock and tenant row lock. Concurrent first proposals cannot both win.
do $$
declare body text;
  old_check text := 'coalesce((cards->p_page->>''revision'')::bigint,0) <> p_revision';
  new_check text := 'coalesce((cards->p_page->>''revision'')::bigint,
      (select max(revision) from setup_card_revisions where tenant_id=p_tenant and page=p_page),0) <> p_revision';
begin
  body := pg_get_functiondef('change_setup_card(uuid,text,bigint,jsonb,jsonb,jsonb)'::regprocedure);
  if position(new_check in body)>0 then null;
  elsif position(old_check in body)>0 then execute replace(body,old_check,new_check);
  else raise exception 'BLAM8_SETUP_RECOVERY_PREREQUISITE: card revision check not recognised';
  end if;
end $$;

-- Exact operation receipt only: a later unrelated save is never confirmation.
create or replace function read_onboarding_operation(p_tenant uuid,p_revision bigint,p_operation text)
returns jsonb language sql stable security invoker set search_path=public as $$
  select state from onboarding_revisions
  where tenant_id=p_tenant and revision=p_revision
    and state->'last_action'->>'id'=p_operation;
$$;
revoke all on function read_onboarding_operation(uuid,bigint,text) from public;
do $$ begin
  if exists(select 1 from pg_roles where rolname='service_role') then
    grant execute on function read_onboarding_operation(uuid,bigint,text) to service_role;
  end if;
end $$;
commit;
