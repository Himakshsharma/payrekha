# 0003: Row locks in one fixed order

**Decision.** Lock the mandate, then the payment, then ledger accounts by ascending id. Read history
only after locking. Compute the risk score before.

**Why.** All payments of a mandate compete for one budget, so they must run one after another. One
order everywhere avoids deadlocks. The rare remaining ones are retried.

**Also.** The wallet is locked before the rules run, because two mandates can share it.

**Cost.** One mandate handles one decision at a time.
