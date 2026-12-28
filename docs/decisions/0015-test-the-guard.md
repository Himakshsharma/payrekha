# 0015: A page to test the guard

**Problem.** "My own trick" was the last option in a list, so people did not find it. It also counted
earlier payments. After two honest tests, a third honest payment had to wait for a yes, and that looked
like a fault.

**Decision.** The hosted demo has its own page, *Try it*. A visitor writes the item, the amount, the account
and the bill. Eight examples fill in the form. An honest payment goes through, and a wrong one is stopped.

**One wallet for each test.** Every test gets a new user with ₹25,000 and the visitor's own limits, in the
same state. So the answer depends only on what the visitor wrote. "Count my earlier tests too" keeps the
wallet, which is the way to see the rules about repeated and split payments. A paused agent is paused here too.

**How it explains itself.** The answer is a table with all 15 rules in the order in which the engine runs
them. Each row has what the rule saw and what it allows. Both values are the ones that the engine saved
with the payment (`hosted/look.py`, `compared`). A rule that failed also says why it exists.

**"A bill that is already paid".** The page first pays the bill at its real amount, and then sends the
visitor's payment with the same bill.

**Limits.** The hints below the fields, such as "Same as the bill", only compare the form with the bill. They
are not the guard. The React version does not have this page, because its browser never holds an agent key.
