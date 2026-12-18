-- Email booking automation requires separate, explicit Diary consent.
alter table public.scheduling_config
    add column if not exists auto_book boolean not null default false,
    add column if not exists auto_reschedule boolean not null default false,
    add column if not exists auto_cancel boolean not null default false;
