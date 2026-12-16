-- Stop the integration worker first. Never discard a contact or invent an email.
begin;
drop function if exists public.whatsapp_enquiry(uuid,text,uuid,text,timestamptz,text,text[],uuid);
drop function if exists public.whatsapp_caller(uuid,text);
do $$
begin
  if exists (select 1 from pg_constraint where conrelid='public.crm_contacts'::regclass
             and conname='crm_whatsapp_contact_address') then
    if exists(select 1 from public.crm_contacts where email is null) then
      raise exception 'Phone-only records remain. Keep the worker disabled and review them first.';
    end if;
    alter table public.crm_contacts alter column email set not null;
    alter table public.crm_contacts drop constraint crm_whatsapp_contact_address;
  end if;
end $$;
commit;
