"""Loads the agent folder, lints it, and runs its simulations.

There is no LLM here. Each journey file carries a small list of `steps`
that this engine follows literally, so the demo is repeatable and free to
run. In a real product an LLM would follow the journey's prose instead;
the folder-of-files idea is the same either way.
"""
import copy
import importlib.util
import json
import pathlib
import re

import yaml

REPO = pathlib.Path(__file__).resolve().parent.parent


class Agent:
    def __init__(self, repo=REPO):
        self.repo = pathlib.Path(repo)
        root = self.repo / "agent"
        self.tools = {}
        for p in sorted((root / "tools").glob("*.json")):
            spec = json.loads(p.read_text())
            self.tools[spec["name"]] = spec
        self.journeys = {}
        for p in sorted((root / "journeys").glob("*.md")):
            meta = yaml.safe_load(p.read_text().split("---")[1])
            meta["file"] = p.name
            self.journeys[meta["name"]] = meta
        self.kb = {}
        for p in sorted((root / "knowledge").glob("*.md")):
            for key, value in re.findall(r"^(\w+):\s*(.+)$", p.read_text(), re.M):
                self.kb[key] = int(value) if value.strip().isdigit() else value.strip()
        self.simulations = []
        for p in sorted((root / "simulations").glob("*.json")):
            sim = json.loads(p.read_text())
            sim["file"] = p.name
            self.simulations.append(sim)
        spec = importlib.util.spec_from_file_location("backend_tools", self.repo / "backend" / "tools.py")
        self.impl = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.impl)
        self.db = json.loads((self.repo / "backend" / "db.json").read_text())

    # --- "Agent Checks": catch mistakes without running anything -----------
    def lint(self):
        problems = []
        for name, j in self.journeys.items():
            for t in j.get("tools", []):
                if t not in self.tools:
                    problems.append(f"{j['file']}: lists tool '{t}' but agent/tools/{t}.json does not exist")
            for step in j.get("steps", []):
                if step.get("call") and step["call"] not in j.get("tools", []):
                    problems.append(f"{j['file']}: a step calls '{step['call']}' which the journey does not list")
            if not any(s["journey"] == name for s in self.simulations):
                problems.append(f"{j['file']}: no simulation covers this journey")
        for t in self.tools:
            if not hasattr(self.impl, t):
                problems.append(f"tools/{t}.json: no code for it in backend/tools.py")
        return problems

    # --- Run one conversation ---------------------------------------------
    def run(self, journey_name, facts, db):
        journey = self.journeys[journey_name]
        scope = dict(facts, kb=self.kb)
        calls, reply = [], ""
        for step in journey["steps"]:
            if "if" in step and not eval(step["if"], {"__builtins__": {}}, scope):
                continue
            if step.get("call"):
                spec = self.tools[step["call"]]
                args = {p: facts.get(p) for p in spec["parameters"]}
                args.update(step.get("args", {}))
                result = getattr(self.impl, step["call"])(db, **args)
                calls.append(step["call"])
                scope["result"] = result
                if step.get("save_as"):
                    scope[step["save_as"]] = result
            if step.get("say"):
                reply = step["say"].format(**scope)
            if step.get("stop"):
                break
        return calls, reply

    # --- Simulations: a customer, and what must be true afterwards ---------
    def simulate(self):
        results = []
        for sim in self.simulations:
            db = copy.deepcopy(self.db)
            why = []
            try:
                calls, reply = self.run(sim["journey"], sim["customer"]["facts"], db)
                exp = sim["expect"]
                if calls != exp["tools"]:
                    why.append(f"expected the agent to call {' -> '.join(exp['tools'])}, but it called {' -> '.join(calls)}")
                for table, count in exp.get("records", {}).items():
                    if len(db[table]) != count:
                        why.append(f"expected {count} new record(s) in '{table}', found {len(db[table])}")
                for text in exp.get("reply_contains", []):
                    if text.lower() not in reply.lower():
                        why.append(f"reply should mention '{text}'")
            except Exception as e:  # a broken file should fail the test, not crash the run
                calls, reply = [], ""
                why.append(f"error: {e}")
            results.append({"file": sim["file"], "name": sim["name"], "says": sim["customer"]["says"],
                            "ok": not why, "why": why, "calls": calls, "reply": reply})
        return results
