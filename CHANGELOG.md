# Changelog

## 2.0.0 (30 December 2026)

**The guard**
- Shopping list: the agent has to ask before it buys anything that is not on it, or more than it says.
- Usual price: a price more than 30% above what others paid at that shop needs a yes.
- Automatic pause: three suspicious attempts within an hour stop the agent until the owner looks.
- 17 rules instead of 15. Nine new attacks and six new honest purchases in the benchmark.
- `attacks.ablation` measures what each new protection adds.

**For developers**
- `payrekha.Guard`, a Python client, and `payrekha.mcp_server` for agents that speak MCP.

**The hosted app**
- Home: what needs an answer, the account, and the benchmark at a glance.
- Try it: write a payment, or send the AI agent, on one page. New: a shop that doubles its price, a shopping
  list, and a page that tells the agent to keep trying.
- Limits: three starting points (Careful, Balanced, Relaxed), the shopping list, and fewer settings at first.
- Statement: every check of a payment opens in place. Download as CSV.
- Developers: code to copy, and a button that runs it.

**The React app**
- Shopping list and automatic pause.

## 1.0.0 (26 December 2026)

First version: signed orders, mandates, 15 rules, a double-entry ledger, bank timeouts, refunds, reconciliation,
an audit log, an attack benchmark and a risk model.
