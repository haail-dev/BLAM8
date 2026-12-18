-- Per member and business. NULL means the first catch-up.
alter table public.tenant_members add column if not exists debrief_seen_at timestamptz;
