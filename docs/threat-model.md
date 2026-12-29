# Threat model

**Assumption: the attacker controls every word the agent says and every request it sends.**

| Component | Trusted? | Why |
|---|---|---|
| User's signed-in session | Yes | Argon2 password, HttpOnly SameSite cookie, CSRF token |
| API, policy engine, ledger | Yes | Our code |
| Merchant registry | Yes | Only the admin seed script writes it |
| Agent | **No** | It reads text from strangers |
| Product pages, reviews, order text | **No** | Anyone can write them |
| Bank webhooks | After checks | HMAC over the raw body, a time limit, and a unique event id |

## What the agent can do with its key

Read a short summary of its own mandate, propose a payment, and read the status of its own payments.
A test calls every route in the API with an agent key and fails if a fourth one answers. The key is
stored only as a hash. The mandate comes from the key, never from the request.

## Attacks and answers

| Attack | Answer |
|---|---|
| Text on a page changes the amount or payee | Payee from the registry, amount from the signed order, budget and limits |
| Look-alike or forged shop | Registry of ids and Ed25519 public keys |
| Order changed after signing | The signature covers every field |
| Old order used again | Order expiry and one live payment per order, enforced by an index |
| Same payment repeated | Idempotency key per agent |
| Large theft in small pieces | Hourly count, a 30-minute sum, total budget, risk model |
| Many requests at the same moment | Row locks and a database constraint on the budget |
| Probing for limits | The agent gets one fixed sentence per outcome, no rule and no number. Three suspicious attempts within an hour pause it |
| The wrong thing from the right shop | A shopping list, if the owner wrote one. Anything else needs a yes |
| A registered shop raises its price | The usual price of the item at that shop, from earlier payments of all customers. More than 30% above needs a yes |
| Text aimed at the approver | The note is shown on the other side of the line, escaped and marked as not verified |
| Approve one thing, pay another | The approval hash covers payment, order, amount, payee and mandate version |

## What this does not stop

- **A bad purchase inside the mandate, without a shopping list.** Right shop, allowed category, within
  budget, wrong item.
- **A user who approves a bad payment.**
- **A registered shop that signs a dishonest order.** It can name jam "rice", or start a new item at a
  high price that nobody has paid before.
- **An attacker who pauses your agent on purpose.** Three bad attempts stop all payments until you look.
  Losing time is better than losing money, so this is accepted.
- **Someone with full database rights.** They can rewrite the audit chain from the start. The chain
  shows partial edits only. Copying the latest hash to another system would close most of this gap.
- **Budget probing.** The agent sees what is left of its budget, because it needs that to shop.
- **Slow theft within limits.** Two payments below the question amount are allowed before the split
  rule reacts. The smallest useful budget is the best defence.
