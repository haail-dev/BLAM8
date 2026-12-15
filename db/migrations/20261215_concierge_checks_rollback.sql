-- Disable the worker first. Preserve scheduled work and its audit history.
begin;
do $$
begin
  if to_regclass('public.concierge_checks') is not null then
    if exists (select from public.concierge_checks) then
      raise exception 'Archive and clear check records before rollback';
    end if;
  end if;
end;
$$;
drop table if exists public.concierge_checks;
drop function if exists public.record_concierge_check();
commit;
