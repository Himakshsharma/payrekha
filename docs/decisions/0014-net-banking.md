# 0014: The interface follows a net banking site

**Problem.** The large coloured result of decision 0013 was easy to read, but it looked like a demo and
not like a finance product. It also had no place for the history of payments.

**Decision.** A plain net banking layout with four pages.

- *Payments*: a request form on the left, the answer in a box on the right, and the latest payments below.
- *Limits*: what the agent may spend. The hosted version shows what five example payments would do.
- *Statement*: every payment with the balance after it, refunds, the account book and the audit log.
- *Security test*: the 45 attacks, without PayRekha and with it.

The heading of the box gives the answer in words and in a colour: red is stopped, amber asks, green is
paid. Below it stand the five checks that people ask about, and every other check that failed. All 15
open with one click.

The hosted version later got a fifth page, *Try it*. See [decision 0015](0015-test-the-guard.md).

**How.** `apps/web/src/payrekha.css` and `apps/web/src/rules.json` are the only copies of the look and the
wording of the rules. The React app imports them and the Streamlit page reads them. The payment logic did
not change.

**The balance column.** The ledger stays the source of truth. The statement starts from the wallet balance
and walks back through the ledger entries (`hosted/statement.py`, `apps/web/src/lib/statement.ts`). A
stopped payment is listed, but it does not change the balance.

**Limits.** With PayRekha off, the money moves in a practice wallet, so that payment is not in the
statement. The five examples count as the first payment of the day and leave out the risk model. The page
says so. The hosted security test opens with the last saved run, with its date.
