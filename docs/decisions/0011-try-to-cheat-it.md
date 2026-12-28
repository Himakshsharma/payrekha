# 0011: Visitors can write their own attack

**The page is now called "Try it". See [decision 0015](0015-test-the-guard.md). What follows about the
request itself still holds.**

**Decision.** The hosted demo lets the visitor be the thief, under "My own trick". They choose a real bill, may
change it or show an old one, and write the amount, the account and the note to the owner.

**Why.** Fixed scenarios can look rehearsed. An attack that the visitor wrote cannot be.

**How.** `hosted/thief.py` makes no decision. It sends the request to the same API route, with the same
limited agent key, as the agent's own payments. The threat model already assumes that an attacker
controls every request of the agent, so this gives away nothing new.

**Limits.** Each visitor can only reach their own simulated wallet, and one visit has a limited number
of tries. An honest payment within the limits passes, and the checks say why. The full React version
does not have this, because the browser there never holds an agent key.
