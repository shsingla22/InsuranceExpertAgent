---
name: add-journey
description: Add a new customer journey to the insurance agent.
---
1. Create `agent/journeys/<name>.md`. Copy the frontmatter shape from
   `file-claim.md`: `name`, `title`, `tools`, `steps`.
2. If it needs a new action, add `agent/tools/<tool>.json` and a function
   with the same name in `backend/tools.py`.
3. Add at least one file in `agent/simulations/` for the happy path and
   one for the main refusal path.
4. Run `python3 scripts/check_agent.py` and fix anything it reports.
