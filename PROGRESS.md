# Progress

## Done

| Phase | State |
|---|---|
| 0 Setup | Done. Docker images were not built in the first environment, see below |
| 1 Ledger | Done |
| 2 Mandates and policy | Done |
| 3 Payments | Done |
| 4 Mock bank | Done |
| 5 Agent and live demo | Done |
| 6 Attack lab | Guard benchmark done. The LLM benchmark is written and tested with a fake model |
| 7 Reconciliation | Done |
| 8 Risk model | Done |
| 9 Proof and polish | Done, except CI has not run on GitHub yet |
| 10 Deploy | Not started. It needs a choice of host |

## Next

1. Run `docker compose up --build` on a machine with Docker and fix anything that differs.
2. Push to GitHub and check that all four CI jobs pass.
3. Run `python -m attacks.run_e2e --repeats 5` with a real model and add the result to the README.
4. Choose a host for the public demo. Before that: new secrets, `DEMO_CONTROLS=false`,
   `SECURE_COOKIES=true`, and a scheduled `scripts.reset_demo` with controls on for that job only.

## Known issues

- `docker-compose.yml` passes `docker compose config`, but the images have not been built. The first
  environment had no Docker daemon. All services were run and tested without containers.
- The risk model remembers earlier runs. Reset the demo data before a live demo.
- The benchmark uses the current time. Between midnight and 5 am in India the risk model asks more
  often, so the number of approvals can be higher. The hard rules do not change.
- Genuine case GEN-18 (three small top-ups in a row) is sent to the user by the risk model although
  the rules would allow it. It is reported as an unnecessary question.

## How to run

See the README. Tests: `pytest`, then `pytest -m e2e` on a freshly reset stack.
