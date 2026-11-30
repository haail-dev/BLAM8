-- Roll application code back first. This removes suggestion reuse only, never
-- accepted fields, onboarding answers or device-sync operation receipts.
begin;
drop function if exists public.finish_setup_field_options(uuid,text,text,uuid,jsonb);
drop function if exists public.claim_setup_field_options(uuid,text,text,uuid);
drop table if exists public.setup_field_suggestions;
commit;
