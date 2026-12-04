begin;
drop function if exists public.shop_transition_transaction(uuid,uuid,text,timestamptz);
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
begin
  if p_qty is null or p_qty <= 0 then
    raise exception 'invalid qty: %', p_qty;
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
    select * into v_tx
    from shop_transactions
    where id = p_transaction_id and tenant_id = p_tenant_id
    for update;
    if not found then
      raise exception 'unknown transaction: %', p_transaction_id;
    end if;
    update shop_transactions
      set status       = 'reserved',
          ready_date   = coalesce(p_ready_date, ready_date),
          total_amount = coalesce(total_amount, 0) + v_line,
          updated_at   = now()
      where id = p_transaction_id and tenant_id = p_tenant_id
      returning * into v_tx;
  end if;

  insert into shop_transaction_items
    (tenant_id, transaction_id, product_id, product_name, qty, unit_price, line_total)
  values
    (p_tenant_id, v_tx.id, p_product_id, v_prod.name, p_qty, v_prod.unit_price, v_line);

  insert into shop_stock_movements
    (tenant_id, product_id, delta, reason, source, source_ref)
  values
    (p_tenant_id, p_product_id, -p_qty, 'reserve', p_source, v_tx.id::text);

  return next v_tx;
end $$;
commit;
