-- Private, one-off checks. The proposal UUID is also the idempotency key.
begin;
create table if not exists public.concierge_checks (
  id uuid primary key,
  tenant_id uuid not null references public.tenants(id) on delete cascade,
  user_id uuid not null,
  kind text not null check (kind in ('reminder','booking_status','pending_inbox')),
  title text not null check (length(btrim(title)) between 1 and 160),
  booking_id uuid,
  due_at timestamptz not null,
  status text not null default 'scheduled' check (status in ('scheduled','completed','failed','cancelled')),
  revision integer not null default 1,
  history jsonb not null default '[]',
  outcome text,
  evidence jsonb,
  created_at timestamptz not null default now(),
  finished_at timestamptz,
  check ((kind = 'booking_status') = (booking_id is not null)),
  check ((status = 'scheduled') = (finished_at is null)),
  check ((status in ('completed','failed')) = (outcome is not null))
);
alter table public.concierge_checks enable row level security;
revoke all on public.concierge_checks from public, anon, authenticated;
grant select, insert, update on public.concierge_checks to service_role;
create index if not exists concierge_checks_due on public.concierge_checks(due_at,id)
  where status = 'scheduled';
create index if not exists concierge_checks_owner on public.concierge_checks(tenant_id,user_id,status,due_at);
create unique index if not exists concierge_checks_duplicate on public.concierge_checks
  (tenant_id,user_id,kind,due_at,lower(title),coalesce(booking_id::text,''))
  where status = 'scheduled';

-- A conditional UPDATE wins once. Its receipt and chat message commit together.
create or replace function public.record_concierge_check() returns trigger
language plpgsql set search_path = pg_catalog, public as $$
begin
  if tg_op = 'UPDATE' then
    if old.status <> 'scheduled' or
       (new.id,new.tenant_id,new.user_id,new.kind,new.booking_id,new.title)
       is distinct from (old.id,old.tenant_id,old.user_id,old.kind,old.booking_id,old.title) then
      raise exception 'Invalid scheduled check transition';
    end if;
    new.revision := old.revision + 1;
    new.history := old.history || jsonb_build_array(jsonb_build_object(
      'at', now(), 'previous_due_at', old.due_at, 'status', new.status));
    if new.status <> 'scheduled' then
      new.finished_at := now();
    end if;
    if new.status in ('completed','failed') then
      if old.due_at > now() or new.evidence is null then
        raise exception 'Check is not due or has no evidence';
      end if;
      insert into public.concierge_messages(tenant_id,user_id,role,content)
        values (new.tenant_id,new.user_id,'assistant',new.outcome);
    end if;
  end if;
  if new.status = 'scheduled' and new.due_at <= now() then
    raise exception 'Choose a future time';
  end if;
  return new;
end;
$$;
revoke execute on function public.record_concierge_check() from public, anon, authenticated;
drop trigger if exists record_check on public.concierge_checks;
create trigger record_check before insert or update on public.concierge_checks
  for each row execute function public.record_concierge_check();
commit;
