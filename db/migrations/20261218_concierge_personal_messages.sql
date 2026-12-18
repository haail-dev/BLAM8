-- Keep the existing tenant membership policy. Shared entries still use it.
-- A personal entry also requires the signed-in recipient on reads and writes.
begin;
create policy concierge_personal_messages on public.concierge_messages
  as restrictive for all to authenticated
  using (user_id is null or user_id = (select auth.uid()))
  with check (user_id is null or user_id = (select auth.uid()));
commit;
