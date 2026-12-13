---
name: get-quote
title: Get a quote
tools: [calculate_quote]
steps:
  - call: calculate_quote
    say: "Your estimate is ${result[yearly_premium]} a year. This is an estimate, not a final price."
---
# Get a quote

Ask for car model, year and driver age, then calculate a quote.
Never promise a final price; quotes are estimates.
