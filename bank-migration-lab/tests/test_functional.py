"""Customer use cases, end to end through the web tier."""
import hashlib
import time

import httpx

from .conftest import EXT, TODAY, case, drain_audit, order

F = "functional"


@case("UC1", "Client signs in and is recognised", F)
def test_uc1_login(new_client):
    cid, s, _ = new_client()
    r = s.get("/positions")
    assert r.status_code == 200 and r.json() == {"client_id": cid, "positions": []}


@case("UC2", "Limit order is risk-checked, routed and fully filled", F)
def test_uc2_full_fill(new_client):
    _, s, _ = new_client()
    r = order(s, "TSTF", "BUY", 100, 100.0)
    d = r.json()
    assert r.status_code == 201 and d["status"] == "FILLED" and d["filled_qty"] == 100 and d["avg_price"] == 100.0
    assert s.get("/positions").json()["positions"][0]["qty"] == 100


@case("UC2", "Market order fills at the live market price", F)
def test_uc2_market_order(new_client):
    _, s, _ = new_client()
    live = httpx.get(f"{EXT}/marketdata/snapshot").json()["HV0001"]
    time.sleep(0.6)
    d = order(s, "HV0001", "BUY", 10, None).json()
    assert d["status"] in ("FILLED", "PARTIAL") and abs(d["avg_price"] - live) / live < 0.02


@case("UC2", "A retried order is not executed twice", F)
def test_uc2_idempotent(new_client):
    _, s, _ = new_client()
    a = order(s, key="retry-1").json(); r = order(s, key="retry-1"); b = r.json()
    assert r.status_code == 200 and b["idempotent_replay"] and a["order_id"] == b["order_id"]
    assert s.get("/positions").json()["positions"][0]["qty"] == 100


@case("UC2", "Order priced far from the market is rejected", F)
def test_uc2_price_collar(new_client):
    _, s, _ = new_client()
    r = order(s, "TSTF", "BUY", 10, 150.0)
    assert r.status_code == 422 and r.json()["reject_reason"] == "price_collar"


@case("UC2", "Per-order and credit limits are enforced", F)
def test_uc2_limits(new_client):
    _, s, _ = new_client(credit_limit=50000, per_order_limit=20000)
    assert order(s, qty=250).json()["reject_reason"] == "order_limit"          # 25,000 > 20,000 per order
    assert order(s, qty=190).status_code == 201 and order(s, qty=190).status_code == 201
    r = order(s, qty=190)                                                        # third would take exposure to 57,000
    assert r.status_code == 422 and r.json()["reject_reason"] == "credit_limit"
    assert s.get("/positions").json()["positions"][0]["qty"] == 380


@case("UC2", "Sanctioned client cannot trade", F)
def test_uc2_sanctions(api):
    r = order(api(("trader",), "C-SANCTION"))
    assert r.status_code == 422 and r.json()["reject_reason"] == "sanctions"


@case("UC2", "Unknown instrument is refused", F)
def test_uc2_unknown_instrument(new_client):
    _, s, _ = new_client()
    assert order(s, "NOPE", "BUY", 1, 1.0).status_code == 422


@case("UC3", "Working order can be cancelled; a filled one cannot", F)
def test_uc3_cancel(new_client):
    _, s, _ = new_client()
    p = order(s, "TSTP", "BUY", 100, 50.0).json()
    assert p["status"] == "PARTIAL" and p["filled_qty"] == 50
    assert s.post(f"/orders/{p['order_id']}/cancel").json()["status"] == "CANCELLED"
    assert s.get(f"/orders/{p['order_id']}").json()["status"] == "CANCELLED"
    assert s.post(f"/orders/{p['order_id']}/cancel").status_code == 409
    f = order(s).json()
    assert s.post(f"/orders/{f['order_id']}/cancel").status_code == 409


@case("UC4", "Order status and blotter with filters", F)
def test_uc4_blotter(new_client):
    _, s, _ = new_client()
    ids = [order(s, "TSTF").json()["order_id"], order(s, "TSTP", price=50.0).json()["order_id"]]
    assert s.get(f"/orders/{ids[0]}").json()["status"] == "FILLED"
    assert {o["order_id"] for o in s.get("/orders").json()["orders"]} == set(ids)
    assert [o["order_id"] for o in s.get("/orders?status=PARTIAL").json()["orders"]] == [ids[1]]
    assert [o["order_id"] for o in s.get("/orders?symbol=TSTF").json()["orders"]] == [ids[0]]


@case("UC5", "Positions and profit-and-loss are correct after buys and sells", F)
def test_uc5_positions(new_client):
    _, s, _ = new_client()
    order(s, "TSTF", "BUY", 100, 100.0); order(s, "TSTF", "SELL", 40, 100.0); order(s, "TSTF", "BUY", 10, 101.0)
    p = s.get("/positions").json()["positions"][0]
    assert p["qty"] == 70 and p["cost"] == 100 * 100 - 40 * 100 + 10 * 101
    assert p["market_value"] == 70 * p["price"] and p["unrealised_pnl"] == round(p["market_value"] - p["cost"], 2)


@case("UC7", "End-of-day settlement nets trades, instructs SWIFT once and files a report", F)
def test_uc7_settlement(new_client, ops):
    cid, s, _ = new_client()
    order(s, "TSTF", "BUY", 100, 100.0); order(s, "TSTF", "SELL", 30, 100.0); order(s, "TSTP", "BUY", 100, 50.0)
    before = httpx.get(f"{EXT}/_stats").json()["swift_messages"]
    r = ops.post("/admin/settlement/run", json={"trade_date": TODAY}); d = r.json()
    assert r.status_code == 200 and d["trades"] >= 3 and d["instructions"] == d["swift_acked"] >= 2 and d["report"]
    assert httpx.get(f"{EXT}/_stats").json()["swift_messages"] - before == d["instructions"]
    again = ops.post("/admin/settlement/run", json={"trade_date": TODAY}).json()
    assert again["trades"] == 0 and again["instructions"] == 0        # nothing is settled twice


@case("UC8", "Compliance trade report is produced and its checksum verifies", F)
def test_uc8_trade_report(new_client, compliance):
    _, s, _ = new_client()
    order(s); order(s, "TSTP", price=50.0)
    d = compliance.post("/compliance/trade-report", json={"trade_date": TODAY}).json()
    assert d["rows"] >= 2
    body = compliance.get("/compliance/reports", params={"name": d["report"]})
    assert body.status_code == 200 and hashlib.sha256(body.content).hexdigest() == d["sha256"]
    assert body.text.splitlines()[0].startswith("trade_id,order_id,client_id")


@case("UC9", "Operations onboards a client who can then trade", F)
def test_uc9_onboarding(new_client, ops):
    cid, s, pii = new_client()
    full = ops.get(f"/clients/{cid}").json()
    assert full["legal_name"] == pii["legal_name"] and full["status"] == "ACTIVE"
    assert order(s).status_code == 201
    assert ops.post("/clients", json={"client_id": cid, **pii}).status_code == 409


@case("UC10", "Exchange outage: orders fail safely and trading resumes afterwards", F)
def test_uc10_exchange_outage(new_client):
    _, s, _ = new_client(credit_limit=15000, per_order_limit=15000)
    try:
        httpx.post(f"{EXT}/_control", json={"exchange_down": True})
        r = order(s, qty=100)
        assert r.status_code == 503 and r.json()["reject_reason"] == "exchange_unavailable"
        assert s.get("/positions").json()["positions"] == []
    finally:
        httpx.post(f"{EXT}/_control", json={"exchange_down": False})
    # the failed order must not have consumed credit: a 10,000 order still fits a 15,000 limit
    assert order(s, qty=100).status_code == 201


@case("UC10", "Flaky exchange: retries never create duplicate trades", F)
def test_uc10_flaky_exchange(new_client):
    _, s, _ = new_client()
    try:
        httpx.post(f"{EXT}/_control", json={"exchange_fail_rate": 0.4})
        res = [order(s, "TSTF", "BUY", 1, 100.0) for _ in range(40)]
    finally:
        httpx.post(f"{EXT}/_control", json={"exchange_fail_rate": 0.0})
    filled = sum(1 for r in res if r.status_code == 201)
    assert filled >= 25 and all(r.status_code in (201, 503) for r in res)
    pos = s.get("/positions").json()["positions"]
    assert (pos[0]["qty"] if pos else 0) == filled


@case("UC11", "Every order outcome reaches the audit trail", F)
def test_uc11_audit_complete(new_client, ops, compliance):
    cid, s, _ = new_client()
    ids = {order(s).json()["order_id"] for _ in range(15)}
    ids.add(order(s, "TSTF", "BUY", 10, 150.0).json()["order_id"])       # a rejection is audited too
    p = order(s, "TSTP", price=50.0).json(); s.post(f"/orders/{p['order_id']}/cancel"); ids.add(p["order_id"])
    drain_audit(ops)
    ev = compliance.get("/compliance/audit", params={"client_id": cid}).json()["events"]
    assert {e["order_id"] for e in ev} == ids
    assert {e["event"] for e in ev} == {"ORDER_EXECUTED", "ORDER_REJECTED", "ORDER_CANCELLED"}
