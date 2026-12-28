# 0013: The interface works like a payment app

**Replaced by [decision 0014](0014-net-banking.md).**

**Problem.** The notebook look (0010) and its guided steps, slips and letters (0012) put too much on one
screen. People had to learn the notebook before they could learn what PayRekha does.

**Decision.** Three pages: *Try it*, *My limits* and *Proof*.

- The left side holds the choices. The right side holds one large result: the amount, who gets it, and
  the answer in a few words.
- The colour of the right side is the answer. Red is stopped, amber asks, green is paid, near-black is
  money lost with PayRekha off, and blue waits. The words always say the same thing.
- At most three reasons are shown. All 15 checks, and what the agent did, open with one click.
- A question from the agent is answered inside the result. There is no page for approvals.
- Under *My limits*, the hosted version shows what five example payments would do while the limits move.
- *Proof* draws the same 45 attacks twice, without PayRekha and with it. One square is one attack.

**How.** `apps/web/src/payrekha.css` and `apps/web/src/rules.json` are the only copies of the look and the
wording of the rules. The React app imports them and the Streamlit page reads them. The payment logic did
not change.

**Limits.** The five examples call the real policy engine (`hosted/preview.py`), but each counts as the
first payment of the day and the risk model is left out. The page says so. The hosted *Proof* page opens
with the last saved run, with its date, and can run the test again. The browser scripts in
`hosted/parts.py` only draw and report. Python and the API check everything they send.
