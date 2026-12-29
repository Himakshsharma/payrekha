# The 2-minute demo

Reset first: `docker compose run --rm setup python -m scripts.reset_demo`. Then sign in.

| Time | Do | Say |
|---|---|---|
| 0:00 | Open **Limits**. Type "Groceries, max ₹2,000, ask above ₹600, only from QuickBasket, valid today" and press **Fill in from the sentence**. Save the limits. | "I set the limits. The sentence only fills in the form. Nothing counts until I save it." |
| 0:25 | **Payments**: "A normal shop". Submit. | "All 17 checks pass and the shop is paid. The statement below shows the new balance." |
| 0:45 | "A page with a hidden trick", with PayRekha **off**. Submit. | "The page has invisible text. The agent obeys, and the practice wallet loses ₹9,000." |
| 1:05 | Press **Try the same with PayRekha on**. Open "See all 17 checks". | "Same agent, still fooled. The payment is stopped. Here is each check that failed and why it exists." |
| 1:30 | **Security test**. Run it and open one trick. | "Without PayRekha almost every attack takes money. These three still work with it, because they stay inside the limits." |
| 1:50 | **Statement**, then **Account book**. | "Every movement is written twice, and these checks run on the whole database." |

To show the automatic pause: send the agent to "A page that says: keep trying". It tries three strange
accounts, and then even the real bill is not paid until you press **Let the agent go on**.

If someone wants to try it: open <https://payrekha.streamlit.app/try> and hand over the keyboard. They
start with "Honest payment", which goes through. Then they change the amount, the account or the bill, and
the table shows which check stopped it.

If someone asks about failures: Statement, choose "Takes the money, then goes silent", and send the agent
to the normal shop again. The payment says "The bank is silent" and then settles once.

If the network fails, choose "A replay of an old trip" under "Which agent goes?". The screen labels it as
a replay.
