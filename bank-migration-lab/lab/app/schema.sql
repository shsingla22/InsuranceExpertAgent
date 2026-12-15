-- Data tier of the trading platform. Identical on-prem and on Azure Database for PostgreSQL.
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS clients (
  client_id text PRIMARY KEY, legal_name text, tax_id text, contact_email text, address text, country text,
  credit_limit numeric NOT NULL, per_order_limit numeric NOT NULL, status text NOT NULL DEFAULT 'ACTIVE',
  pii_erased boolean NOT NULL DEFAULT false, created_at timestamptz NOT NULL DEFAULT now());

CREATE TABLE IF NOT EXISTS instruments (
  symbol text PRIMARY KEY, name text, currency text, lot_size int, ref_price numeric);

CREATE TABLE IF NOT EXISTS orders (
  order_id uuid PRIMARY KEY DEFAULT gen_random_uuid(), client_id text NOT NULL, idem_key text NOT NULL,
  symbol text NOT NULL, side text NOT NULL, qty int NOT NULL, limit_price numeric, status text NOT NULL DEFAULT 'NEW',
  filled_qty int NOT NULL DEFAULT 0, avg_price numeric, exch_order_id text, reject_reason text,
  created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (client_id, idem_key));
CREATE INDEX IF NOT EXISTS orders_client_created ON orders (client_id, created_at DESC);

CREATE TABLE IF NOT EXISTS trades (
  trade_id uuid PRIMARY KEY DEFAULT gen_random_uuid(), order_id uuid NOT NULL, client_id text NOT NULL,
  symbol text NOT NULL, side text NOT NULL, qty int NOT NULL, price numeric NOT NULL, trade_date date NOT NULL,
  settled boolean NOT NULL DEFAULT false, created_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS trades_order ON trades (order_id);
CREATE INDEX IF NOT EXISTS trades_unsettled ON trades (trade_date) WHERE NOT settled;

CREATE TABLE IF NOT EXISTS positions (
  client_id text NOT NULL, symbol text NOT NULL, qty bigint NOT NULL, cost numeric NOT NULL,
  PRIMARY KEY (client_id, symbol));

CREATE TABLE IF NOT EXISTS settlement_instructions (
  instr_id uuid PRIMARY KEY DEFAULT gen_random_uuid(), trade_date date NOT NULL, client_id text NOT NULL,
  symbol text NOT NULL, net_qty bigint NOT NULL, net_amount numeric NOT NULL, swift_ref text,
  status text NOT NULL DEFAULT 'PENDING', created_at timestamptz NOT NULL DEFAULT now());

CREATE TABLE IF NOT EXISTS pii_access_log (
  id bigserial PRIMARY KEY, actor text NOT NULL, role text NOT NULL, client_id text NOT NULL,
  action text NOT NULL, at timestamptz NOT NULL DEFAULT now());

-- Audit events are written in the same transaction as the business change (outbox pattern),
-- so an order can never be recorded without its audit event, or the reverse.
CREATE TABLE IF NOT EXISTS audit_outbox (id bigserial PRIMARY KEY, payload text NOT NULL);

CREATE OR REPLACE FUNCTION audit_event(p_type text, p_order uuid, p_extra jsonb) RETURNS void AS $$
  INSERT INTO audit_outbox(payload)
  SELECT (jsonb_build_object('event', p_type, 'order_id', o.order_id, 'client_id', o.client_id, 'symbol', o.symbol,
          'side', o.side, 'qty', o.qty, 'status', o.status, 'ts', now()) || p_extra)::text
  FROM orders o WHERE o.order_id = p_order;
$$ LANGUAGE sql;

CREATE OR REPLACE FUNCTION apply_fill(p_order uuid, p_exch text, p_filled int, p_price numeric, p_status text, p_date date)
RETURNS void AS $$
DECLARE o orders%ROWTYPE; sgn int;
BEGIN
  UPDATE orders SET status = p_status, filled_qty = p_filled, avg_price = p_price, exch_order_id = p_exch, updated_at = now()
   WHERE order_id = p_order RETURNING * INTO o;
  IF p_filled > 0 THEN
    sgn := CASE o.side WHEN 'BUY' THEN 1 ELSE -1 END;
    INSERT INTO trades(order_id, client_id, symbol, side, qty, price, trade_date)
      VALUES (o.order_id, o.client_id, o.symbol, o.side, p_filled, p_price, p_date);
    INSERT INTO positions(client_id, symbol, qty, cost) VALUES (o.client_id, o.symbol, sgn * p_filled, sgn * p_filled * p_price)
      ON CONFLICT (client_id, symbol) DO UPDATE SET qty = positions.qty + EXCLUDED.qty, cost = positions.cost + EXCLUDED.cost;
  END IF;
  PERFORM audit_event('ORDER_EXECUTED', p_order, jsonb_build_object('filled_qty', p_filled, 'price', p_price));
END $$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION reject_order(p_order uuid, p_reason text) RETURNS void AS $$
BEGIN
  UPDATE orders SET status = 'REJECTED', reject_reason = p_reason, updated_at = now() WHERE order_id = p_order;
  PERFORM audit_event('ORDER_REJECTED', p_order, jsonb_build_object('reason', p_reason));
END $$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION cancel_order(p_order uuid) RETURNS boolean AS $$
DECLARE n int;
BEGIN
  UPDATE orders SET status = 'CANCELLED', updated_at = now() WHERE order_id = p_order AND status = 'PARTIAL';
  GET DIAGNOSTICS n = ROW_COUNT;
  IF n = 1 THEN PERFORM audit_event('ORDER_CANCELLED', p_order, '{}'::jsonb); END IF;
  RETURN n = 1;
END $$ LANGUAGE plpgsql;
