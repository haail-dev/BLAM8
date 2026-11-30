-- Roll back the application first. Receipts and tenant data are retained.
begin;
do $$
declare body text;
  old_check text := 'coalesce((cards->p_page->>''revision'')::bigint,0) <> p_revision';
  new_check text := 'coalesce((cards->p_page->>''revision'')::bigint,
      (select max(revision) from setup_card_revisions where tenant_id=p_tenant and page=p_page),0) <> p_revision';
begin
  body := pg_get_functiondef('change_setup_card(uuid,text,bigint,jsonb,jsonb,jsonb)'::regprocedure);
  if position(new_check in body)>0 then execute replace(body,new_check,old_check);
  elsif position(old_check in body)=0 then
    raise exception 'BLAM8_SETUP_RECOVERY_PREREQUISITE: card revision check not recognised';
  end if;
end $$;
drop function if exists read_setup_cards(uuid);
drop function if exists read_onboarding_operation(uuid,bigint,text);
commit;
