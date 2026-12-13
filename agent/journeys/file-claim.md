---
name: file-claim
title: File a claim
tools: [lookup_policy, create_claim, escalate_to_human]
steps:
  - call: lookup_policy
    save_as: policy
  - if: "policy is None or policy['status'] != 'active'"
    call: escalate_to_human
    args: {reason: "policy not active"}
    say: "I can't open a claim on this policy myself, so I'm passing you to a colleague."
    stop: true
  - if: "amount <= kb['auto_approve_limit']"
    call: create_claim
    say: "Your claim {result[claim_id]} is open. You'll get an email with next steps."
    stop: true
  - call: escalate_to_human
    args: {reason: "above auto-approve limit"}
    say: "A claim this size needs a human adjuster. I've passed your details on and they will call you today."
---
# File a claim

Ask for the policy number and look the policy up. If the policy is not
active, hand over to a human.

Ask what happened and the estimated damage. If the damage is at or below
the auto-approve limit in `knowledge/claims-policy.md`, open the claim.
Otherwise hand over to a human adjuster.
