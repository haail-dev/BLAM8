-- Disable automation and revert the application before removing these settings.
alter table public.scheduling_config
    drop column if exists auto_book,
    drop column if exists auto_reschedule,
    drop column if exists auto_cancel;
