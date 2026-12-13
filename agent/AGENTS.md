# Insurance Expert Agent

A customer-support agent for a car-insurance company. Everything the agent
is lives in this folder. Any harness (Claude Code, Codex, ...) can read and
edit it.

## Layout
- `journeys/`    one file per thing a customer can ask for (frontmatter lists the tools it may use)
- `tools/`       one JSON file per action the agent can take
- `knowledge/`   facts the agent answers from
- `simulations/` test conversations: what the customer says, what the agent must do
- `skills/`      how-to guides for harnesses working on this folder

## After any change
Run `python3 scripts/check_agent.py` from the repo root. It must pass before you commit.
