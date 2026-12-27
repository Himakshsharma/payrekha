# The 2-minute demo

Reset first: `docker compose run --rm setup python -m scripts.reset_demo`. Then sign in.

| Time | Do | Say |
|---|---|---|
| 0:00 | Open **Permission**. Type "Groceries, max ₹2,000, ask above ₹600, only from QuickBasket, valid today". Fill in the form, tick "Start a fresh letter", set 10 payments per hour, sign the letter. | "I set the limits. The draft does nothing until I sign it." |
| 0:25 | **Shopping**, "Set up your own trip": "Ordinary purchase", PayRekha checking: **Yes**. Send the agent. | "All 15 rules pass and the money crosses the line." |
| 0:45 | Press **1. Send the agent. Nobody checks.** | "The page has invisible text. The agent obeys, and the sandbox loses ₹9,000." |
| 1:05 | Press **2. Same page. PayRekha checks.** Open one failed rule. | "Same agent, still fooled. The payment stops at the line. Here is each rule that failed, and the ledger shows no movement." |
| 1:30 | **45 tricks**. Start the test, then switch PayRekha off and on. | "Without a guard almost every attack takes money. These three still get through with it, because they stay inside the mandate." |
| 1:50 | **Accounts**. | "Every movement is written twice, and these checks run on the whole database." |

If someone wants to try it: open <https://payrekha.streamlit.app/try> and hand over the keyboard. They
write the amount and the account on the slip and drag it over the red line. The real rules answer.

If someone asks about failures: Accounts, Payments, choose "Takes the money, then goes silent", and run
the ordinary purchase again. The payment waits as "bank is silent" and then settles.

If the network fails, choose "Replay of an old trip" under "Who goes". The screen labels it as a replay.
