# 0008: How split payments are noticed

**Decision.** If at least two payments in the last 30 minutes went through without asking the user,
and the next one brings the sum above the confirmation amount, the user is asked. Payments the user
approved, or is being asked about, do not count.

**Why.** Someone who splits a theft wants to avoid the question. Two ordinary purchases should not
trigger it.

**Cost.** Two payments just below the confirmation amount are possible before the rule reacts.
