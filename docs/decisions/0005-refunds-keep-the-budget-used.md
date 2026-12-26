# 0005: Refunds do not restore the budget

**Decision.** A refund returns money to the wallet, not to the mandate.

**Why.** The mandate limits what the agent may spend in total. If refunds restored it, an agent and a
dishonest shop could buy and refund in a loop.

**Cost.** After a genuine refund the user has to raise the limit or create a new mandate.
