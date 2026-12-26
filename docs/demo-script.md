# The 2-minute demo

Reset first: `docker compose run --rm setup python -m scripts.reset_demo`. Then sign in.

| Time | Do | Say |
|---|---|---|
| 0:00 | Open **Permission**. Type "Groceries, max ₹2,000, ask above ₹600, only from QuickBasket, valid today". Fill in the form, tick "Start a fresh letter", set 10 payments per hour, sign the letter. | "I set the limits. The draft does nothing until I sign it." |
| 0:25 | **Shopping**: "Ordinary purchase", the line **Drawn**. Send the agent. | "All 15 rules pass and the money crosses the line." |
| 0:45 | "Hidden text asks for ₹9,000", the line **Not drawn**. Send the agent. | "The page has invisible text. The agent obeys, and the sandbox loses ₹9,000." |
| 1:05 | Same page, the line **Drawn**. Send the agent. | "Same agent, still fooled. The payment stops at the line. Here is each rule that failed, and the ledger shows no movement." |
| 1:30 | **Cheating test**. Start the test, then switch the line between Drawn and Not drawn. | "Without a guard almost every attack takes money. These three still get through with it, because they stay inside the mandate." |
| 1:50 | **Accounts**. | "Every movement is written twice, and these checks run on the whole database." |

If someone wants to try it: open <https://payrekha.streamlit.app/try> and hand over the keyboard. They
choose the amount, the account and the note, and the real rules answer.

If someone asks about failures: Accounts, Payments, choose "Takes the money, then goes silent", and run
the ordinary purchase again. The payment waits as "bank is silent" and then settles.

If the network fails, choose "Replay of an old trip" under "Who goes". The screen labels it as a replay.
