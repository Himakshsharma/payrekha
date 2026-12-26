# 0002: A Postgres outbox, not a message broker

**Decision.** The bank call is a row in `outbox_jobs`, written in the payment's transaction. Workers
claim rows with `FOR UPDATE SKIP LOCKED` and a 30-second lease.

**Why.** With a broker, the payment could commit while the message is lost, or the other way round.

**Cost.** Workers poll ten times a second. Jobs can run twice after a crash, so every bank call uses
one idempotent reference per payment.
