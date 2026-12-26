# 0001: Rules decide, not an LLM

**Decision.** A pure function with fixed rules allows, blocks or asks. No model can allow a payment.

**Why.** The attacker writes part of what a model reads. Rules give the same answer every time, can be
tested at their boundaries, and can be explained to the user.

**Cost.** Rules cannot judge whether a purchase is sensible. Bad purchases inside the mandate remain.
