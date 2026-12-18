-- Restores the previous membership-only policy. Review privacy before rollback.
begin;
drop policy if exists concierge_personal_messages on public.concierge_messages;
commit;
