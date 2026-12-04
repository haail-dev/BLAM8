begin;
create or replace function shop_hold_stock_if_available (
  p_tenant_id      uuid,
  p_product_id     uuid,
  p_qty            numeric,
  p_transaction_id uuid    default null,
  p_contact_id     uuid    default null,
  p_company_id     uuid    default null,
  p_ready_date     date    default null,
  p_channel        text    default 'email',
  p_thread_id      text    default null,
  p_source         text    default 'agent'
)
returns setof shop_transactions
language plpgsql volatile
set search_path = public
as $$
declare
  v_prod  shop_products%rowtype;
  v_avail numeric;
  v_tx    shop_transactions%rowtype;
  v_line  numeric;
  v_unheld numeric := 0;
begin
  if p_qty is null or p_qty <= 0 or p_qty >= 'Infinity'::numeric then
    raise exception 'invalid qty: %', p_qty;
  end if;

  -- Take the same transaction-before-product lock order as settlement.
  if p_transaction_id is not null then
    select * into v_tx from shop_transactions
      where id=p_transaction_id and tenant_id=p_tenant_id for update;
    if not found or v_tx.status not in ('enquiry','reserved','ready') then return; end if;
    -- Converting an existing enquiry must not append its priced line a second time.
    select coalesce(sum(qty),0) into v_unheld from shop_transaction_items
      where tenant_id=p_tenant_id and transaction_id=v_tx.id and product_id=p_product_id;
    select v_unheld + coalesce(sum(delta),0) into v_unheld from shop_stock_movements
      where tenant_id=p_tenant_id and source_ref=v_tx.id::text and product_id=p_product_id
        and reason in ('reserve','release');
    if v_unheld <> 0 and v_unheld <> p_qty then return; end if;
  end if;

  -- Row-lock the product so concurrent reservations serialise on THIS row (the
  -- shop's unit of capacity is a product's available quantity, not a date).
  select * into v_prod
  from shop_products
  where id = p_product_id and tenant_id = p_tenant_id
  for update;
  if not found then
    return;   -- unknown product → out_of_stock (empty result)
  end if;

  v_avail := coalesce(v_prod.qty_on_hand, 0) - coalesce(v_prod.qty_reserved, 0);
  if v_avail < p_qty then
    return;   -- not enough available — empty result = out_of_stock
  end if;

  update shop_products
    set qty_reserved = coalesce(qty_reserved, 0) + p_qty,
        updated_at   = now()
    where id = p_product_id and tenant_id = p_tenant_id;

  v_line := round(coalesce(v_prod.unit_price, 0) * p_qty, 2);

  if p_transaction_id is null then
    insert into shop_transactions
      (tenant_id, contact_id, company_id, status, channel, ready_date, thread_id, total_amount)
    values
      (p_tenant_id, p_contact_id, p_company_id, 'reserved', p_channel, p_ready_date, p_thread_id, v_line)
    returning * into v_tx;
  else
    update shop_transactions
      set status       = 'reserved',
          ready_date   = coalesce(p_ready_date, ready_date),
          total_amount = coalesce(total_amount, 0) + case when v_unheld=0 then v_line else 0 end,
          updated_at   = now()
      where id = p_transaction_id and tenant_id = p_tenant_id
      returning * into v_tx;
  end if;

  if v_unheld=0 then
    insert into shop_transaction_items
      (tenant_id, transaction_id, product_id, product_name, qty, unit_price, line_total)
    values
      (p_tenant_id, v_tx.id, p_product_id, v_prod.name, p_qty, v_prod.unit_price, v_line);
  end if;

  insert into shop_stock_movements
    (tenant_id, product_id, delta, reason, source, source_ref)
  values
    (p_tenant_id, p_product_id, -p_qty, 'reserve', p_source, v_tx.id::text);

  return next v_tx;
end $$;

-- A returned row means this call won the transition. Empty means unchanged.
create or replace function public.shop_transition_transaction(
  p_tenant_id uuid, p_transaction_id uuid, p_status text,
  p_expired_before timestamptz default null
) returns setof public.shop_transactions
language plpgsql volatile security invoker set search_path = pg_catalog, public
as $$
declare
  tx public.shop_transactions%rowtype;
  item record;
  sold numeric;
begin
  if p_status is null or p_status not in ('ready','completed','cancelled','declined') then
    raise exception 'Invalid stock transition';
  end if;
  select * into tx from public.shop_transactions
    where tenant_id = p_tenant_id and id = p_transaction_id for update;
  if not found or tx.status not in ('enquiry','reserved','ready') or tx.status = p_status then
    return;
  end if;
  -- Recheck the sweep criterion after locking. A collection marked ready wins over expiry.
  if p_expired_before is not null and
     (p_status <> 'cancelled' or tx.status <> 'reserved' or tx.created_at >= p_expired_before) then
    return;
  end if;

  if p_status <> 'ready' then
    -- Enquiry lines need not have a hold. Only this transaction's reserve movements
    -- can release stock. Aggregate repeated lines and lock products in UUID order.
    if exists (select 1 from public.shop_transaction_items where tenant_id=p_tenant_id
               and transaction_id=tx.id and (qty <= 0 or qty >= 'Infinity'::numeric)) then
      return;
    end if;
    for item in
      with lines as (
        select product_id, sum(qty) qty from public.shop_transaction_items
        where tenant_id=p_tenant_id and transaction_id=tx.id and product_id is not null
        group by product_id
      ), holds as (
        select product_id, -sum(delta) held from public.shop_stock_movements
        where tenant_id=p_tenant_id and source_ref=tx.id::text and reason in ('reserve','release')
        group by product_id
      )
      select product_id, coalesce(qty,0) qty, coalesce(held,0) held
        from lines full join holds using (product_id) order by product_id
    loop
      sold := case when p_status='completed' then item.qty else 0 end;
      if item.held < 0 or item.held > item.qty then
        raise sqlstate 'PZ001';
      end if;
      if sold=0 and item.held=0 then continue; end if;
      update public.shop_products
        set qty_on_hand=qty_on_hand-sold, qty_reserved=qty_reserved-item.held, updated_at=now()
        where tenant_id=p_tenant_id and id=item.product_id
          and qty_reserved >= item.held
          and qty_on_hand-sold >= qty_reserved-item.held;
      if not found then raise sqlstate 'PZ001'; end if;
      -- Reserve and release describe availability. Sale describes physical stock.
      if item.held > 0 then
        insert into public.shop_stock_movements(tenant_id,product_id,delta,reason,source,source_ref,note)
          values(p_tenant_id,item.product_id,item.held,'release',
                 case when p_expired_before is null then 'transaction' else 'scheduler' end,
                 tx.id::text,p_status);
      end if;
      if sold > 0 then
        insert into public.shop_stock_movements(tenant_id,product_id,delta,reason,source,source_ref)
          values(p_tenant_id,item.product_id,-sold,'sale','transaction',tx.id::text);
      end if;
    end loop;
  end if;
  return query update public.shop_transactions
    set status=p_status, updated_at=now(),
        completed_at=case when p_status='completed' then now() else completed_at end
    where tenant_id=p_tenant_id and id=tx.id returning *;
exception when sqlstate 'PZ001' then
  -- Roll back every preceding product and movement in this block on a stock conflict.
  return;
end $$;

revoke all on function public.shop_transition_transaction(uuid,uuid,text,timestamptz) from public, anon;
grant execute on function public.shop_transition_transaction(uuid,uuid,text,timestamptz) to authenticated, service_role;

commit;
