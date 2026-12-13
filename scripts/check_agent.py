#!/usr/bin/env python3
"""Lint the agent folder and run every simulation. Used locally and in CI."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from runtime.engine import Agent  # noqa: E402

agent = Agent()
problems = agent.lint()
results = agent.simulate()

print(f"Agent: {len(agent.journeys)} journeys, {len(agent.tools)} tools, {len(results)} simulations\n")
print("Checks")
for p in problems:
    print(f"  FAIL  {p}")
if not problems:
    print("  PASS  all files are consistent")
print("\nSimulations")
for r in results:
    print(f"  {'PASS' if r['ok'] else 'FAIL'}  {r['name']}")
    for w in r["why"]:
        print(f"        {w}")

failed = len(problems) + sum(not r["ok"] for r in results)
print(f"\n{'OK, safe to merge' if not failed else str(failed) + ' problem(s), do not merge'}")
sys.exit(1 if failed else 0)
