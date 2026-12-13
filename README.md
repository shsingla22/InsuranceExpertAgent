# InsuranceExpertAgent

A small working example of a "harness first" application: the whole agent
is a folder of plain files in `agent/`. A coding tool edits the files
directly, a web Studio edits the same files for people who do not use Git,
and every change from either side is a commit that CI tests.

| Path | What it is |
|---|---|
| `agent/` | The agent: journeys, tools, knowledge, simulations, skills. Start with `agent/AGENTS.md`. |
| `backend/` | Mock company systems the tools call. |
| `runtime/engine.py` | Loads the folder, lints it, runs simulations. No LLM: it follows each journey's `steps` literally. |
| `scripts/check_agent.py` | Lint + simulations. Runs in CI on every push. |
| `studio/` | Web page that edits the folder and commits each save. |
| `video/` | A narrated walkthrough of the idea using this repo. |

```bash
pip install pyyaml
python3 scripts/check_agent.py
python3 studio/server.py
```

This is an illustration of the idea behind Sierra's Unity, built from
their public descriptions. It is not Sierra's file format or SDK, which
are not public.
