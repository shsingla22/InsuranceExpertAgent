"""Turns the discovery profile plus the bank's production targets into Azure requirements:
a sized bill of materials, template parameters, and a cost estimate from Azure's public price list."""
import datetime
import json
import math
import pathlib
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
PROD = json.loads((ROOT / "bank" / "production_profile.json").read_text())
TARGET_UTILISATION = 0.5        # run at half load at peak, so a zone can be lost without breaching the SLO
NODE_VCPU = 16
DB_SIZES = [2, 4, 8, 16, 20, 32, 48, 64, 96]
PRICE_CACHE = ROOT / "azure" / "prices.cache.json"

REQUIREMENTS = [
    ("REQ-SCALE-01", "Scale", "Sustain {peak:,} orders a second for {mins} minutes with 99% of orders acknowledged within {slo} ms."),
    ("REQ-SCALE-02", "Scale", "Absorb the market-open burst ({ratio}x the steady rate) without errors and return to normal response times afterwards."),
    ("REQ-SCALE-03", "Scale", "Settle {eod:,} trades at end of day inside a {window}-minute window."),
    ("REQ-SCALE-04", "Scale", "Lose or duplicate nothing under load: orders, trades, positions and the audit trail must reconcile exactly."),
    ("REQ-SEC-01", "Security", "Authenticate every request with a signed, unexpired token from the bank's identity provider (Entra ID on Azure)."),
    ("REQ-SEC-02", "Security", "Keep each client's orders and positions invisible and untouchable to every other client."),
    ("REQ-SEC-03", "Security", "Restrict settlement, onboarding, compliance and erasure functions to the staff role that owns them."),
    ("REQ-SEC-04", "Security", "Reject malformed, oversized and hostile input; never build database commands from user input."),
    ("REQ-SEC-05", "Security", "Throttle abusive clients and block known attack patterns at the edge."),
    ("REQ-SEC-06", "Security", "Expose nothing to the internet except the web application firewall; segment web, application and data tiers."),
    ("REQ-SEC-07", "Security", "Encrypt all traffic with TLS 1.2 or later and send browser-hardening headers."),
    ("REQ-SEC-08", "Security", "Require authenticated, least-privilege access to every data service."),
    ("REQ-SEC-09", "Security", "Store no credentials in files, environment or code: workloads use managed identities and Key Vault."),
    ("REQ-SEC-10", "Security", "Send audit logs from every service to central monitoring."),
    ("REQ-PRIV-01", "Privacy", "Show personal data in full only to authorised staff; mask it for everyone else."),
    ("REQ-PRIV-02", "Privacy", "Record who read or changed personal data, and when."),
    ("REQ-PRIV-03", "Privacy", "Keep personal data out of logs, telemetry, the audit trail, caches and message queues."),
    ("REQ-PRIV-04", "Privacy", "Encrypt personal data field by field, and all stored data with keys the bank controls in an HSM."),
    ("REQ-PRIV-05", "Privacy", "Send third parties only the minimum personal data they need."),
    ("REQ-PRIV-06", "Privacy", "Erase a client's personal data on request while keeping the trade records the law requires."),
    ("REQ-PRIV-07", "Privacy", "Use only synthetic data in test environments."),
    ("REQ-PRIV-08", "Privacy", "Keep all data in the United Kingdom ({regions})."),
    ("REQ-PRIV-09", "Privacy", "Keep the audit trail unalterable for {years} years."),
    ("REQ-RES-01", "Resilience", "Survive the loss of a data-centre zone with no data loss and recovery within {rto} minutes."),
]


def requirement_text():
    s, p = PROD["slo"], PROD["privacy"]
    fmt = dict(peak=PROD["peak_orders_per_sec"], mins=PROD["peak_duration_minutes"], slo=s["order_ack_p99_ms"],
               ratio=round(PROD["peak_orders_per_sec"] / PROD["steady_orders_per_sec"], 1), eod=s["eod_trades"], window=s["eod_window_minutes"],
               regions=" and ".join(p["data_residency_regions"]), years=p["audit_retention_years"], rto=PROD["availability"]["rto_zone_minutes"])
    return [{"id": i, "area": a, "text": t.format(**fmt)} for i, a, t in REQUIREMENTS]


def _price(filter_):
    url = "https://prices.azure.com/api/retail/prices?" + urllib.parse.urlencode({"$filter": filter_})
    with urllib.request.urlopen(url, timeout=20) as r:
        return json.load(r)["Items"]


def fetch_prices():
    """Live list prices (USD, UK South, pay-as-you-go). Falls back to the last saved copy when offline."""
    try:
        vm = _price("armRegionName eq 'uksouth' and priceType eq 'Consumption' and armSkuName eq 'Standard_D16ds_v5' and serviceName eq 'Virtual Machines'")
        vm = [i for i in vm if "Windows" not in i["productName"]]
        db = _price("armRegionName eq 'uksouth' and priceType eq 'Consumption' and serviceName eq 'Azure Database for PostgreSQL' "
                    "and contains(productName,'Memory Optimized Edsv5')")
        out = {"fetched": str(datetime.date.today()), "currency": "USD", "region": "uksouth", "source": "prices.azure.com retail price API",
               "vm_d16ds_v5_hour": next(i["retailPrice"] for i in vm if i["skuName"] == "Standard_D16ds_v5"),
               "vm_d16ds_v5_spot_hour": next(i["retailPrice"] for i in vm if i["skuName"].endswith("Spot")),
               "postgres_memopt_vcore_hour": min(i["retailPrice"] for i in db if i["meterName"] == "vCore" and i["skuName"] in ("vCore", "1 vCore"))}
        PRICE_CACHE.write_text(json.dumps(out, indent=1))
        return out
    except Exception as e:
        if PRICE_CACHE.exists():
            return {**json.loads(PRICE_CACHE.read_text()), "note": f"offline, using saved prices ({type(e).__name__})"}
        return None


def size(profile: dict) -> dict:
    mix = PROD["request_mix"]
    peak_rps = PROD["peak_orders_per_sec"] / mix["place_order"]
    cpu = profile["cpu_seconds_per_request"]
    need = {tier: peak_rps * cpu.get(tier, 0) / TARGET_UTILISATION for tier in ("gateway", "oms", "postgres", "redis")}
    nodes = lambda v: max(3, math.ceil(v / NODE_VCPU / 3) * 3)          # whole nodes, equal across three zones
    db_vcpu = need["postgres"]
    db_fit = next((s for s in DB_SIZES if s >= db_vcpu), None)
    shards = 1 if db_fit else math.ceil(db_vcpu / DB_SIZES[-1])
    d = profile["data"]
    days = 252
    db_growth_gb_year = d["db_bytes_per_order"] * PROD["orders_per_day"] * days / 1e9
    audit_gb = d["audit_bytes_per_order"] * PROD["orders_per_day"] * days * PROD["privacy"]["audit_retention_years"] / 1e9
    s = profile["settlement"]
    eod_needed = PROD["slo"]["eod_trades"] / (PROD["slo"]["eod_window_minutes"] * 60)
    lab_cap = profile["capacity"]["orders_per_sec"]
    return {
        "method": "CPU cost per request measured on the running estate x production peak rate / target utilisation",
        "assumptions": [
            f"Peak of {PROD['peak_orders_per_sec']:,} orders/s is {peak_rps:,.0f} requests/s at the production request mix.",
            f"Tiers run at {int(TARGET_UTILISATION * 100)}% CPU at peak so one of three zones can fail without overload.",
            "CPU cost per request scales linearly with load. This holds until a shared resource saturates, which only a full-scale run can show.",
            "CPU costs were measured on this lab's application code. The bank's real code will have different costs; the method is what transfers.",
        ],
        "peak_requests_per_sec": round(peak_rps),
        "scale_factor_vs_lab": round(PROD["peak_orders_per_sec"] / lab_cap, 1) if lab_cap else None,
        "vcpu_needed": {k: round(v, 1) for k, v in need.items()},
        "web_nodes": nodes(need["gateway"]), "app_nodes": nodes(need["oms"]),
        "db": {"vcpu_needed": round(db_vcpu, 1), "fits_single_server": bool(db_fit), "sku_vcores": db_fit or DB_SIZES[-1], "shards": shards},
        "db_growth_gb_per_year": round(db_growth_gb_year), "audit_store_gb_at_retention": round(audit_gb),
        "eod": {"needed_trades_per_sec": round(eod_needed), "lab_trades_per_sec": s.get("trades_per_sec"),
                "meets_at_lab_rate": bool(s.get("trades_per_sec") and s["trades_per_sec"] >= eod_needed)},
    }


def cost(sizing: dict, prices: dict | None) -> dict | None:
    if not prices:
        return None
    nodes = sizing["web_nodes"] + sizing["app_nodes"]
    db_vcores = sizing["db"]["sku_vcores"] * sizing["db"]["shards"] * 2            # zone-redundant HA doubles compute
    hourly = nodes * prices["vm_d16ds_v5_hour"] + db_vcores * prices["postgres_memopt_vcore_hour"]
    loadgen_nodes = sizing["web_nodes"]                                            # assumption: generators need as much CPU as the web tier
    burst_hours = 4
    burst = burst_hours * (hourly + loadgen_nodes * prices["vm_d16ds_v5_spot_hour"])
    return {"scope": "Compute nodes and database compute only. Excludes storage, networking, firewall, ExpressRoute, Redis, Service Bus, licences and support.",
            "hourly_usd": round(hourly, 2), "always_on_month_usd": round(hourly * 730), "full_scale_burst_hours": burst_hours,
            "one_full_scale_burst_usd": round(burst), "burst_as_share_of_month": round(burst / (hourly * 730), 4), "prices": prices}


def template_params(sizing: dict) -> dict:
    return {"$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#", "contentVersion": "1.0.0.0",
            "parameters": {"webNodeCount": {"value": sizing["web_nodes"]}, "appNodeCount": {"value": sizing["app_nodes"]},
                           "dbSkuName": {"value": f"Standard_E{sizing['db']['sku_vcores']}ds_v5"},
                           "dbStorageGb": {"value": min(32768, max(1024, 2 ** math.ceil(math.log2(max(1, sizing["db_growth_gb_per_year"] * 2)))))},
                           "adminGroupObjectId": {"value": "00000000-0000-0000-0000-000000000000"},
                           "tlsCertKeyVaultRef": {"value": "https://halvardomskv.vault.azure.net/secrets/client-facing-tls"}}}
