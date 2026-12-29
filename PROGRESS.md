# Progress

## Done

| Phase | State |
|---|---|
| 0 Setup | Done |
| 1 Ledger | Done |
| 2 Mandates and policy | Done |
| 3 Payments | Done |
| 4 Mock bank | Done |
| 5 Agent and live demo | Done |
| 6 Attack lab | Guard benchmark done. The LLM benchmark is written and tested with a fake model |
| 7 Reconciliation | Done |
| 8 Risk model | Done |
| 9 Proof and polish | Done. CI also builds the Docker stack and runs the browser tests |
| 10 Deploy | Done: <https://payrekha.streamlit.app>, a smaller interface on the same engine. See decision 0009 |

Version 2 added a shopping list, a price check, an automatic pause, a Python client and an MCP server. See
decision 0016 and [CHANGELOG.md](CHANGELOG.md).

The interface follows a net banking site. See decision 0014.

In the hosted version, a visitor can write any payment under "Try it". See decisions 0011 and 0015.

## Next

1. Run `python -m attacks.run_e2e --repeats 5` with a real model and add the result to the README.
2. Host the full React version, if a paid host is worth it.

## Known issues

- The risk model remembers earlier runs. Reset the demo data before a live demo.
- The benchmark uses the current time. Between midnight and 5 am in India the risk model asks more
  often, so the number of approvals can be higher. The hard rules do not change.
- Genuine case GEN-18 (three small top-ups in a row) is sent to the user by the risk model although
  the rules would allow it. It is reported as an unnecessary question.

## How to run

See the README. Tests: `pytest`, then `pytest -m e2e` on a freshly reset stack.
