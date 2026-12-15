"""End-to-end run:
  1. start the on-prem estate, run every customer use case, security and privacy test against it
  2. find its capacity, run the market-open scenario, reconcile the books, run end-of-day settlement
  3. discover: build a measured profile of the estate
  4. derive Azure requirements, size the target, check the Azure template against them
  5. start the emulated Azure estate and repeat steps 1-2 with the SAME tests and the SAME load
  6. compare and write reports/REPORT.md
Usage:  .venv/bin/python run_all.py [--quick]
"""
import asyncio
import datetime
import json
import os
import pathlib
import subprocess
import sys
import time

import asyncpg
import httpx
import psutil

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from discovery import capture, requirements  # noqa: E402
from lab import stack                        # noqa: E402
from lab.data import synth                   # noqa: E402
from load import loadgen                     # noqa: E402

QUICK = "--quick" in sys.argv
API, IDP = "http://127.0.0.1:7000/api/v1", "http://127.0.0.1:7001"
REALM = {"onprem": "onprem", "azure": "entra/9f2c1d7e-0000-4000-8000-halvardlab000/v2.0"}
PROD = requirements.PROD
STEP_RATES = [200, 400, 600] if QUICK else [300, 500, 700, 850, 1000, 1150]
STEP_SECONDS = 4 if QUICK else 10
KNEE_P99_MS = 100
REPORTS = ROOT / "reports"
TODAY = str(datetime.date.today())


def say(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def harness(plat):
    return json.loads((ROOT / ".run" / plat / "harness.json").read_text())


def tokens(plat, h):
    c = httpx.Client()
    def mint(sub, roles, client=None):
        return c.post(f"{IDP}/{REALM[plat]}/token", json={"test_key": h["test_key"], "sub": sub, "roles": roles, "client_id": client}).json()["access_token"]
    traders = [(f"C{i:05d}", mint(f"trader{i}", ["trader"], f"C{i:05d}")) for i in range(synth.N_LOAD_CLIENTS)]
    return traders, {"Authorization": "Bearer " + mint("ops.user", ["ops"])}


def cpu_snapshot(h):
    """CPU seconds consumed so far by each tier's processes."""
    groups = {k: list(v) for k, v in h["pids"].items()}
    out = {}
    for name, pids in groups.items():
        total = 0.0
        for pid in pids:
            try:
                p = psutil.Process(pid)
                for q in [p] + p.children(recursive=True):
                    t = q.cpu_times(); total += t.user + t.system
            except psutil.NoSuchProcess:
                pass
        out[name] = total
    out["postgres"] = sum(p.cpu_times().user + p.cpu_times().system for p in psutil.process_iter(["name"]) if p.info["name"] == "postgres")
    return out


def db(h, sql, *args):
    async def go():
        d = h["db"]
        c = await asyncpg.connect(host="127.0.0.1", port=55432, database=d["name"], user=d["user"], password=d["password"])
        try:
            return await c.fetch(sql, *args)
        finally:
            await c.close()
    return asyncio.run(go())


def drain(ops, timeout=90):
    end = time.time() + timeout; s = {}
    while time.time() < end:
        s = httpx.get(f"{API}/admin/audit/stats", headers=ops).json()
        if s["outbox_pending"] == 0 and s["queue_depth"] == 0 and s["written"] >= s["produced"]:
            break
        time.sleep(0.5)
    return s


def run_tests(plat):
    r = subprocess.run([str(ROOT / ".venv/bin/python"), "-m", "pytest", "tests", "-q", "-p", "no:cacheprovider"],
                       env={**os.environ, "LAB_PLATFORM": plat}, cwd=ROOT, capture_output=True, text=True)
    res = json.loads((ROOT / ".run" / plat / "results-tests.json").read_text())
    say(f"  tests: {r.stdout.strip().splitlines()[-1]}")
    return res


def find_capacity(plat):
    stack.up(plat); h = harness(plat); tr, _ = tokens(plat, h)
    res = loadgen.run(API, tr, [(STEP_SECONDS, r) for r in STEP_RATES], names=[f"{r} req/s" for r in STEP_RATES])
    steps, knee = [], None
    for p in res["phases"]:
        po = p["ops"]["place_order"]
        ok = (po["p99_ms"] or 1e9) <= KNEE_P99_MS and p["error_rate"] <= 0.001 and p["achieved_rps"] >= 0.95 * p["target_rps"]
        steps.append({"target_rps": p["target_rps"], "achieved_rps": p["achieved_rps"], "orders_per_sec": p["orders_per_sec"],
                      "order_p50_ms": po["p50_ms"], "order_p99_ms": po["p99_ms"], "error_rate": p["error_rate"], "within_limits": ok})
    for s in steps:
        if not s["within_limits"]:
            break
        knee = s
    knee = knee or steps[0]
    return {"definition": f"highest stepped rate with order p99 <= {KNEE_P99_MS} ms, errors <= 0.1% and no shortfall",
            "requests_per_sec": knee["target_rps"], "orders_per_sec": knee["orders_per_sec"], "steps": steps,
            "limited_by_test_range": all(s["within_limits"] for s in steps)}


def scenario(plat, steady_rps, burst_rps):
    """The customer day in miniature: steady trading, the market-open burst, then recovery."""
    stack.up(plat); h = harness(plat); tr, ops = tokens(plat, h)
    d = (4, 8, 6, 6) if QUICK else (6, 20, 12, 12)
    phases = [(d[0], steady_rps), (d[1], steady_rps), (d[2], burst_rps), (d[3], steady_rps)]
    cpu0 = cpu_snapshot(h)
    res = loadgen.run(API, tr, phases, names=["warm-up", "steady", "market-open burst", "recovery"])
    cpu1 = cpu_snapshot(h)
    reqs = sum(p["requests"] for p in res["phases"])
    cpu_per_req = {k: round((cpu1[k] - cpu0.get(k, 0)) / reqs, 6) for k in cpu1}

    stats = drain(ops)
    q = lambda sql: db(h, sql)[0][0]
    integrity = {
        "orders": q("SELECT count(*) FROM orders"), "trades": q("SELECT count(*) FROM trades"),
        "orders_never_completed": q("SELECT count(*) FROM orders WHERE status='NEW'"),
        "executed_orders_without_exactly_one_trade": q(
            "SELECT count(*) FROM orders o WHERE status IN ('FILLED','PARTIAL','CANCELLED') AND filled_qty > 0 "
            "AND (SELECT count(*) FROM trades t WHERE t.order_id = o.order_id) <> 1"),
        "positions_not_matching_trades": q(
            "SELECT count(*) FROM (SELECT client_id, symbol, sum(CASE side WHEN 'BUY' THEN qty ELSE -qty END) q FROM trades GROUP BY 1,2) t "
            "FULL JOIN positions p USING (client_id, symbol) WHERE t.q IS DISTINCT FROM p.qty"),
        "audit_events_produced": stats.get("produced"), "audit_events_stored": stats.get("written"),
    }
    integrity["reconciles"] = (integrity["orders_never_completed"] == 0 and integrity["executed_orders_without_exactly_one_trade"] == 0
                               and integrity["positions_not_matching_trades"] == 0 and integrity["audit_events_produced"] == integrity["audit_events_stored"])
    sizes = {"orders": integrity["orders"],
             "db_bytes_per_order": round(q("SELECT pg_total_relation_size('orders') + pg_total_relation_size('trades')") / max(1, integrity["orders"])),
             "db_total_mb": round(q("SELECT pg_database_size(current_database())") / 1e6, 1)}
    if plat == "onprem":
        audit_bytes = sum(p.stat().st_size for p in (ROOT / ".run/onprem/fileshare/audit").rglob("*") if p.is_file())
    else:
        from azure.storage.blob import BlobServiceClient
        cc = BlobServiceClient.from_connection_string(h["storage_connection_string"]).get_container_client("audit")
        audit_bytes = sum(b.size for b in cc.list_blobs())
    sizes["audit_bytes_per_order"] = round(audit_bytes / max(1, integrity["orders"]))

    r = httpx.post(f"{API}/admin/settlement/run", headers=ops, json={"trade_date": TODAY}, timeout=300).json()
    settlement = {**r, "trades_per_sec": round(r["trades"] / r["seconds"]) if r.get("seconds") else None}
    routes, deps, peak = capture.read_telemetry(ROOT / ".run" / plat)
    return {"rates": {"steady_rps": steady_rps, "burst_rps": burst_rps}, "phases": res["phases"], "cpu_per_request": cpu_per_req,
            "integrity": integrity, "data": sizes, "settlement": settlement,
            "telemetry": {"use_cases": routes, "dependencies": deps, "peak_rps": peak}}


def estate(plat, rates=None):
    say(f"[{plat}] starting estate and running use-case, security and privacy tests")
    stack.up(plat)
    out = {"tests": run_tests(plat)}
    say(f"[{plat}] finding capacity with stepped load")
    out["capacity"] = find_capacity(plat)
    say(f"  capacity: {out['capacity']['requests_per_sec']} req/s ({out['capacity']['orders_per_sec']} orders/s)")
    if rates is None:
        burst = round(0.8 * out["capacity"]["requests_per_sec"])
        ratio = PROD["peak_orders_per_sec"] / PROD["steady_orders_per_sec"]
        rates = (round(burst / ratio), burst)
    say(f"[{plat}] market-open scenario: steady {rates[0]} req/s, burst {rates[1]} req/s")
    out.update(scenario(plat, *rates))
    st = next(p for p in out["phases"] if p["phase"] == "steady"); bu = next(p for p in out["phases"] if p["phase"] == "market-open burst")
    say(f"  steady order p99 {st['ops']['place_order']['p99_ms']} ms, burst p99 {bu['ops']['place_order']['p99_ms']} ms, "
        f"errors {sum(p['errors'] for p in out['phases'])}, books reconcile: {out['integrity']['reconciles']}")
    stack.down(plat)
    return out, rates


def main():
    REPORTS.mkdir(exist_ok=True)
    t0 = time.time()
    onprem, rates = estate("onprem")
    say("discovery: profiling the on-prem estate")
    profile = capture.build_profile(onprem)
    (REPORTS / "discovery-profile.json").write_text(json.dumps(profile, indent=1))
    sizing = requirements.size(profile)
    prices = requirements.fetch_prices()
    costs = requirements.cost(sizing, prices)
    (ROOT / "azure" / "params.generated.json").write_text(json.dumps(requirements.template_params(sizing), indent=1))
    say("azure: compiling the landing-zone template and checking it against the requirements")
    pc = subprocess.run([str(ROOT / ".venv/bin/python"), "azure/policy_check.py", "--self-test"], cwd=ROOT, capture_output=True, text=True)
    policy = json.loads((ROOT / "azure/build/policy-results.json").read_text())
    say(f"  template: {sum(c['passed'] for c in policy['checks'])}/{len(policy['checks'])} checks, "
        f"{sum(s['caught'] for s in policy['self_test'])}/{len(policy['self_test'])} deliberate weakenings caught")
    azure, _ = estate("azure", rates)
    stack.down(everything=True)
    # Refine the sizing with what the Azure estate itself cost per request (SDK and encryption overhead).
    sizing_initial = sizing
    worst = {k: max(v, azure["cpu_per_request"].get(k, 0)) for k, v in profile["cpu_seconds_per_request"].items()}
    sizing = requirements.size({**profile, "cpu_seconds_per_request": worst})
    sizing["initial_from_on_prem_only"] = {k: sizing_initial[k] for k in ("vcpu_needed", "web_nodes", "app_nodes", "db")}
    costs = requirements.cost(sizing, prices)
    (ROOT / "azure" / "params.generated.json").write_text(json.dumps(requirements.template_params(sizing), indent=1))
    results = {"generated": datetime.datetime.now().isoformat(timespec="seconds"), "quick": QUICK, "production_profile": PROD,
               "requirements": requirements.requirement_text(), "discovery": profile, "sizing": sizing, "cost": costs,
               "template": policy, "onprem": onprem, "azure": azure, "minutes": round((time.time() - t0) / 60, 1)}
    (REPORTS / "results.json").write_text(json.dumps(results, indent=1))
    import report
    verdict = report.write(results)
    say(f"done in {results['minutes']} min -> reports/REPORT.md, reports/AZURE_REQUIREMENTS.md")
    say(verdict)


if __name__ == "__main__":
    main()
