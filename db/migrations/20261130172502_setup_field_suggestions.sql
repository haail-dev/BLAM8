-- Suggested options are not answers or accepted settings. Service-only ownership
-- prevents different requests/processes from generating the same input twice.
begin;
create table if not exists public.setup_field_suggestions (
  tenant_id uuid not null references public.tenants(id) on delete cascade,
  question text not null check(length(question) between 1 and 160),
  input_hash text not null check(input_hash ~ '^[0-9a-f]{64}$'),
  claim_id uuid not null,
  status text not null default 'pending' check(status in ('pending','ready','failed')),
  result jsonb,
  created_at timestamptz not null default now(),
  finished_at timestamptz,
  primary key(tenant_id,question,input_hash),
  check ((status='ready' and result is not null and jsonb_typeof(result)='object')
         or (status<>'ready' and result is null)),
  check (result is null or octet_length(result::text)<=20000)
);
alter table public.setup_field_suggestions enable row level security;
revoke all on public.setup_field_suggestions from public,anon,authenticated;
grant select,insert,update,delete on public.setup_field_suggestions to service_role;

create or replace function public.claim_setup_field_options(
  p_tenant uuid,p_question text,p_input_hash text,p_claim uuid
) returns jsonb language plpgsql security invoker set search_path=public as $$
declare owned boolean := false; item public.setup_field_suggestions;
begin
  insert into public.setup_field_suggestions(tenant_id,question,input_hash,claim_id)
    values(p_tenant,p_question,p_input_hash,p_claim)
    on conflict do nothing returning true into owned;
  select * into strict item from public.setup_field_suggestions
    where tenant_id=p_tenant and question=p_question and input_hash=p_input_hash;
  return jsonb_build_object('owned',coalesce(owned,false),'claim_id',item.claim_id,'status',item.status,'result',item.result);
end $$;

create or replace function public.finish_setup_field_options(
  p_tenant uuid,p_question text,p_input_hash text,p_claim uuid,p_result jsonb
) returns jsonb language plpgsql security invoker set search_path=public as $$
declare item public.setup_field_suggestions;
begin
  update public.setup_field_suggestions
    set status=case when p_result is null then 'failed' else 'ready' end,
        result=p_result,finished_at=now()
    where tenant_id=p_tenant and question=p_question and input_hash=p_input_hash
      and claim_id=p_claim and status='pending';
  select * into strict item from public.setup_field_suggestions
    where tenant_id=p_tenant and question=p_question and input_hash=p_input_hash and claim_id=p_claim;
  return jsonb_build_object('claim_id',item.claim_id,'status',item.status,'result',item.result);
end $$;

revoke all on function public.claim_setup_field_options(uuid,text,text,uuid) from public,anon,authenticated;
revoke all on function public.finish_setup_field_options(uuid,text,text,uuid,jsonb) from public,anon,authenticated;
grant execute on function public.claim_setup_field_options(uuid,text,text,uuid) to service_role;
grant execute on function public.finish_setup_field_options(uuid,text,text,uuid,jsonb) to service_role;
commit;
