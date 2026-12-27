# 0012: The page explains itself

**Replaced by [decision 0013](0013-payment-app.md).**

**Problem.** A new visitor met words such as "The line: Drawn" and a list of scenarios. Nothing said what
the project is, what to press first, or what to do after a result.

**Decision.**

- Shopping opens with one short paragraph and three steps in order. The next step is always the blue
  button, and it also stands below each result. Everything else is behind "Or set up your own trip".
- "Is PayRekha checking? Yes / No" replaces "The line: Drawn / Not drawn".
- Each rule opens and says why it exists. The text is in `rules.json`, next to the rule's wording.
- In the hosted version, a visitor writes on the payment slip and drags it over the red line. A button
  does the same for a keyboard or a phone.
- In the hosted version, the permission letter changes while the limits move. Below it, five example
  payments show what the letter would do.

**Limits.** The examples call the real policy engine (`hosted/preview.py`), but each counts as the
first payment of the day and the risk model is left out. The page says so. In the hosted version, a
sentence that leaves something out keeps the old value for it. The page names what was missing, and
nothing counts until the visitor signs. The browser scripts in `hosted/parts.py` only draw and report.
Python and the API check everything they send.
