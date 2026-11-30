-- Match the released correction, including direct Supabase default grants.
-- Changing PUBLIC alone does not remove an existing grant to a named role.
begin;
revoke execute on function public.read_onboarding_operation(uuid,bigint,text) from public, anon, authenticated;
grant execute on function public.read_onboarding_operation(uuid,bigint,text) to service_role;
revoke execute on function public.read_setup_cards(uuid) from public, anon;
grant execute on function public.read_setup_cards(uuid) to authenticated, service_role;
commit;
