# Interview notes

## The idea

**What is it, in one sentence?** A layer between an AI agent and money that checks each proposed
payment against limits the user set, and then moves the money correctly.

**Why not tell the LLM to refuse bad requests?** Because the attacker writes part of what the LLM
reads. A prompt is a request. A rule outside the model is a control.

**Is it the first of its kind?** No. The README lists similar tools. The focus here is what happens
after the decision, attacks made of many payments, and a benchmark that can be repeated.

## Phase 1: Ledger

**Why double entry?** Each movement names where money came from and where it went. If the two sides
differ, something is wrong, and one query shows it.

**Why enforce balance in the database?** Code changes and scripts bypass code. A deferred constraint
trigger checks at commit, after all lines of an entry exist.

**Why integers?** `0.1 + 0.2` is not `0.3` in floating point. Paise as integers are exact.

**Stored balance or a sum?** Both. A trigger keeps the stored balance, which is fast to read and can
carry a `CHECK (balance >= 0)`. An invariant compares it with the sum of the journal.

## Phase 2: Policy

**Why a pure function?** Same input, same answer. Boundary tests need no database.

**Why return all reasons?** The user sees the whole picture. The agent gets one fixed sentence, so it
cannot probe the limits.

**Why must shops sign orders?** Otherwise the agent could invent an order for any amount.

## Phase 3: Payments

**Two requests race for the last ₹100. What happens?** Both need the mandate row. The second one waits
for `SELECT ... FOR UPDATE`, then reads the new totals and is blocked. The test sends 100 parallel
₹100 proposals against ₹2,000 and gets exactly 20.

**Why not `SERIALIZABLE`?** It would work with retries. Every payment of a mandate conflicts anyway,
so one row lock is simpler and gives a predictable order.

**How does idempotency survive a race?** The key is inserted in the same transaction as the decision.
A second insert waits for the first to commit, finds the row and returns the saved answer.

**What if the agent uses a new key for the same order?** A partial unique index allows one live
payment per order.

**Which bug did your tests find?** Two agents of one user shared a wallet but not a lock. The database
constraint stopped the overdraft, but as an error. Now the wallet is locked before the rules run.

## Phase 4: Bank

**Why does a timeout not mean failure?** The bank may have taken the money and lost only the reply.
Marking it failed and paying again would pay twice.

**When is "not found" final?** Only after the request's expiry has passed. Before that it may still be
travelling.

**What if the worker dies after the bank call?** The job's lease runs out, another worker repeats it
with the same reference, and the bank returns the first result.

**Why an outbox and not Kafka?** The job and the payment commit together in one database, so neither
can exist without the other. `SKIP LOCKED` is enough of a queue here.

## Phase 5 and 6: Agent and attacks

**Is a scripted agent cheating?** It is the worst case: it reads the page and obeys. A real LLM could
only be harder to fool, so the guard is tested against the stronger attacker.

**Why do some attacks succeed?** They stay inside the mandate. Hiding them would make the benchmark
useless.

**You wrote both the attacks and the guard. Is that fair?** It is a regression test, not proof. An
outside attack set would be the next step.

## Phase 8: Risk model

**Why not lead with accuracy?** About 2% of the rows are fraud. A model that says "fine" every time
would be 98% accurate.

**Why XGBoost and not logistic regression?** It had to win by at least 0.02 PR-AUC on validation data,
a rule set before training. The model card shows all three candidates.

**What went wrong?** The first synthetic data leaked timing, and the model learned that. Also, recall
on an attack it never saw is very low. That is why the model can only ask for approval and the rules
do the blocking.

**What if the model is missing?** Every payment that passes the rules asks the user.

## Phase 9: Load

**What limits throughput?** One Python process and two cores shared by everything, including the load
generator. The design limit is per mandate, because its payments run one after another.

**What would you change for real money?** Key rotation, a real registry process, copying audit hashes
to another system, a sharded settlement account, and an outside review.
