---
name: add-journey
description: Add a new customer journey to the insurance agent.
---
1. Create `agent/journeys/<name>.md` with `name` and `tools` frontmatter.
2. If it needs a new action, add `agent/tools/<tool>.json`.
3. Add at least one file in `agent/simulations/` that exercises it.
4. Run `python3 scripts/check_agent.py`.
