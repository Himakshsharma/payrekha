# Security review

Reviewed by reading the code, by automated tests, and with the tools below. No outside party has
reviewed this project.

| Area | State | Evidence |
|---|---|---|
| Agent key opens only three routes | Holds | `test_agent_key_opens_only_three_routes` walks every route |
| One user cannot reach another's data | Holds | `test_users_cannot_reach_each_others_data` |
| CSRF token needed for every change | Holds | `test_changes_need_the_csrf_token` |
| Wrong email and wrong password look the same | Holds | Same message, and a dummy hash keeps the time similar |
| Application database role | Least privilege | `test_app_role_has_only_the_rights_it_needs` |
| Agent text cannot run as HTML | Holds | React escapes it, no raw HTML is used, and nginx sends a content security policy |
| Python dependencies | No known issue | `pip-audit`, 26 December 2026 |
| npm dependencies | No known issue | `npm audit`, 26 December 2026 |
| Static checks | Clean | Ruff with the `S` (security) rules, mypy, ESLint strict |

## Found and fixed while building

1. **Two agents, one wallet.** Two mandates of one user did not share a lock. The database constraint
   kept the money safe, but the API answered with an error. The wallet is now locked before the rules
   run.
2. **Login with an unusable password hash** caused an error instead of "wrong password".
3. **Flawed training data.** The first synthetic attacks always came shortly after a purchase, so the
   model learned that timing. The generator was corrected and the scores were measured again.

## Accepted for a local demo

- The passwords in `docker-compose.yml` and `scripts/init_db.sql` are for local use. Change them
  before any deployment.
- `/metrics` has no login. nginx does not forward it, so it is reachable only inside the network.
- If Redis is down, rate limits stop working. Budget and hourly limits do not depend on Redis.
