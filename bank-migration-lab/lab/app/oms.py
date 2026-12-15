"""Application tier: order management, pre-trade risk, positions, settlement, compliance reporting.
The same code runs on-prem and on the Azure target; only the adapters behind it differ."""
import asyncio
import csv
import datetime as dt
import hashlib
import hmac
import io
import json
import os
import re
import time
import uuid

import aiohttp
import asyncpg
import redis.asyncio as aioredis
import uvloop
from aiohttp import web

from lab import config
from lab.adapters import blobstore, queue, secrets as secrets_mod
from lab.common.auth import sign_internal
from lab.common.crypto import FieldCipher, mask
from lab.common.telemetry import Telemetry, get_logger

log = get_logger("oms")
tel = Telemetry("oms")
SYMBOL_RE = re.compile(r"^[A-Z0-9]{1,8}$")
IDEM_RE = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")
CLIENT_RE = re.compile(r"^[A-Z0-9\-]{1,16}$")
PII_FIELDS = ("legal_name", "tax_id", "contact_email", "address")
HYBRID = {"exchange", "swift", "refdata"}   # systems that stay in the data centre
S = {}                                      # process-wide state


def jerr(status, msg, **extra):
    return web.json_response({"error": msg, **extra}, status=status)


def order_json(r):
    return {"order_id": str(r["order_id"]), "client_id": r["client_id"], "symbol": r["symbol"], "side": r["side"],
            "qty": r["qty"], "limit_price": float(r["limit_price"]) if r["limit_price"] is not None else None,
            "status": r["status"], "filled_qty": r["filled_qty"],
            "avg_price": float(r["avg_price"]) if r["avg_price"] is not None else None,
            "reject_reason": r["reject_reason"], "created_at": r["created_at"].isoformat()}


async def ext(name, method, path, **kw):
    """Call an external system, recording it as a dependency and adding the private-circuit delay if it stays on-prem."""
    async with tel.dep(name):
        if name in HYBRID and config.HYBRID_LATENCY_MS:
            await asyncio.sleep(2 * config.HYBRID_LATENCY_MS / 1000)
        async with S["http"].request(method, config.url("externals") + path, **kw) as r:
            return r.status, await r.json()


# ---------- identity: trust only what the web tier has signed ----------
@web.middleware
async def internal_auth(request, handler):
    if request.path == "/healthz":
        return await handler(request)
    h = request.headers
    ts = h.get("X-Ts", "0")
    want = sign_internal(S["hmac"], request.method, request.path, h.get("X-Sub", ""), h.get("X-Client", ""), h.get("X-Roles", ""), ts)
    if not hmac.compare_digest(want, h.get("X-Sig", "")) or abs(time.time() - float(ts or 0)) > 30:
        return jerr(401, "unauthenticated internal call")
    request["sub"], request["client"] = h.get("X-Sub", ""), h.get("X-Client", "")
    request["roles"] = set(filter(None, h.get("X-Roles", "").split(",")))
    try:
        return await handler(request)
    except web.HTTPException:
        raise
    except (json.JSONDecodeError, UnicodeDecodeError):
        return jerr(400, "malformed JSON")
    except Exception as e:  # never leak internals to callers
        log.error("unhandled %s on %s %s", type(e).__name__, request.method, request.match_info.route.resource.canonical)
        return jerr(500, "internal error")


def need(request, *roles):
    if not request["roles"] & set(roles):
        raise web.HTTPForbidden(text=json.dumps({"error": "forbidden"}), content_type="application/json")


# ---------- client lookups ----------
async def get_client(cid):
    hit = S["clients"].get(cid)
    if hit and hit[0] > time.time():
        return hit[1]
    async with tel.dep("database"):
        row = await S["pool"].fetchrow("SELECT * FROM clients WHERE client_id=$1", cid)
    c = dict(row) if row else None
    S["clients"][cid] = (time.time() + 30, c)
    return c


async def sanctions_clear(client) -> bool:
    cid = client["client_id"]
    hit = S["sanc"].get(cid)
    if hit and hit[0] > time.time():
        return hit[1]
    async with tel.dep("cache"):
        cached = await S["redis"].get(f"sanc:{cid}")
    if cached is None:
        # Data minimisation: the vendor gets a reference, the legal name and country. Nothing else.
        name = S["cipher"].dec(client["legal_name"], f"{cid}:legal_name")
        _, res = await ext("sanctions", "POST", "/sanctions/screen",
                           json={"client_ref": cid, "legal_name": name, "country": client["country"]})
        cached = res["status"]
        async with tel.dep("cache"):
            await S["redis"].set(f"sanc:{cid}", cached, ex=300)
    ok = (cached if isinstance(cached, str) else cached.decode()) == "CLEAR"
    S["sanc"][cid] = (time.time() + 60, ok)
    return ok


# ---------- UC2: place order ----------
async def place_order(request):
    need(request, "trader")
    cid = request["client"]
    b = await request.json()
    if not isinstance(b, dict):
        return jerr(400, "body must be an object")
    sym, side, qty, lim, idem = b.get("symbol"), b.get("side"), b.get("qty"), b.get("limit_price"), b.get("idempotency_key")
    if not (isinstance(sym, str) and SYMBOL_RE.match(sym)):
        return jerr(400, "invalid symbol")
    if side not in ("BUY", "SELL"):
        return jerr(400, "invalid side")
    if not (isinstance(qty, int) and not isinstance(qty, bool) and 0 < qty <= 10_000_000):
        return jerr(400, "invalid qty")
    if lim is not None and not (isinstance(lim, (int, float)) and not isinstance(lim, bool) and 0 < lim < 1e7):
        return jerr(400, "invalid limit_price")
    if not (isinstance(idem, str) and IDEM_RE.match(idem)):
        return jerr(400, "invalid idempotency_key")
    client = await get_client(cid)
    if not client or client["status"] != "ACTIVE":
        return jerr(403, "client not active")
    if sym not in S["instruments"]:
        return jerr(422, "unknown instrument")

    async with tel.dep("database"):
        row = await S["pool"].fetchrow(
            "INSERT INTO orders(client_id, idem_key, symbol, side, qty, limit_price) VALUES($1,$2,$3,$4,$5,$6) "
            "ON CONFLICT (client_id, idem_key) DO NOTHING RETURNING *", cid, idem, sym, side, qty, lim)
    if row is None:   # same request seen before: return the original outcome, do not trade twice
        async with tel.dep("database"):
            row = await S["pool"].fetchrow("SELECT * FROM orders WHERE client_id=$1 AND idem_key=$2", cid, idem)
        return web.json_response({**order_json(row), "idempotent_replay": True}, status=200)
    oid = row["order_id"]

    async def reject(reason, status=422):
        async with tel.dep("database"):
            await S["pool"].execute("SELECT reject_order($1,$2)", oid, reason)
        return web.json_response({**order_json(row), "status": "REJECTED", "reject_reason": reason}, status=status)

    if not await sanctions_clear(client):
        return await reject("sanctions")
    mkt = S["prices"].get(sym) or float(S["instruments"][sym])
    px = float(lim) if lim is not None else mkt
    if lim is not None and abs(px - mkt) / mkt > 0.10:
        return await reject("price_collar")
    notional = qty * px
    if notional > float(client["per_order_limit"]):
        return await reject("order_limit")
    async with tel.dep("cache"):
        exposure = float(await S["redis"].incrbyfloat(f"exp:{cid}", notional))
    if exposure > float(client["credit_limit"]):
        async with tel.dep("cache"):
            await S["redis"].incrbyfloat(f"exp:{cid}", -notional)
        return await reject("credit_limit")

    res = None
    for attempt in range(2):   # one retry, then fail safe
        try:
            st, body = await ext("exchange", "POST", "/exchange/orders",
                                 json={"cl_ord_id": str(oid), "symbol": sym, "side": side, "qty": qty, "limit_price": px},
                                 timeout=aiohttp.ClientTimeout(total=2))
            if st == 200:
                res = body
                break
        except (aiohttp.ClientError, asyncio.TimeoutError):
            pass
    if res is None:
        async with tel.dep("cache"):
            await S["redis"].incrbyfloat(f"exp:{cid}", -notional)
        return await reject("exchange_unavailable", status=503)

    async with tel.dep("database"):
        await S["pool"].execute("SELECT apply_fill($1,$2,$3,$4,$5,$6)", oid, res["exch_order_id"], res["filled_qty"],
                                res["fill_price"], res["status"], dt.date.today())
    return web.json_response({**order_json(row), "status": res["status"], "filled_qty": res["filled_qty"],
                              "avg_price": res["fill_price"]}, status=201)


async def _own_order(request):
    try:
        oid = uuid.UUID(request.match_info["oid"])
    except ValueError:
        return None
    async with tel.dep("database"):   # the client_id predicate is the tenant boundary
        return await S["pool"].fetchrow("SELECT * FROM orders WHERE order_id=$1 AND client_id=$2", oid, request["client"])


# ---------- UC3: cancel ----------
async def cancel(request):
    need(request, "trader")
    row = await _own_order(request)
    if row is None:
        return jerr(404, "order not found")
    if row["status"] != "PARTIAL":
        return jerr(409, "order is not working", order_status=row["status"])
    try:
        st, _ = await ext("exchange", "POST", f"/exchange/orders/{row['exch_order_id']}/cancel", timeout=aiohttp.ClientTimeout(total=2))
    except (aiohttp.ClientError, asyncio.TimeoutError):
        st = 503
    if st == 503:
        return jerr(503, "exchange unavailable")
    async with tel.dep("database"):
        done = await S["pool"].fetchval("SELECT cancel_order($1)", row["order_id"])
    if not done:
        return jerr(409, "order is not working")
    px = float(row["limit_price"] or row["avg_price"] or 0)
    async with tel.dep("cache"):
        await S["redis"].incrbyfloat(f"exp:{row['client_id']}", -(row["qty"] - row["filled_qty"]) * px)
    return web.json_response({**order_json(row), "status": "CANCELLED"})


# ---------- UC4: order status and blotter ----------
async def get_order(request):
    need(request, "trader")
    row = await _own_order(request)
    return web.json_response(order_json(row)) if row else jerr(404, "order not found")


async def blotter(request):
    need(request, "trader")
    q = request.query
    status, sym = q.get("status"), q.get("symbol")
    if status is not None and status not in ("NEW", "FILLED", "PARTIAL", "REJECTED", "CANCELLED"):
        return jerr(400, "invalid status")
    if sym is not None and not SYMBOL_RE.match(sym):
        return jerr(400, "invalid symbol")
    try:
        limit = max(1, min(200, int(q.get("limit", "50"))))
    except ValueError:
        return jerr(400, "invalid limit")
    async with tel.dep("database"):   # always parameterised: user input never becomes SQL text
        rows = await S["pool"].fetch(
            "SELECT * FROM orders WHERE client_id=$1 AND ($2::text IS NULL OR status=$2) AND ($3::text IS NULL OR symbol=$3) "
            "ORDER BY created_at DESC LIMIT $4", request["client"], status, sym, limit)
    return web.json_response({"orders": [order_json(r) for r in rows]})


# ---------- UC5: positions and P&L ----------
async def positions(request):
    need(request, "trader")
    async with tel.dep("database"):
        rows = await S["pool"].fetch("SELECT symbol, qty, cost FROM positions WHERE client_id=$1 ORDER BY symbol", request["client"])
    out = []
    for r in rows:
        px = S["prices"].get(r["symbol"]) or float(S["instruments"].get(r["symbol"], 0))
        mv = r["qty"] * px
        out.append({"symbol": r["symbol"], "qty": r["qty"], "cost": float(r["cost"]), "price": px,
                    "market_value": round(mv, 2), "unrealised_pnl": round(mv - float(r["cost"]), 2)})
    return web.json_response({"client_id": request["client"], "positions": out})


# ---------- UC9: client onboarding and personal data ----------
async def pii_log(actor, role, cid, action):
    await S["pool"].execute("INSERT INTO pii_access_log(actor, role, client_id, action) VALUES($1,$2,$3,$4)", actor, role, cid, action)


async def create_client(request):
    need(request, "ops")
    b = await request.json()
    cid = b.get("client_id") if isinstance(b, dict) else None
    if not (isinstance(cid, str) and CLIENT_RE.match(cid)):
        return jerr(400, "invalid client_id")
    for f in PII_FIELDS + ("country",):
        if not isinstance(b.get(f), str) or len(b[f]) > 200:
            return jerr(400, f"invalid {f}")
    enc = [S["cipher"].enc(b[f], f"{cid}:{f}") for f in PII_FIELDS]
    try:
        async with tel.dep("database"):
            await S["pool"].execute(
                "INSERT INTO clients(client_id, legal_name, tax_id, contact_email, address, country, credit_limit, per_order_limit) "
                "VALUES($1,$2,$3,$4,$5,$6,$7,$8)", cid, *enc, b["country"], float(b.get("credit_limit", 1e8)), float(b.get("per_order_limit", 1e6)))
    except asyncpg.UniqueViolationError:
        return jerr(409, "client exists")
    await pii_log(request["sub"], "ops", cid, "CREATE")
    S["clients"].pop(cid, None)
    return web.json_response({"client_id": cid, "status": "ACTIVE"}, status=201)


async def read_client(request):
    cid = request.match_info["cid"]
    privileged = request["roles"] & {"ops", "compliance"}
    if not privileged and not ("trader" in request["roles"] and request["client"] == cid):
        return jerr(404, "client not found")
    async with tel.dep("database"):
        row = await S["pool"].fetchrow("SELECT * FROM clients WHERE client_id=$1", cid)
    if not row:
        return jerr(404, "client not found")
    out = {"client_id": cid, "country": row["country"], "status": row["status"], "pii_erased": row["pii_erased"]}
    for f in PII_FIELDS:
        v = S["cipher"].dec(row[f], f"{cid}:{f}")
        out[f] = v if privileged else mask(v)
    if privileged:   # every clear-text read of personal data is recorded
        await pii_log(request["sub"], sorted(privileged)[0], cid, "READ")
    return web.json_response(out)


async def erase_client_pii(request):
    need(request, "compliance")
    cid = request.match_info["cid"]
    async with tel.dep("database"):
        n = await S["pool"].execute(
            "UPDATE clients SET legal_name=NULL, tax_id=NULL, contact_email=NULL, address=NULL, pii_erased=true, status='CLOSED' "
            "WHERE client_id=$1", cid)
    if n.endswith(" 0"):
        return jerr(404, "client not found")
    await pii_log(request["sub"], "compliance", cid, "ERASE")
    S["clients"].pop(cid, None)
    return web.json_response({"client_id": cid, "pii_erased": True})


async def pii_access(request):
    need(request, "compliance")
    rows = await S["pool"].fetch("SELECT actor, role, action, at FROM pii_access_log WHERE client_id=$1 ORDER BY id", request.match_info["cid"])
    return web.json_response({"entries": [{"actor": r["actor"], "role": r["role"], "action": r["action"], "at": r["at"].isoformat()} for r in rows]})


# ---------- UC7: end-of-day settlement ----------
async def run_settlement(request):
    need(request, "ops")
    b = await request.json()
    try:
        day = dt.date.fromisoformat(b.get("trade_date", ""))
    except (ValueError, TypeError, AttributeError):
        return jerr(400, "invalid trade_date")
    t0 = time.perf_counter()
    async with tel.dep("database"):
        async with S["pool"].acquire() as c, c.transaction():
            rows = await c.fetch(
                "WITH upd AS (UPDATE trades SET settled=true WHERE trade_date=$1 AND NOT settled RETURNING client_id, symbol, side, qty, price), "
                "net AS (SELECT client_id, symbol, sum(CASE side WHEN 'BUY' THEN qty ELSE -qty END) nq, "
                "        sum(CASE side WHEN 'BUY' THEN qty*price ELSE -qty*price END) na, count(*) n FROM upd GROUP BY 1,2) "
                "INSERT INTO settlement_instructions(trade_date, client_id, symbol, net_qty, net_amount) "
                "SELECT $1, client_id, symbol, nq, na FROM net RETURNING instr_id, client_id, symbol, net_qty, net_amount, "
                "(SELECT sum(n) FROM net) AS trades", day)
    trades = int(rows[0]["trades"]) if rows else 0
    sem, acked = asyncio.Semaphore(4), []

    async def send(batch):
        async with sem:
            msgs = [{"ref": str(r["instr_id"]), "type": "MT543" if r["net_qty"] < 0 else "MT541", "account": r["client_id"],
                     "symbol": r["symbol"], "qty": int(r["net_qty"]), "amount": float(r["net_amount"])} for r in batch]
            _, res = await ext("swift", "POST", "/swift/messages", json={"messages": msgs})
            acked.extend(a["ref"] for a in res["acks"] if a["status"] == "ACK")
    await asyncio.gather(*(send(rows[i:i + 500]) for i in range(0, len(rows), 500)))
    async with tel.dep("database"):
        await S["pool"].execute("UPDATE settlement_instructions SET status='SENT', swift_ref='SW'||left(instr_id::text,8) "
                                "WHERE instr_id = ANY($1::uuid[])", acked)
    buf = io.StringIO(); w = csv.writer(buf)
    w.writerow(["instr_id", "client_id", "symbol", "net_qty", "net_amount"])
    for r in rows:
        w.writerow([r["instr_id"], r["client_id"], r["symbol"], r["net_qty"], r["net_amount"]])
    name = f"{day}/settlement-{int(time.time() * 1000)}.csv"
    async with tel.dep("documents"):
        await S["blobs"].put("settlement", name, buf.getvalue().encode())
    keys = [k async for k in S["redis"].scan_iter("exp:*", count=1000)]
    if keys:
        await S["redis"].unlink(*keys)   # exposures reset once the day has settled
    return web.json_response({"trade_date": str(day), "trades": trades, "instructions": len(rows), "swift_acked": len(acked),
                              "seconds": round(time.perf_counter() - t0, 3), "report": name})


# ---------- UC8: compliance ----------
async def trade_report(request):
    need(request, "compliance")
    b = await request.json()
    try:
        day = dt.date.fromisoformat(b.get("trade_date", ""))
    except (ValueError, TypeError, AttributeError):
        return jerr(400, "invalid trade_date")
    out = io.BytesIO()
    async with tel.dep("database"):
        async with S["pool"].acquire() as c:
            res = await c.copy_from_query(
                "SELECT trade_id, order_id, client_id, symbol, side, qty, price, created_at FROM trades WHERE trade_date=$1 ORDER BY created_at",
                day, output=out, format="csv", header=True)
    data = out.getvalue()
    name = f"trade-report-{day}-{int(time.time() * 1000)}.csv"
    async with tel.dep("documents"):
        await S["blobs"].put("reports", name, data)
    return web.json_response({"report": name, "rows": int(res.split()[-1]), "sha256": hashlib.sha256(data).hexdigest()}, status=201)


async def get_report(request):
    need(request, "compliance")
    name = request.query.get("name", "")
    if not re.match(r"^trade-report-[0-9\-]+\.csv$", name):
        return jerr(400, "invalid report name")
    try:
        async with tel.dep("documents"):
            data = await S["blobs"].get("reports", name)
    except Exception:
        return jerr(404, "report not found")
    return web.Response(body=data, content_type="text/csv")


async def audit_search(request):
    need(request, "compliance")
    cid = request.query.get("client_id", "")
    if not CLIENT_RE.match(cid):
        return jerr(400, "invalid client_id")
    found = []
    for name in await S["blobs"].list("audit", str(dt.date.today())):
        for line in (await S["blobs"].get("audit", name)).decode().splitlines():
            if f'"{cid}"' in line:
                found.append(json.loads(line))
    return web.json_response({"events": found})


async def audit_stats(request):
    need(request, "ops", "compliance")
    produced = await S["pool"].fetchval("SELECT CASE WHEN is_called THEN last_value ELSE 0 END FROM audit_outbox_id_seq")
    pending = await S["pool"].fetchval("SELECT count(*) FROM audit_outbox")
    return web.json_response({"produced": produced, "outbox_pending": pending, "queue_depth": await S["queue"].depth(),
                              "written": int(await S["redis"].get("audit:written") or 0)})


# ---------- background work ----------
async def market_data_loop():
    while True:
        try:
            _, S["prices"] = await ext("marketdata", "GET", "/marketdata/snapshot")
        except Exception:
            pass
        await asyncio.sleep(0.25)


async def audit_relay_loop():
    """Outbox -> queue. The rows are deleted only if the queue accepted the message."""
    while True:
        try:
            moved = 0
            async with S["pool"].acquire() as c, c.transaction():
                rows = await c.fetch("DELETE FROM audit_outbox WHERE id IN (SELECT id FROM audit_outbox ORDER BY id LIMIT 100 "
                                     "FOR UPDATE SKIP LOCKED) RETURNING payload")
                if rows:
                    async with tel.dep("messaging"):
                        await S["queue"].send([json.loads(r["payload"]) for r in rows])
                    moved = len(rows)
            if moved < 100:
                await asyncio.sleep(0.2)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.error("audit relay %s", type(e).__name__)
            await asyncio.sleep(1)


async def audit_writer_loop():
    """Queue -> audit store. Messages are acknowledged only after the document is safely written."""
    seq = 0
    while True:
        try:
            async with tel.dep("messaging"):
                msgs = await S["queue"].receive(32)
            if not msgs:
                await asyncio.sleep(0.5)
                continue
            events = [e for _, batch in msgs for e in batch]
            seq += 1
            name = f"{dt.date.today()}/{int(time.time() * 1000)}-{os.getpid()}-{seq}.jsonl"
            async with tel.dep("documents"):
                await S["blobs"].put("audit", name, "\n".join(json.dumps(e) for e in events).encode())
            await S["queue"].ack([h for h, _ in msgs])
            await S["redis"].incrby("audit:written", len(events))
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.error("audit writer %s", type(e).__name__)
            await asyncio.sleep(1)


async def lifecycle(app):
    sec = secrets_mod.make("mi-oms")
    S["hmac"] = (await sec.get("internal-hmac")).encode()
    S["cipher"] = FieldCipher(await sec.get("pii-data-key"))
    S["pool"] = await asyncpg.create_pool(host=config.HOST, port=config.PORTS["postgres"], database=config.DB_NAME,
                                          user=config.DB_USER, password=await sec.get("db-password"), min_size=4, max_size=16)
    S["redis"] = aioredis.Redis(host=config.HOST, port=config.REDIS_PORT, password=await sec.get("redis-password"))
    S["http"] = aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=200))
    S["blobs"] = await blobstore.make(sec)
    S["queue"] = await queue.make(sec, S["redis"])
    S["clients"], S["sanc"], S["prices"] = {}, {}, {}
    S["instruments"] = {r["symbol"]: r["ref_price"] for r in await S["pool"].fetch("SELECT symbol, ref_price FROM instruments")}
    tel.start()
    tasks = [asyncio.create_task(f()) for f in (market_data_loop, audit_relay_loop, audit_writer_loop)]
    log.info("started pid=%s platform=%s pii_encryption=%s documents=%s messaging=%s", os.getpid(), config.PLATFORM,
             S["cipher"].enabled, S["blobs"].kind, S["queue"].kind)
    yield
    for t in tasks:
        t.cancel()
    tel.flush()
    await S["http"].close(); await S["pool"].close(); await S["blobs"].close(); await S["queue"].close(); await S["redis"].aclose()


def main():
    uvloop.install()
    app = web.Application(middlewares=[internal_auth], client_max_size=config.MAX_BODY_BYTES * 2)
    app.cleanup_ctx.append(lifecycle)
    app.add_routes([
        web.post("/orders", place_order), web.get("/orders", blotter), web.get("/orders/{oid}", get_order),
        web.post("/orders/{oid}/cancel", cancel), web.get("/positions", positions),
        web.post("/clients", create_client), web.get("/clients/{cid}", read_client),
        web.delete("/clients/{cid}/pii", erase_client_pii), web.get("/clients/{cid}/pii-access", pii_access),
        web.post("/admin/settlement/run", run_settlement), web.get("/admin/audit/stats", audit_stats),
        web.post("/compliance/trade-report", trade_report), web.get("/compliance/reports", get_report),
        web.get("/compliance/audit", audit_search), web.get("/healthz", lambda r: web.Response(text="ok"))])
    web.run_app(app, host=config.HOST, port=config.PORTS["oms"], reuse_port=True, print=None, access_log=None)


if __name__ == "__main__":
    main()
