-- Revert the app first. Only the last-opened timestamps are lost.
alter table public.tenant_members drop column if exists debrief_seen_at;
