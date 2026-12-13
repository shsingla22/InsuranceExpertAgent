---
name: roadside-assistance
title: Roadside assistance
tools: [lookup_policy, dispatch_tow, escalate_to_human]
steps:
  - call: lookup_policy
    save_as: policy
  - if: "policy is None or policy['status'] != 'active'"
    call: escalate_to_human
    args: {reason: "policy not active"}
    say: "I can't arrange help on this policy myself, so I'm passing you to a colleague."
    stop: true
  - if: "policy['roadside_cover']"
    call: dispatch_tow
    say: "A tow truck is on its way to {location}. Your job number is {result[job_id]}."
    stop: true
  - say: "Your policy doesn't include roadside cover, so I can't send a truck. I can add cover for next time."
---
# Roadside assistance

The customer has broken down. Look the policy up. If it includes roadside
cover, send a tow truck to where they are and give them the job number.
If it does not, say so plainly and offer to add cover.
