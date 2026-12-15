-- With workers stopped, restore the reviewed pre-release subscription snapshot
-- as described in the release notes. Never automatically replay exited work.
begin;
drop trigger if exists end_disabled_sequences on subscriptions;
drop function if exists end_disabled_sequences();
drop policy if exists sequence_access on crm_sequences;
drop policy if exists sequence_access on crm_sequence_steps;
drop policy if exists sequence_access on crm_sequence_enrollments;
drop policy if exists sequence_grant_insert on subscriptions;
drop policy if exists sequence_grant_update on subscriptions;
drop policy if exists sequence_grant_delete on subscriptions;
commit;
