# 0004: A timeout means unknown

**Decision.** Without a clear answer a payment becomes `UNKNOWN` and its money stays on hold. A status
inquiry or webhook decides. "Not found" counts as failure only after the request has expired, plus two
seconds for clock differences.

**Why.** The bank may have taken the money. Calling that a failure can pay twice.

**Cost.** The user sees money on hold for a while. After eight attempts a person has to look.
