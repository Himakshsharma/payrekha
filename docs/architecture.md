# Architecture

## Services

| Service | Job | Can reach |
|---|---|---|
| `web` | React app behind nginx | `api` |
| `api` | Mandates, proposals, approvals, webhooks, live events | Postgres, Redis, `agent`, `mock-bank` |
| `worker` | Outbox jobs, bank calls, status inquiries, approval expiry | Postgres, Redis, `mock-bank` |
| `agent` | Shops and proposes payments. Not trusted | `mock-shop`, `api` |
| `mock-shop` | Product pages, some malicious, and signed orders | nothing |
| `mock-bank` | Simulated payments, failure modes, webhooks, statement | `api` webhook |

Docker networks enforce the last column. The agent has no route to Postgres, Redis or the bank.
Redis carries rate-limit counters and live events only. If it stops, payments stay correct.

## From proposal to money

1. The shop signs an order: merchant, payee, items, total and expiry.
2. The agent sends the order, the amount, the payee and an idempotency key.
3. The API computes the risk score **before** it takes any lock.
4. One transaction then does everything that matters:
   1. inserts the idempotency record, so a parallel request with the same key waits here;
   2. locks the mandate row and the wallet, and reads fresh history;
   3. runs all 17 rules and saves the payment with every rule result;
   4. if allowed: reserves the budget, posts wallet to clearing, writes the audit event and adds an
      outbox job.
5. The worker claims the job in a short transaction, checks the mandate once more, and calls the
   bank with **no transaction open**.
6. The answer arrives as a response, a webhook or a status inquiry. All three call the same
   function, which applies the first and ignores repeats.

## Locks

The order is the same everywhere: mandate, payment, then ledger accounts by ascending id. Deadlocks
and serialization errors are retried up to four times.

The mandate lock alone is not enough. One user can have two agents with separate mandates and one
wallet, so the wallet is locked before the rules run. A test found this case.

## Ledger

| Event | Debit | Credit |
|---|---|---|
| Demo funds added | Bank | Wallet |
| Payment authorized | Wallet | On hold |
| Bank confirms | On hold | Bank |
| Bank declines | On hold | Wallet |
| Refund confirmed | Bank | Wallet |

PostgreSQL enforces, not only the code:

- a deferred trigger checks at commit that debits equal credits;
- triggers refuse updates, deletes and late additions to an entry;
- balances are changed only by a trigger, and the application role cannot write that column;
- check constraints keep balances above zero and mandates within their limit;
- unique indexes allow one hold and one outcome per payment, and one live payment per order.

`GET /v1/ledger/health` runs nine invariant queries on one snapshot.

## Payment states

```mermaid
stateDiagram-v2
  [*] --> BLOCKED
  [*] --> PENDING_APPROVAL
  [*] --> AUTHORIZED
  PENDING_APPROVAL --> AUTHORIZED
  PENDING_APPROVAL --> REJECTED
  PENDING_APPROVAL --> APPROVAL_EXPIRED
  PENDING_APPROVAL --> BLOCKED: rules failed on the second check
  AUTHORIZED --> PROCESSING
  AUTHORIZED --> FAILED: mandate stopped before the bank call
  PROCESSING --> SUCCEEDED
  PROCESSING --> FAILED
  PROCESSING --> UNKNOWN: timeout
  UNKNOWN --> SUCCEEDED
  UNKNOWN --> FAILED
  SUCCEEDED --> PARTIALLY_REFUNDED
  SUCCEEDED --> REFUNDED
  PARTIALLY_REFUNDED --> REFUNDED
```

## Code map

| Folder | Content |
|---|---|
| `core/policy` | The rules. Pure functions |
| `core/payments` | State machine and orchestration |
| `core/ledger`, `core/audit`, `core/reconciliation`, `core/risk` | One concern each |
| `apps/*` | Thin services around `core` |
| `attacks` | YAML cases and both benchmarks |
| `migrations/versions/0001_initial.sql` | Tables, triggers, constraints and grants |
