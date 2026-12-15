"""Discovery: turn what was observed on the running on-prem estate into a factual profile.
Nothing here is typed in by hand except the catalogue of what each system *is*; every number is measured."""
import json
import pathlib

from lab.common.telemetry import BUCKETS, percentile_from_buckets

ROOT = pathlib.Path(__file__).resolve().parents[1]

# What each observed dependency is, and what happens to it in the move.
CATALOGUE = {
    "web-tier":   {"system": "API gateway (web tier)", "kind": "bank application", "on_prem": "Reverse-proxy servers in the DMZ", "disposition": "migrate", "azure": "AKS web node pool behind Application Gateway WAF v2"},
    "app-tier":   {"system": "Order management service (application tier)", "kind": "bank application", "on_prem": "Application servers", "disposition": "migrate", "azure": "AKS application node pool"},
    "database":   {"system": "Trading database (data tier)", "kind": "bank platform", "on_prem": "PostgreSQL on dedicated servers", "disposition": "migrate", "azure": "Azure Database for PostgreSQL Flexible Server, zone-redundant"},
    "cache":      {"system": "Exposure and screening cache", "kind": "bank platform", "on_prem": "In-memory cache cluster", "disposition": "migrate", "azure": "Azure Managed Redis"},
    "messaging":  {"system": "Audit event broker", "kind": "bank platform", "on_prem": "Message broker", "disposition": "migrate", "azure": "Service Bus Premium"},
    "documents":  {"system": "Audit, report and settlement file store", "kind": "bank platform", "on_prem": "File server (NAS)", "disposition": "migrate", "azure": "Blob Storage with write-once retention"},
    "identity":   {"system": "Identity provider", "kind": "bank platform", "on_prem": "On-prem identity provider", "disposition": "migrate", "azure": "Microsoft Entra ID"},
    "secrets":    {"system": "Credential storage", "kind": "bank platform", "on_prem": "Properties files on servers", "disposition": "replace", "azure": "Key Vault (HSM-backed) with managed identities"},
    "exchange":   {"system": "Exchange order gateway", "kind": "external (market)", "on_prem": "FIX sessions from co-location", "disposition": "stays on-prem", "azure": "Reached over ExpressRoute"},
    "marketdata": {"system": "Market-data feed", "kind": "external (vendor)", "on_prem": "Vendor feed handlers", "disposition": "stays external", "azure": "Vendor cloud delivery or ExpressRoute"},
    "sanctions":  {"system": "Sanctions screening service", "kind": "external (vendor)", "on_prem": "Vendor API", "disposition": "stays external", "azure": "Vendor API via firewall allow-list"},
    "swift":      {"system": "SWIFT gateway", "kind": "external (network)", "on_prem": "SWIFT Alliance gateway", "disposition": "stays on-prem", "azure": "Reached over ExpressRoute"},
    "refdata":    {"system": "Reference-data mainframe", "kind": "bank legacy", "on_prem": "Mainframe", "disposition": "stays on-prem", "azure": "Reached over ExpressRoute"},
}


def _merge(a, b):
    return [a[0] + b[0], a[1] + b[1], a[2] + b[2], [x + y for x, y in zip(a[3], b[3])]]


def _stat(h):
    n, err, total, buckets = h
    return {"calls": n, "errors": err, "mean_ms": round(total / n, 2) if n else None,
            "p50_ms": round(percentile_from_buckets(buckets, 0.5), 2) if n else None,
            "p99_ms": round(percentile_from_buckets(buckets, 0.99), 2) if n else None}


def read_telemetry(run_dir: pathlib.Path):
    """Aggregate the per-second telemetry files written by the web and application tiers."""
    routes, deps, per_sec = {}, {}, {}
    zero = lambda: [0, 0, 0.0, [0] * (len(BUCKETS) + 1)]
    for f in (run_dir / "telemetry").glob("*.jsonl"):
        for line in f.read_text().splitlines():
            rec = json.loads(line)
            for k, h in rec["routes"].items():
                routes[k] = _merge(routes.get(k, zero()), h)
                if rec["service"] == "gateway":
                    sec = int(rec["ts"]); per_sec[sec] = per_sec.get(sec, 0) + h[0]
            for k, h in rec["deps"].items():
                deps[k] = _merge(deps.get(k, zero()), h)
    return ({k: _stat(v) for k, v in sorted(routes.items())}, {k: _stat(v) for k, v in sorted(deps.items())},
            max(per_sec.values()) if per_sec else 0)


def build_profile(onprem: dict) -> dict:
    """onprem: the measurements gathered by run_all for the on-prem estate."""
    deps = onprem["telemetry"]["dependencies"]
    inventory = []
    for key, meta in CATALOGUE.items():
        obs = deps.get(key)
        how = (f"{obs['calls']:,} calls observed, median {obs['p50_ms']} ms" if obs else
               {"web-tier": "entry point for all client traffic", "identity": "token issuer seen on every request",
                "secrets": "credentials file found on the servers", "refdata": "instrument master loaded from it at start of day"}.get(key, "configured"))
        inventory.append({"id": key, **meta, "observed": how})
    total = sum(v["calls"] for k, v in onprem["telemetry"]["use_cases"].items() if k != "unknown")
    mix = {k: round(v["calls"] / total, 3) for k, v in onprem["telemetry"]["use_cases"].items() if total and v["calls"] / total >= 0.005}
    findings = [{"id": t["cid"], "finding": t["title"], "requirement": t["requirement"]} for t in onprem["tests"] if t["outcome"] == "baseline-gap"]
    return {"estate": "on-prem", "inventory": inventory, "observed_request_mix": mix,
            "use_case_latency": onprem["telemetry"]["use_cases"], "peak_requests_per_sec_observed": onprem["telemetry"]["peak_rps"],
            "capacity": onprem["capacity"], "cpu_seconds_per_request": onprem["cpu_per_request"],
            "data": onprem["data"], "settlement": onprem["settlement"], "posture_findings": findings}
