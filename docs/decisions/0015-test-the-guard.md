# 0015: A page to test the guard

**Problem.** "My own trick" was the last option in a list, so people did not find it. It also counted
earlier payments. After two honest tests, a third honest payment had to wait for a yes, and that looked
like a fault.

**Decision.** The hosted demo has its own page, *Try it*. A visitor writes the item, the amount, the account
and the bill. Eight examples fill in the form. An honest payment goes through, and a wrong one is stopped.

**The money goes on, the history does not.** The test balance starts at ₹25,000 and goes down when a payment
goes through. Each test still gets a new user, who starts with the money that the last test left and with the
visitor's own limits, in the same state. So the rules about repeated and split payments see only what the
visitor wrote now. "Count my earlier tests too" keeps the user, which is the way to see those rules. A paused
agent is paused here too. With PayRekha off, the lost money leaves the test balance as well. That payment is in
no ledger, so the test after it always opens a new user.

**How it explains itself.** The answer is a table with all 15 rules in the order in which the engine runs
them. Each row has what the rule saw and what it allows. Both values are the ones that the engine saved
with the payment (`hosted/look.py`, `compared`). A rule that failed also says why it exists.

**"A bill that is already paid".** The page first pays the bill at its real amount, and then sends the
visitor's payment with the same bill.

**Limits.** The hints below the fields, such as "Same as the bill", only compare the form with the bill. They
are not the guard. The React version does not have this page, because its browser never holds an agent key.
