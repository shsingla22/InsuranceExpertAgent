# Insurance Expert Agent

A customer-support agent for a car-insurance company. Everything the agent
is lives in this folder as plain files. Any coding tool (Claude Code,
Codex, ...) can read and change it, and so can the Studio web page.

## Layout
- `journeys/`    one file per thing a customer can ask for. The frontmatter
                 lists the tools it may use and the steps it follows.
- `tools/`       one JSON file per action the agent can take. The code
                 behind each one is a function of the same name in
                 `backend/tools.py`.
- `knowledge/`   facts and business rules, as `key: value` lines plus prose.
- `simulations/` test conversations: what the customer says, and what must
                 be true afterwards.
- `skills/`      how-to guides for coding tools working on this folder.

## After any change
Run `python3 scripts/check_agent.py` from the repo root. It lints the
folder and runs every simulation. It must pass before you commit.

## Rules
- Every journey needs at least one simulation.
- Do not change `knowledge/claims-policy.md` limits without a simulation
  that shows the new behaviour is intended.
