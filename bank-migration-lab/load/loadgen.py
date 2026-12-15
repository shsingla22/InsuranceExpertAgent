"""Open-loop load generator. Requests are sent on a timetable (Poisson arrivals at the target rate)
whether or not earlier ones have returned, the way real clients behave. A closed-loop generator would
slow down when the system slows down and hide exactly the overload this is meant to reveal.

Works against any base URL, so the same file drives the lab estates and a real Azure deployment."""
import asyncio
import collections
import json
import multiprocessing as mp
import pathlib
import random
import sys
import time
import uuid

import aiohttp

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from lab.data import synth  # noqa: E402

MIX = json.loads((ROOT / "bank" / "production_profile.json").read_text())["request_mix"]
OPS = list(MIX)
WEIGHTS = [MIX[o] for o in OPS]
INSTR = [i for i in synth.instruments() if not i["symbol"].startswith("TST")]
MAX_IN_FLIGHT = 3000


async def _worker(base, tokens, phases, seed):
    rnd = random.Random(seed)
    samples = collections.defaultdict(list)       # (phase, op) -> [ms]
    errors = collections.Counter(); statuses = collections.Counter()
    cancellable = collections.deque(maxlen=5000); recent = collections.deque(maxlen=5000)
    in_flight = 0

    async def one(sess, phase, op):
        nonlocal in_flight
        cid, tok = rnd.choice(tokens)
        h = {"Authorization": "Bearer " + tok}
        if op == "cancel_order":
            if cancellable:
                cid, tok, oid = cancellable.popleft(); h = {"Authorization": "Bearer " + tok}
            else:
                op = "order_status"
        if op == "order_status" and recent:
            cid, tok, oid = rnd.choice(recent); h = {"Authorization": "Bearer " + tok}
        t = time.perf_counter(); st = 0
        try:
            if op == "place_order":
                i = rnd.choice(INSTR)
                body = {"symbol": i["symbol"], "side": rnd.choice(("BUY", "SELL")), "qty": rnd.randint(1, 500),
                        "idempotency_key": uuid.uuid4().hex}
                if rnd.random() < 0.5:
                    body["limit_price"] = round(i["ref_price"] * rnd.uniform(0.99, 1.01), 2)
                async with sess.post(base + "/orders", json=body, headers=h) as r:
                    st = r.status; d = await r.json()
                if st == 201:
                    recent.append((cid, tok, d["order_id"]))
                    if d["status"] == "PARTIAL":
                        cancellable.append((cid, tok, d["order_id"]))
            elif op == "cancel_order":
                async with sess.post(f"{base}/orders/{oid}/cancel", headers=h) as r:
                    st = r.status; await r.read()
            elif op == "order_status":
                path = f"/orders/{oid}" if recent else "/orders?limit=20"
                async with sess.get(base + path, headers=h) as r:
                    st = r.status; await r.read()
            else:
                async with sess.get(base + "/positions", headers=h) as r:
                    st = r.status; await r.read()
        except Exception:
            st = 599
        ms = (time.perf_counter() - t) * 1000
        samples[(phase, op)].append(ms); statuses[st] += 1
        # business rejections (422) and lost cancel races (409) are correct behaviour, not failures
        if st >= 500 or st in (0, 401, 403, 429):
            errors[(phase, op)] += 1
        in_flight -= 1

    conn = aiohttp.TCPConnector(limit=0)
    async with aiohttp.ClientSession(connector=conn, timeout=aiohttp.ClientTimeout(total=10)) as sess:
        pending = set(); sent = collections.Counter(); shed = collections.Counter(); wall = {}
        for pi, (dur, rate) in enumerate(phases):
            start = time.perf_counter(); nxt = start; end = start + dur
            while True:
                now = time.perf_counter()
                if now >= end:
                    break
                if nxt > now:
                    await asyncio.sleep(min(nxt - now, 0.002) if nxt - now < 0.002 else nxt - now)
                    continue
                nxt += rnd.expovariate(rate)
                if in_flight >= MAX_IN_FLIGHT:
                    shed[pi] += 1
                    continue
                in_flight += 1; sent[pi] += 1
                t = asyncio.create_task(one(sess, pi, rnd.choices(OPS, WEIGHTS)[0]))
                pending.add(t); t.add_done_callback(pending.discard)
            wall[pi] = time.perf_counter() - start
        if pending:
            await asyncio.wait(pending, timeout=15)
    return {"samples": {f"{p}|{o}": v for (p, o), v in samples.items()}, "errors": {f"{p}|{o}": v for (p, o), v in errors.items()},
            "sent": dict(sent), "shed": dict(shed), "wall": wall, "statuses": dict(statuses)}


def _run_worker(args):
    try:
        import uvloop
        uvloop.install()
    except ImportError:
        pass
    return asyncio.run(_worker(*args))


def pct(v, q):
    if not v:
        return None
    v = sorted(v)
    return round(v[min(len(v) - 1, int(q * len(v)))], 2)


def run(base, tokens, phases, procs=2, names=None):
    """phases: [(seconds, requests_per_second)]. Returns per-phase, per-operation latency and error figures."""
    split = [(d, r / procs) for d, r in phases]
    with mp.get_context("spawn").Pool(procs) as pool:
        parts = pool.map(_run_worker, [(base, tokens, split, 1000 + i) for i in range(procs)])
    out = []
    for pi, (dur, rate) in enumerate(phases):
        ops = {}; tot = err = 0
        for op in OPS:
            v = [x for p in parts for x in p["samples"].get(f"{pi}|{op}", [])]
            e = sum(p["errors"].get(f"{pi}|{op}", 0) for p in parts)
            tot += len(v); err += e
            ops[op] = {"count": len(v), "errors": e, "p50_ms": pct(v, 0.5), "p95_ms": pct(v, 0.95), "p99_ms": pct(v, 0.99),
                       "max_ms": round(max(v), 2) if v else None}
        shed = sum(p["shed"].get(pi, p["shed"].get(str(pi), 0)) for p in parts)
        out.append({"phase": names[pi] if names else f"phase{pi}", "seconds": dur, "target_rps": rate,
                    "achieved_rps": round(tot / dur, 1), "orders_per_sec": round(ops["place_order"]["count"] / dur, 1),
                    "requests": tot, "errors": err + shed, "shed": shed,
                    "error_rate": round((err + shed) / max(1, tot + shed), 5), "ops": ops})
    statuses = collections.Counter()
    for p in parts:
        statuses.update({str(k): v for k, v in p["statuses"].items()})
    return {"phases": out, "statuses": dict(statuses)}
