-- Disable the feature, reconcile deliveries and archive all records first.
begin;
do $$
begin
  if exists(select from public.concierge_responsibilities)
     or exists(select from public.concierge_requirement_policy) then
    raise exception 'Archive and clear responsibilities and permissions first';
  end if;
end $$;
drop function public.reserve_requirement_contact(uuid,uuid,text);
drop table public.concierge_responsibilities, public.concierge_requirement_policy;
drop function public.record_responsibility();
commit;
