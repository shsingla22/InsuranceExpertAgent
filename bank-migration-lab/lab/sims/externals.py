"""Stand-ins for the systems the trading platform depends on that are NOT Azure services and are not
being migrated. Each reproduces realistic response times and can be told to fail, so resilience and
scale results are not flattered by instant, always-up mocks.

  /refdata/*     reference-data mainframe (instrument master)
  /marketdata/*  market-data vendor feed
  /sanctions/*   third-party sanctions-screening service
  /exchange/*    exchange order gateway (FIX in production; HTTP here)
  /swift/*       SWIFT gateway for settlement instructions
"""
import asyncio
import random
import uuid

from aiohttp import web

from lab import config
from lab.data import synth

STATE = {"exchange_fail_rate": 0.0, "exchange_down": False, "latency_scale": 1.0}
STATS = {"exchange_orders": 0, "exchange_cancels": 0, "swift_messages": 0, "sanctions_calls": 0,
         "sanctions_fields_seen": set(), "refdata_calls": 0}
INSTRUMENTS = synth.instruments()
PRICES = {i["symbol"]: i["ref_price"] for i in INSTRUMENTS}
EXCH_ORDERS = {}


async def _lat(mean_ms, jitter=0.35):
    await asyncio.sleep(max(0.0002, random.lognormvariate(0, jitter) * mean_ms * STATE["latency_scale"] / 1000))


async def _walk(app):
    async def loop():
        syms = list(PRICES)
        while True:
            await asyncio.sleep(0.1)
            for s in random.sample(syms, max(1, len(syms) // 10)):
                if not s.startswith("TST"):
                    PRICES[s] = round(max(1.0, PRICES[s] * (1 + random.gauss(0, 0.0005))), 4)
    t = asyncio.create_task(loop())
    yield
    t.cancel()


async def refdata(request):
    STATS["refdata_calls"] += 1
    await _lat(20)
    return web.json_response(INSTRUMENTS)


async def snapshot(request):
    await _lat(1)
    return web.json_response(PRICES)


async def sanctions(request):
    b = await request.json()
    STATS["sanctions_calls"] += 1
    STATS["sanctions_fields_seen"].update(b.keys())
    await _lat(8)
    return web.json_response({"status": "HIT" if b.get("client_ref") in synth.SANCTIONED else "CLEAR"})


async def exch_new(request):
    b = await request.json()
    if STATE["exchange_down"] or random.random() < STATE["exchange_fail_rate"]:
        await _lat(2)
        return web.json_response({"error": "exchange unavailable"}, status=503)
    await _lat(3)
    STATS["exchange_orders"] += 1
    eid = "X" + uuid.uuid4().hex[:16]
    sym, qty = b["symbol"], int(b["qty"])
    px = b.get("limit_price") or PRICES.get(sym, 0)
    partial = sym == "TSTP" or (sym != "TSTF" and random.random() < 0.15)
    filled = qty // 2 if partial else qty
    EXCH_ORDERS[eid] = {"open": qty - filled}
    if len(EXCH_ORDERS) > 200000:
        for k in list(EXCH_ORDERS)[:100000]:
            del EXCH_ORDERS[k]
    return web.json_response({"exch_order_id": eid, "filled_qty": filled, "fill_price": px,
                              "status": "PARTIAL" if partial else "FILLED"})


async def exch_cancel(request):
    await _lat(2)
    if STATE["exchange_down"]:
        return web.json_response({"error": "exchange unavailable"}, status=503)
    STATS["exchange_cancels"] += 1
    o = EXCH_ORDERS.get(request.match_info["eid"])
    if not o or o["open"] <= 0:
        return web.json_response({"cancelled": False}, status=409)
    o["open"] = 0
    return web.json_response({"cancelled": True})


async def swift(request):
    b = await request.json()
    await _lat(4 + 0.02 * len(b["messages"]))
    STATS["swift_messages"] += len(b["messages"])
    return web.json_response({"acks": [{"ref": m["ref"], "status": "ACK"} for m in b["messages"]]})


async def control(request):
    STATE.update(await request.json())
    return web.json_response(STATE)


async def stats(request):
    return web.json_response({**{k: v for k, v in STATS.items() if not isinstance(v, set)},
                              "sanctions_fields_seen": sorted(STATS["sanctions_fields_seen"]), "state": STATE})


def main():
    app = web.Application()
    app.cleanup_ctx.append(_walk)
    app.add_routes([web.get("/refdata/instruments", refdata), web.get("/marketdata/snapshot", snapshot),
                    web.post("/sanctions/screen", sanctions), web.post("/exchange/orders", exch_new),
                    web.post("/exchange/orders/{eid}/cancel", exch_cancel), web.post("/swift/messages", swift),
                    web.post("/_control", control), web.get("/_stats", stats),
                    web.get("/healthz", lambda r: web.Response(text="ok"))])
    web.run_app(app, host=config.HOST, port=config.PORTS["externals"], print=None, access_log=None)


if __name__ == "__main__":
    main()
