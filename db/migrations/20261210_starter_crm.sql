-- Coordinate with the app release. Drain old workers before granting CRM.
begin;
lock table subscriptions in share row exclusive mode;
-- Sequence access also applies to direct tenant database requests.
-- Restrictive policies compose with the existing tenant isolation policies.
drop policy if exists sequence_grant_insert on subscriptions;
create policy sequence_grant_insert on subscriptions as restrictive for insert
  with check (module <> 'crm_sequences');
drop policy if exists sequence_grant_update on subscriptions;
create policy sequence_grant_update on subscriptions as restrictive for update
  using (module <> 'crm_sequences') with check (module <> 'crm_sequences');
drop policy if exists sequence_grant_delete on subscriptions;
create policy sequence_grant_delete on subscriptions as restrictive for delete
  using (module <> 'crm_sequences');

do $$
declare target text;
begin
  foreach target in array array['crm_sequences','crm_sequence_steps','crm_sequence_enrollments']
  loop
    execute format('drop policy if exists sequence_access on %I', target);
    execute format($policy$
      create policy sequence_access on %I as restrictive for all using (
        tenant_id in (
          select s.tenant_id from subscriptions s
          where s.status = 'active' and s.module in ('crm','crm_sequences')
          group by s.tenant_id having count(distinct s.module) = 2
        )
      )
    $policy$, target);
  end loop;
end $$;

-- End scheduled work in the same transaction as a downgrade. A later upgrade
-- must never resume old campaigns. Billing and operator writes use service role.
create or replace function end_disabled_sequences() returns trigger
language plpgsql set search_path = public, pg_temp as $$
begin
  update crm_sequence_enrollments
     set status = 'exited', exit_reason = 'module_off', exited_at = now()
   where tenant_id = old.tenant_id and status = 'active';
  return null;
end $$;
drop trigger if exists end_disabled_sequences on subscriptions;
create trigger end_disabled_sequences after update of status on subscriptions
  for each row when (old.module = 'crm_sequences' and old.status = 'active' and new.status <> 'active')
  execute function end_disabled_sequences();

-- Match the running app's TRIAL_DAYS and TRIAL_EMAIL_CAP before applying.
create temporary table crm_rollout on commit drop as
with eligible as (
  select t.*, (t.subscription_status in ('active','trialing')
    or t.comp_access = 'indefinite'
    or (t.comp_access = 'until_date' and t.comp_until > now())) as subscribed
  from tenants t
)
select id as tenant_id, 'crm'::text as module from eligible
where plan = 'email' and subscribed
union all
select id, 'crm_sequences' from eligible t
where exists (select 1 from subscriptions s where s.tenant_id=t.id and s.module='crm' and s.status='active')
and (
  (subscribed and plan in ('starter','concierge','professional','scale','enterprise'))
  or (plan='pilot' and (
    subscribed
    or (subscription_status='none' and (
      (trial_status='grace_active' and trial_grace_until > now())
      or (trial_status='active' and coalesce(trial_start_at,created_at) + interval '14 days' > now()
          and trial_emails_used < 100)
    ))
  ))
);

-- Ambiguous duplicates need operator review before changing any entitlements.
do $$
begin
  if exists (select 1 from subscriptions where module in ('crm','crm_sequences')
             group by tenant_id,module having count(*) > 1) then
    raise exception 'Resolve duplicate CRM subscription rows before rollout';
  end if;
end $$;

-- Only Starter CRM needs reactivation. Preserve explicit sequence pauses on rerun.
update subscriptions s set status='active'
from crm_rollout r where r.tenant_id=s.tenant_id and r.module=s.module
  and r.module='crm' and s.status <> 'active';
insert into subscriptions (tenant_id,module,status)
select r.tenant_id,r.module,'active' from crm_rollout r
where not exists (select 1 from subscriptions s where s.tenant_id=r.tenant_id and s.module=r.module);

update subscriptions s set status='paused' from tenants t
where t.id=s.tenant_id and t.plan='email' and s.module='crm_sequences' and s.status <> 'paused';
update crm_sequence_enrollments e
   set status='exited', exit_reason='module_off', exited_at=now()
  from tenants t where e.tenant_id=t.id and t.plan='email' and e.status='active';
commit;
