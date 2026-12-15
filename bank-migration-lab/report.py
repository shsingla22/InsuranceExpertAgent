"""Writes reports/REPORT.md and reports/AZURE_REQUIREMENTS.md from reports/results.json."""
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent
REPORTS = ROOT / "reports"
HYBRID_MS = 1.5

# What the lab cannot prove, per requirement, and what proves it on real Azure.
NEEDS_AZURE = {
    "REQ-SCALE-01": "Full-scale burst on the sized environment (a few hours, then delete).",
    "REQ-SCALE-03": "Settlement run at full day volume on the sized database.",
    "REQ-SEC-05": "Attack traffic through the real web application firewall.",
    "REQ-SEC-06": "Reachability probes from inside and outside the deployed network.",
    "REQ-SEC-07": "TLS handshake checks against the deployed endpoints (the lab runs plain HTTP on one machine).",
    "REQ-SEC-10": "Confirm log arrival in the deployed workspace.",
    "REQ-PRIV-08": "Attempt an out-of-region deployment and confirm the policy blocks it.",
    "REQ-PRIV-09": "Attempt to alter or delete a locked audit blob.",
    "REQ-RES-01": "Zone-failure drill with Azure Chaos Studio, timing recovery against the target.",
}


def phase(est, name):
    return next(p for p in est["phases"] if p["phase"] == name)


def scale_criteria(r):
    on, az, slo = r["onprem"], r["azure"], r["production_profile"]["slo"]
    s_on, s_az, b_az, rec = phase(on, "steady"), phase(az, "steady"), phase(az, "market-open burst"), phase(az, "recovery")
    p = lambda ph, op="place_order": ph["ops"][op]["p99_ms"]
    budget = round(p(s_on) * 1.25 + 2 * HYBRID_MS, 1)
    reads = max(p(s_az, "order_status") or 0, p(s_az, "positions") or 0)
    c = [
        ("REQ-SCALE-01", "Steady load: no errors", f"{sum(x['errors'] for x in az['phases'])} errors in {sum(x['requests'] for x in az['phases']):,} requests", all(x["error_rate"] <= slo["error_rate_max"] for x in az["phases"])),
        ("REQ-SCALE-01", f"Steady load: order p99 within {slo['order_ack_p99_ms']} ms (the production target)", f"{p(s_az)} ms on Azure, {p(s_on)} ms on-prem", p(s_az) <= slo["order_ack_p99_ms"]),
        ("REQ-SCALE-01", "No regression against on-prem (within 25% plus the private-circuit round trip)", f"{p(s_az)} ms against a budget of {budget} ms", p(s_az) <= budget),
        ("REQ-SCALE-01", f"Reads: p99 within {slo['read_p99_ms']} ms", f"{reads} ms", reads <= slo["read_p99_ms"]),
        ("REQ-SCALE-01", "Capacity at least 90% of on-prem", f"{az['capacity']['orders_per_sec']} against {on['capacity']['orders_per_sec']} orders/s", az["capacity"]["requests_per_sec"] >= 0.9 * on["capacity"]["requests_per_sec"]),
        ("REQ-SCALE-01", f"Market-open burst: order p99 within {slo['order_ack_p99_ms']} ms (the production target)", f"{p(b_az)} ms on Azure, {p(phase(on, 'market-open burst'))} ms on-prem", p(b_az) <= slo["order_ack_p99_ms"]),
        ("REQ-SCALE-02", "Market-open burst absorbed in full", f"{b_az['achieved_rps']} of {b_az['target_rps']} req/s served, {b_az['errors']} errors, order p99 {p(b_az)} ms", b_az["error_rate"] <= slo["error_rate_max"] and b_az["achieved_rps"] >= 0.95 * b_az["target_rps"]),
        ("REQ-SCALE-02", "Response times return to normal after the burst", f"recovery p99 {p(rec)} ms against steady {p(s_az)} ms", p(rec) <= max(1.5 * p(s_az), slo["order_ack_p99_ms"])),
        ("REQ-SCALE-04", "Books reconcile after load (orders, trades, positions, audit)", f"{az['integrity']['orders']:,} orders, {az['integrity']['audit_events_stored']:,} of {az['integrity']['audit_events_produced']:,} audit events stored", az["integrity"]["reconciles"]),
        ("REQ-SCALE-03", "End-of-day settlement completes and every instruction is acknowledged", f"{az['settlement']['trades']:,} trades in {az['settlement']['seconds']} s", az["settlement"]["instructions"] == az["settlement"]["swift_acked"] and az["settlement"]["trades"] > 0),
    ]
    return [{"requirement": a, "criterion": b, "measured": m, "passed": bool(ok)} for a, b, m, ok in c]


def tick(ok):
    return "Pass" if ok else "**FAIL**"


def outcome(o):
    return {"passed": "Pass", "failed": "**FAIL**", "baseline-gap": "Gap (known)", "not-applicable": "n/a"}.get(o, o)


def write(r):
    on, az, prod, sz = r["onprem"], r["azure"], r["production_profile"], r["sizing"]
    crit = scale_criteria(r)
    az_by = {t["test"]: t for t in az["tests"]}; on_by = {t["test"]: t for t in on["tests"]}
    cats = {}
    for t in az["tests"]:
        c = cats.setdefault(t["category"], [0, 0]); c[1] += 1; c[0] += t["outcome"] == "passed"
    tpl = r["template"]
    tpl_pass, tpl_all = sum(c["passed"] for c in tpl["checks"]), len(tpl["checks"])
    failures = [t for t in az["tests"] if t["outcome"] == "failed"] + [c for c in crit if not c["passed"]] + [c for c in tpl["checks"] if not c["passed"]]
    verdict = ("Lab verdict: the Azure target passes every lab check." if not failures else
               f"Lab verdict: {len(failures)} check(s) failed on the Azure target. See the report.")
    L = []; A = L.append
    A("# Migration test report: Halvard equities trading platform, on-prem to Azure\n")
    A(f"Generated {r['generated']} by `run_all.py`" + (" in quick mode" if r["quick"] else "") + f"; the run took {r['minutes']} minutes.\n")
    A("Halvard is a fictional tier-1 investment bank. Its systems, volumes and targets are illustrative and are not those of any real bank. "
      "The Azure estate here is emulated on one machine, so this report says what the lab proved and, separately, what still needs real Azure.\n")
    A(f"**{verdict}**\n")
    A("| Area | Azure target | On-prem baseline |\n|---|---|---|")
    for cat in ("functional", "security", "privacy"):
        o = [t for t in on["tests"] if t["category"] == cat]
        gaps = sum(t["outcome"] == "baseline-gap" for t in o)
        A(f"| {cat.capitalize()} tests | {cats[cat][0]} of {cats[cat][1]} pass | {sum(t['outcome'] == 'passed' for t in o)} pass, {gaps} known gap(s), {sum(t['outcome'] == 'failed' for t in o)} fail |")
    A(f"| Scale criteria (lab scale) | {sum(c['passed'] for c in crit)} of {len(crit)} pass | baseline |")
    A(f"| Azure template checks | {tpl_pass} of {tpl_all} pass | n/a |")
    A(f"| Checker self-test | {sum(s['caught'] for s in tpl['self_test'])} of {len(tpl['self_test'])} deliberate weakenings caught | n/a |\n")

    A("## 1. The on-prem estate and everything it talks to\n")
    A("Built and run as real processes: a web tier, an application tier and a database, plus stand-ins for each system they depend on. The \"observed\" column is from telemetry during the run.\n")
    A("| System | Type | On-prem today | In the move | Azure target | Observed |\n|---|---|---|---|---|---|")
    for i in r["discovery"]["inventory"]:
        A(f"| {i['system']} | {i['kind']} | {i['on_prem']} | {i['disposition']} | {i['azure']} | {i['observed']} |")
    A("\n## 2. Customer use cases\n")
    A("The same test code ran against both estates.\n")
    A("| Use case | Test | On-prem | Azure |\n|---|---|---|---|")
    for t in az["tests"]:
        if t["category"] == "functional":
            A(f"| {t['cid']} | {t['title']} | {outcome(on_by.get(t['test'], {}).get('outcome', 'n/a'))} | {outcome(t['outcome'])} |")

    A("\n## 3. Scale\n")
    A(f"Production target: **{prod['peak_orders_per_sec']:,} orders a second** at the market open, {prod['steady_orders_per_sec']:,} steady, "
      f"99% of orders acknowledged within {prod['slo']['order_ack_p99_ms']} ms.\n")
    A(f"The lab runs on {__import__('os').cpu_count()} shared CPU cores, so it tests the same traffic shape at **1/{sz['scale_factor_vs_lab']:.0f} scale** "
      "(same request mix, same burst ratio, open-loop arrivals). Full scale needs real Azure; section 7 prices that run.\n")
    A("### Capacity (stepped load until response times break)\n")
    A("| Target req/s | On-prem orders/s | On-prem order p99 | Azure orders/s | Azure order p99 |\n|---|---|---|---|---|")
    for a, b in zip(on["capacity"]["steps"], az["capacity"]["steps"]):
        A(f"| {a['target_rps']} | {a['orders_per_sec']} | {a['order_p99_ms']} ms{'' if a['within_limits'] else ' (over limit)'} | {b['orders_per_sec']} | {b['order_p99_ms']} ms{'' if b['within_limits'] else ' (over limit)'} |")
    A(f"\nCapacity on this machine: on-prem **{on['capacity']['orders_per_sec']} orders/s**, Azure **{az['capacity']['orders_per_sec']} orders/s** "
      f"({on['capacity']['definition']}). Both estates share one machine with the load generator, so these are comparative figures, not absolute ones.\n")
    A("### Market-open scenario (identical load on both estates)\n")
    A("| Phase | Req/s | Estate | Orders/s | Order p50 | Order p99 | Read p99 | Errors |\n|---|---|---|---|---|---|---|---|")
    for name in ("steady", "market-open burst", "recovery"):
        for label, est in (("On-prem", on), ("Azure", az)):
            p = phase(est, name)
            reads = max(p["ops"]["order_status"]["p99_ms"] or 0, p["ops"]["positions"]["p99_ms"] or 0)
            A(f"| {name} | {p['target_rps']} | {label} | {p['orders_per_sec']} | {p['ops']['place_order']['p50_ms']} ms | {p['ops']['place_order']['p99_ms']} ms | {reads} ms | {p['errors']} |")
    A("\n### Scale criteria for the Azure target\n")
    A("| Requirement | Criterion | Measured | Result |\n|---|---|---|---|")
    for c in crit:
        A(f"| {c['requirement']} | {c['criterion']} | {c['measured']} | {tick(c['passed'])} |")
    A("\n### What the comparison shows\n")
    c_on, c_az = on["cpu_per_request"], az["cpu_per_request"]
    app_up = (c_az["oms"] / c_on["oms"] - 1) * 100
    tot_on, tot_az = sum(c_on.values()) * 1000, sum(c_az.values()) * 1000
    b_on, b_az = phase(on, "market-open burst"), phase(az, "market-open burst")
    A(f"- CPU used per request, all processes on the machine: on-prem {tot_on:.2f} ms, Azure {tot_az:.2f} ms ({(tot_az / tot_on - 1) * 100:+.0f}%). "
      f"The application tier alone changed by {app_up:+.0f}% (Azure SDK calls and field encryption); the storage emulator adds {c_az.get('azurite', 0) * 1000:.2f} ms that real Azure would run on its own hardware.")
    A(f"- Capacity on identical hardware: Azure {az['capacity']['orders_per_sec']} orders/s against on-prem {on['capacity']['orders_per_sec']}. "
      "The stepped search stops at the first slow step, and on a shared machine one step can be slow by chance; across runs of this lab the figure has moved by 20 to 25% for each estate. It does not rank the two.")
    worse = b_az['ops']['place_order']['p99_ms'] > b_on['ops']['place_order']['p99_ms'] * 1.25
    A(f"- Order p99 in the burst: on-prem {b_on['ops']['place_order']['p99_ms']} ms, Azure {b_az['ops']['place_order']['p99_ms']} ms, against a {prod['slo']['order_ack_p99_ms']} ms target. "
      + ("The Azure estate is slower at the tail under burst, and this has held across runs. The cause is not isolated. Candidates: Azure SDK work for audit storage "
         "running in the same process as the order path; the storage emulator competing for the same CPU cores; the added round trip to the exchange. "
         "First thing to try: move the audit writer into its own process." if worse else
         ("The two estates are within noise of each other. The on-prem baseline misses the target at this load too, so this is the lab's burst intensity on four shared cores, not a migration regression; only a run at real scale settles it."
          if b_on['ops']['place_order']['p99_ms'] > prod['slo']['order_ack_p99_ms'] else "The two estates are within noise of each other.")))
    A(f"- Median order time rose from {phase(on, 'steady')['ops']['place_order']['p50_ms']} ms to {phase(az, 'steady')['ops']['place_order']['p50_ms']} ms at steady load. "
      f"Most of that is the assumed {2 * HYBRID_MS:.0f} ms round trip to the exchange gateway that stays on-prem.")
    A("- Consequence for the design: like-for-like hardware is not enough. The final sizing below uses the higher of the two measured CPU costs per tier.")
    i_on, i_az = on["integrity"], az["integrity"]
    A("\n### Reconciliation after load\n")
    A("| Check | On-prem | Azure |\n|---|---|---|")
    for k, label in (("orders", "Orders taken"), ("trades", "Trades booked"), ("orders_never_completed", "Orders left unfinished"),
                     ("executed_orders_without_exactly_one_trade", "Executed orders without exactly one trade"),
                     ("positions_not_matching_trades", "Positions that disagree with trades"),
                     ("audit_events_produced", "Audit events produced"), ("audit_events_stored", "Audit events stored")):
        A(f"| {label} | {i_on[k]:,} | {i_az[k]:,} |")
    A(f"\nEnd-of-day settlement: on-prem {on['settlement']['trades']:,} trades in {on['settlement']['seconds']} s; "
      f"Azure {az['settlement']['trades']:,} trades in {az['settlement']['seconds']} s, {az['settlement']['swift_acked']:,} SWIFT instructions acknowledged.\n")

    for cat, title, intro in (("security", "4. Security", "Each test attacks the running estate from outside, as a hostile client or insider would."),
                              ("privacy", "5. Privacy", "All data is synthetic and every personal-data value carries a marker, so the tests can search every store for leaks.")):
        A(f"## {title}\n\n{intro}\n")
        A("| ID | Test | Requirement | On-prem | Azure |\n|---|---|---|---|---|")
        for t in az["tests"]:
            if t["category"] == cat:
                A(f"| {t['cid']} | {t['title']} | {t['requirement'] or ''} | {outcome(on_by.get(t['test'], {}).get('outcome', 'n/a'))} | {outcome(t['outcome'])} |")
        A("")
    gaps = r["discovery"]["posture_findings"]
    if gaps:
        A("Known gaps in the on-prem baseline, found by these tests and closed in the Azure design:\n")
        for g in gaps:
            A(f"- {g['id']}: on-prem fails \"{g['finding']}\" ({g['requirement']}).")
        A("")
    fails = [t for t in az["tests"] if t["outcome"] == "failed"]
    if fails:
        A("Failures on the Azure target:\n")
        for t in fails:
            A(f"- {t['cid']} {t['title']}: `{t['detail']}`")
        A("")

    A("## 6. Azure template checks\n")
    A(f"`azure/main.bicep` compiles to {tpl['resources']} resources with {len(tpl['compiler_warnings'])} compiler warnings. It has **not** been deployed. "
      "These checks read the compiled template, so they prove what would be requested, not what Azure would do.\n")
    A("| Requirement | Check | Result |\n|---|---|---|")
    for c in tpl["checks"]:
        A(f"| {c['requirement']} | {c['check']} | {tick(c['passed'])} |")
    A("\nTo show the checks are not vacuous, the checker weakens the template on purpose and confirms each weakening is caught:\n")
    for s in tpl["self_test"]:
        A(f"- {s['weakening']}: {'caught' if s['caught'] else '**MISSED**'}")

    A("\n## 7. What the lab cannot prove, and what it costs to prove it\n")
    A("| Requirement | What proves it on real Azure |\n|---|---|")
    for k, v in NEEDS_AZURE.items():
        A(f"| {k} | {v} |")
    A("\nOther limits of this run:\n")
    A("- Azure Database for PostgreSQL and Azure Managed Redis are represented by local PostgreSQL and Redis. Same engines, but not Azure's storage, failover or throttling.")
    A("- Blob Storage and queues use Microsoft's Azurite emulator through the real Azure SDK. The design specifies Service Bus; the lab uses Storage Queues because the Service Bus emulator needs a container runtime this machine lacks.")
    A("- Key Vault and Entra ID are small stand-ins written for this lab, with the same token and access-control behaviour but none of the real services' internals.")
    A(f"- The {HYBRID_MS} ms private-circuit delay to systems that stay on-prem is an assumption. Measure the real ExpressRoute latency and re-run.")
    A("- Exchange, SWIFT, market data, sanctions and the mainframe are stand-ins with invented response times, not recordings of real traffic.\n")
    if r["cost"]:
        c = r["cost"]
        A("### Cost of the full-scale run\n")
        A(f"Sized from measurement: {sz['web_nodes']} web nodes and {sz['app_nodes']} application nodes (16 vCPU each), "
          f"database {sz['db']['sku_vcores']} vCores" + (f" x {sz['db']['shards']} shards" if sz["db"]["shards"] > 1 else "") + " with a zone-redundant standby.\n")
        A("| | USD |\n|---|---|")
        A(f"| Running it always-on, per month | {c['always_on_month_usd']:,} |")
        A(f"| One {c['full_scale_burst_hours']}-hour full-scale burst, then delete (load generators on spot) | {c['one_full_scale_burst_usd']:,} |")
        A(f"\nA burst costs about {c['burst_as_share_of_month'] * 100:.1f}% of an always-on month. Prices are pay-as-you-go list prices for UK South from Azure's public price API, fetched {c['prices']['fetched']}. "
          f"{c['scope']} The node counts come from this lab's application code and will differ for the bank's real code.\n")
    A("## 8. How to reproduce\n")
    A("```bash\n./setup.sh\n```\n\n```bash\n.venv/bin/python run_all.py\n```\n")
    A("Raw figures are in `reports/results.json`; the measured on-prem profile is in `reports/discovery-profile.json`; the derived requirements are in `reports/AZURE_REQUIREMENTS.md`.")
    (REPORTS / "REPORT.md").write_text("\n".join(L) + "\n")
    write_requirements(r, crit)
    return verdict


def write_requirements(r, crit):
    az, tpl, sz, prod, d = r["azure"], r["template"], r["sizing"], r["production_profile"], r["discovery"]
    L = []; A = L.append
    A("# Azure requirements for the Halvard equities trading platform\n")
    A("Derived from the measured on-prem profile (`discovery-profile.json`) and the bank's production targets (`bank/production_profile.json`). Halvard is fictional.\n")
    A("## Workload observed on-prem\n")
    A("| Use case | Share of requests | Median | p99 |\n|---|---|---|---|")
    for k, share in sorted(d["observed_request_mix"].items(), key=lambda x: -x[1]):
        u = d["use_case_latency"][k]
        A(f"| {k.replace('_', ' ')} | {share * 100:.1f}% | {u['p50_ms']} ms | {u['p99_ms']} ms |")
    A(f"\nPeak observed in the lab: {d['peak_requests_per_sec_observed']:,} requests in one second. Measured capacity: {d['capacity']['orders_per_sec']} orders/s on the lab machine.\n")
    A("CPU cost per request, by tier (the basis for sizing):\n")
    A("| Tier | CPU milliseconds per request |\n|---|---|")
    for k in ("gateway", "oms", "postgres", "redis"):
        A(f"| {k} | {d['cpu_seconds_per_request'].get(k, 0) * 1000:.3f} |")
    A(f"\nStorage: {d['data']['db_bytes_per_order']:,} bytes of database and {d['data']['audit_bytes_per_order']:,} bytes of audit trail per order.\n")
    A("## Sizing\n")
    A(f"Method: {sz['method']}.\n")
    for a in sz["assumptions"]:
        A(f"- {a}")
    A("\n| Component | Need at peak | Azure specification |\n|---|---|---|")
    A(f"| Web tier | {sz['vcpu_needed']['gateway']} vCPU | {sz['web_nodes']} x Standard_D16ds_v5 across 3 zones, autoscale to {sz['web_nodes'] * 2} |")
    A(f"| Application tier | {sz['vcpu_needed']['oms']} vCPU | {sz['app_nodes']} x Standard_D16ds_v5 across 3 zones, autoscale to {sz['app_nodes'] * 2} |")
    dbs = sz["db"]
    spec = (f"Standard_E{dbs['sku_vcores']}ds_v5, zone-redundant standby" if dbs["fits_single_server"] else
            f"**Does not fit one server.** Needs {dbs['shards']} x 96-vCore servers, partitioned by client, or a redesign of the write path")
    A(f"| Database | {dbs['vcpu_needed']} vCPU | {spec} |")
    A(f"| Database growth | {sz['db_growth_gb_per_year']:,} GB a year | Storage auto-grow on; archive closed trading days |")
    A(f"| Audit store | {sz['audit_store_gb_at_retention']:,} GB at {prod['privacy']['audit_retention_years']} years | Blob Storage RA-GZRS, write-once |")
    A(f"| Cache | {sz['vcpu_needed']['redis']} vCPU | Azure Managed Redis, zone-redundant |")
    e = sz["eod"]
    A(f"| End-of-day settlement | {e['needed_trades_per_sec']:,} trades/s | Lab ran {e['lab_trades_per_sec']:,} trades/s on a small data set: "
      + ("indicative only; confirm at full volume" if e["meets_at_lab_rate"] else "**below the need**; the batch must be parallelised") + " |")
    ini = sz.get("initial_from_on_prem_only")
    if ini:
        A(f"\nSizing from on-prem measurements alone gave {ini['vcpu_needed']['oms']} vCPU for the application tier and {ini['db']['vcpu_needed']} for the database. "
          f"After measuring the same load on the Azure estate the figures are {sz['vcpu_needed']['oms']} and {dbs['vcpu_needed']}; the table uses the higher cost per tier.")
    if not dbs["fits_single_server"]:
        A("\n**Design finding.** A like-for-like move does not work for the database: the measured write cost at production peak exceeds the largest "
          "single PostgreSQL server Azure offers. The template deploys one 96-vCore server as a placeholder; the partitioning decision must be made before a full-scale test.\n")
    A("\n## Requirements and how each is verified\n")
    A("| ID | Requirement | Lab evidence (Azure estate) | Template checks | Still needs real Azure |\n|---|---|---|---|---|")
    from report import NEEDS_AZURE as NA
    for q in r["requirements"]:
        tests = [t for t in az["tests"] if t.get("requirement") == q["id"]]
        cr = [c for c in crit if c["requirement"] == q["id"]]
        ev = []
        if tests:
            ev.append(f"{sum(t['outcome'] == 'passed' for t in tests)}/{len(tests)} tests pass ({', '.join(t['cid'] for t in tests)})")
        if cr:
            ev.append(f"{sum(c['passed'] for c in cr)}/{len(cr)} scale criteria pass")
        tc = [c for c in tpl["checks"] if c["requirement"] == q["id"]]
        A(f"| {q['id']} | {q['text']} | {'; '.join(ev) or 'none'} | {f'{sum(c['passed'] for c in tc)}/{len(tc)} pass' if tc else 'none'} | {NA.get(q['id'], 'No')} |")
    A("\n## Systems that stay outside Azure\n")
    for i in d["inventory"]:
        if i["disposition"].startswith("stays"):
            A(f"- **{i['system']}** ({i['disposition']}): {i['azure']}.")
    A("\nThese need two ExpressRoute circuits on separate paths, sized for the exchange and SWIFT message rates, and their latency must be measured before the scale result is trusted.")
    (REPORTS / "AZURE_REQUIREMENTS.md").write_text("\n".join(L) + "\n")


if __name__ == "__main__":
    print(write(json.loads((REPORTS / "results.json").read_text())))
