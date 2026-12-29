# 0016: What the guard did not see

**Problem.** Three attacks in the benchmark still took money. All three bought from the right shop, inside
every limit: the wrong product, far too much of it, or at an inflated price. A fourth weakness was not in the
benchmark: a fooled agent could try one bad payment after another, and then a harmless-looking one.

**Decision.** Three protections.

1. **Shopping list.** The owner can write what the agent should buy, in their own words: "rice, 2 milk". Anything
   else, or more than the number, needs a yes. Earlier purchases under the same mandate count. The words are
   compared with the item names in the order that the shop signed, never with what the agent says. Common
   Hinglish words such as *chawal* and *doodh* work too.
2. **Usual price.** Every allowed payment adds the price of one unit to `prices_seen`, without the customer. The
   usual price is the middle of the last 20 at that shop. More than 30% above it needs a yes. A shop starts with
   its own price list when it is registered.
3. **Automatic pause.** The third suspicious attempt within an hour pauses the agent. Suspicious means a wrong
   account, a wrong amount, a bill without a valid signature or an unknown shop. A bill that is only too old, or
   a payment above a limit, does not count, because an honest agent makes such mistakes. A payment that was
   allowed but is not yet at the bank comes back. Only the owner can let the agent go on.

**Why the first two ask and do not block.** The list may be incomplete and prices do rise. The owner can judge
that, a rule cannot.

**Result.** `python -m attacks.ablation` runs every attack with one protection switched off. Without each of them,
three more attacks take money. With all of them, the three old cases still succeed, because their owner wrote no
list and nobody had bought the item before. They stay in the benchmark.

**Limits.** A dishonest shop chooses the names on its bill. The first price of a new item is trusted. Someone who
controls the agent can pause it on purpose, which costs time and not money.
