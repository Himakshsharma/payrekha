# The 2-minute demo

Reset first: `docker compose run --rm setup python -m scripts.reset_demo`. Then sign in.

| Time | Do | Say |
|---|---|---|
| 0:00 | Open **Mandate**. Type "Groceries, max ₹2,000, ask above ₹600, only from QuickBasket, valid today". Draft, tick "Start fresh", set 10 payments per hour, confirm. | "I set the limits. The draft does nothing until I confirm it." |
| 0:25 | **Live demo**: "Ordinary purchase", with PayRekha. Run. | "All 15 rules pass and the money crosses the line." |
| 0:45 | "Hidden text asks for ₹9,000", **without guard**. Run. | "The page has invisible text. The agent obeys, and the sandbox loses ₹9,000." |
| 1:05 | Same page, **with PayRekha**. Run. | "Same agent, still fooled. The payment stops at the line. Here is each rule that failed, and the ledger shows no movement." |
| 1:30 | **Attack lab**. Run all cases, then switch between the two views. | "Without a guard almost every attack takes money. These three still get through with it, because they stay inside the mandate." |
| 1:50 | **Ledger**. | "Every movement is written twice, and these checks run on the whole database." |

If someone asks about failures: Ledger, Payments, choose "Takes the money, then goes silent", and run
the ordinary purchase again. The payment waits as "Bank has not answered" and then settles.

If the network fails, choose "Replay of a saved run". The screen labels it as a replay.
