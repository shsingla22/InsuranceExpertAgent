#!/usr/bin/env python3
"""Checks that the agent folder is consistent. Runs locally and in CI.

This is a structural check, not a live LLM conversation: it verifies that
journeys only use tools that exist, and that every simulation expects
behaviour the journey and the claims policy actually allow.
"""
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent / "agent"
errors = []

tools = {json.loads(p.read_text())["name"] for p in (ROOT / "tools").glob("*.json")}

journeys = {}
for path in (ROOT / "journeys").glob("*.md"):
    front = path.read_text().split("---")[1]
    meta = dict(line.split(":", 1) for line in front.strip().splitlines())
    used = {t.strip() for t in meta["tools"].split(",")}
    journeys[meta["name"].strip()] = used
    for missing in sorted(used - tools):
        errors.append(f"{path.name}: uses tool '{missing}' which is not in tools/")

limit = int(re.search(r"auto_approve_limit:\s*(\d+)", (ROOT / "knowledge/claims-policy.md").read_text()).group(1))

sims = sorted((ROOT / "simulations").glob("*.json"))
for path in sims:
    sim = json.loads(path.read_text())
    allowed = journeys.get(sim["journey"])
    if allowed is None:
        errors.append(f"{path.name}: unknown journey '{sim['journey']}'")
        continue
    for t in sim["expect_tools"]:
        if t not in allowed:
            errors.append(f"{path.name}: expects '{t}' but journey '{sim['journey']}' may not use it")
    if "claim_amount" in sim:
        want = "create_claim" if sim["claim_amount"] <= limit else "escalate_to_human"
        if want not in sim["expect_tools"]:
            errors.append(f"{path.name}: ${sim['claim_amount']} claim with limit ${limit} should end in '{want}'")

if errors:
    print("FAIL")
    for e in errors:
        print("  -", e)
    sys.exit(1)
print(f"OK: {len(journeys)} journeys, {len(tools)} tools, {len(sims)} simulations, auto-approve limit ${limit}")
