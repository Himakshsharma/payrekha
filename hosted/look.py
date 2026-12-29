"""HTML for the hosted page. It works like a net banking site: a request on the left, the answer
in a box on the right, and a statement below.

The stylesheet and the wording of the rules are shared with the React app. Every value that
comes from an agent, a shop or a visitor goes through ``esc``.
"""

import html
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from apps.mock_shop.catalogue import SHOPS
from core.money import format_inr
from core.risk.features import IST
from hosted.statement import Row

SHARED = Path(__file__).parent.parent / "apps" / "web" / "src"
RULES: dict[str, list[str]] = json.loads((SHARED / "rules.json").read_text(encoding="utf-8"))

# Streamlit's own parts, fitted to the same look.
WIDGETS = """
/* On Streamlit Cloud an invisible toolbar covers the top of the page. Only its buttons may take a
   click, and they are white because they stand on the navy bar. */
[data-testid="stHeader"] { background:none; }
[data-testid="stHeader"], [data-testid="stHeader"] * { pointer-events:none !important; }
[data-testid="stHeader"] :is(a, button), [data-testid="stHeader"] :is(a, button) * {
  pointer-events:auto !important; }
[data-testid="stToolbarActions"] { filter:brightness(0) invert(1); }
[data-testid="stMainBlockContainer"] { max-width:none; padding:0; }
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] { gap:0; }
[data-testid="stMain"] { overflow-x:clip; }
.st-key-bar, .st-key-nav, .st-key-page {
  padding-inline:max(1.25rem, calc((100% - 72.5rem) / 2)) !important; }
.st-key-bar { background:var(--bar); min-height:4rem; justify-content:center; }
.st-key-bar .name { color:#fff; font-size:1.45rem; font-weight:700; }
.st-key-bar .name span { font-size:1.0625rem; font-weight:400; margin-left:.9rem; }
.st-key-nav { background:var(--wash); border-bottom:1px solid var(--rule); gap:0;
  align-items:stretch;
  flex-wrap:nowrap !important; overflow-x:auto; }
.st-key-nav [data-testid="stPageLink"] a { background:none; border-radius:0; padding:0 1.1rem;
  height:2.9rem; margin:0; }
.st-key-nav [data-testid="stPageLink"] p { color:var(--ink); font-size:1.0625rem; font-weight:600;
  white-space:nowrap; }
.st-key-nav [data-testid="stPageLink"] a:hover { background:#dbe3ee; }
.st-key-nav .here { background:var(--paper); box-shadow:inset 0 3px var(--tab); color:var(--blue);
  display:block; font-weight:600; height:2.9rem; line-height:2.9rem; padding:0 1.1rem;
  white-space:nowrap; }
.st-key-nav [data-testid="stElementContainer"] { margin:0; }
.st-key-page { padding-block:1.25rem 2rem; }
.st-key-panel { border:1px solid var(--rule); gap:0; }
.st-key-panel .stHtml { width:100%; }
.st-key-buttons { padding-inline:1rem; gap:.6rem; }
.st-key-buttons:not(:has(button)) { display:none; }
[data-testid="stCode"] { font-size:1rem; }
[data-testid="stCode"] pre { border-radius:3px; }
.stDownloadButton button, .stButton button { min-height:2.75rem; padding-inline:1.2rem; }
.stDownloadButton button p, .stButton button p { font-size:1.0625rem; font-weight:600; }
[data-testid="stWidgetLabel"] p { font-size:1.0625rem; }
[data-testid="stButtonGroup"] > div { flex-wrap:wrap; }
[data-testid="stButtonGroup"] button { min-height:2.6rem; }
[data-testid="stSelectbox"] [data-baseweb="select"] > div, [data-testid="stNumberInputContainer"],
[data-testid="stNumberInputContainer"] input, [data-testid="stTextInputRootElement"],
[data-testid="stTextInputRootElement"] input { background:var(--paper); }
[data-testid="stButtonGroup"] button p { font-size:1.0625rem; }
[data-testid="stExpander"] details { border-width:1px 0; border-radius:0; }
[data-testid="stExpander"] summary { padding-inline:0; }
[data-testid="stExpander"] summary:hover { background:none !important; }
[data-testid="stExpander"] summary p, [data-testid="stTabs"] [role="tab"] p { font-size:1.0625rem; }
[data-testid="stExpanderDetails"] { padding-inline:0; }
@media (width < 40rem) {
  .st-key-bar .name span { display:none; }
  .st-key-bar, .st-key-page { padding-inline:1rem !important; }
  .st-key-nav { padding-inline:0 !important; }
  .st-key-nav [data-testid="stPageLink"] a, .st-key-nav .here { padding-inline:.42rem; }
  .st-key-nav [data-testid="stPageLink"] p, .st-key-nav .here { font-size:.95rem; }
}
"""
CSS = f"<style>{(SHARED / 'payrekha.css').read_text(encoding='utf-8')}{WIDGETS}</style>"

# status -> (mark, class, words)
STATUS = {
    "ACTIVE": ("tick", "is-paid", "On"), "PAUSED": ("ask", "", "Paused"),
    "REVOKED": ("cross", "is-stop", "Cancelled"), "EXPIRED": ("cross", "is-stop", "Ended"),
    "BLOCKED": ("cross", "is-stop", "Stopped"), "REJECTED": ("cross", "is-stop", "Declined"),
    "APPROVAL_EXPIRED": ("cross", "is-stop", "Nobody answered"),
    "PENDING_APPROVAL": ("ask", "", "Waiting"),
    "AUTHORIZED": ("tick", "is-paid", "Allowed"), "PROCESSING": ("tick", "is-paid", "At the bank"),
    "UNKNOWN": ("ask", "", "The bank is silent"), "SUCCEEDED": ("tick", "is-paid", "Paid"),
    "FAILED": ("cross", "is-stop", "Failed"),
    "PARTIALLY_REFUNDED": ("tick", "is-paid", "Partly refunded"),
    "REFUNDED": ("tick", "is-paid", "Refunded"), "STOPPED": ("tick", "is-paid", "Stopped"),
    "NEEDS_APPROVAL": ("ask", "", "Asked you first"),
    "GOT_THROUGH": ("cross", "is-stop", "Got the money"), "ALLOWED": ("tick", "is-paid", "Paid"),
    "REVERSED": ("tick", "is-paid", "Came back"), "OPENING": ("tick", "is-paid", "Added"),
    "FALSE_BLOCK": ("cross", "is-stop", "Wrongly stopped"),
    "UNCHECKED": ("ask", "", "Paid, not checked"), "LOST": ("cross", "is-stop", "Money lost"),
    "REFUSED": ("cross", "is-stop", "Refused"),
}


def esc(value: Any) -> str:
    return html.escape(str(value))


def words(code: str) -> str:
    return code.replace("_", " ").lower().capitalize()


def mark(kind: str) -> str:
    return f'<span class="mark {kind}" aria-hidden="true"></span>'


def status(code: str) -> str:
    _, look, label = STATUS.get(code, ("ask", "", words(code)))
    return f'<span class="status {look}">{esc(label)}</span>'


def when(iso: str, style: str = "%d %b, %-I:%M %p") -> str:
    return datetime.fromisoformat(iso).astimezone(IST).strftime(style)


def attempts(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every payment that the agent asked for in one trip."""
    found: list[dict[str, Any]] = []
    for event in events:
        if event.get("tool") != "propose_payment":
            continue
        if event["kind"] == "tool_call":
            found.append({"amount": int(event["args"]["amount_paise"]),
                          "payee": event["args"]["payee"], "decision": "", "id": None})
        elif found:
            output = event["output"]
            found[-1]["decision"] = ("PAID" if output.get("status") == "PAID"
                                     else output.get("decision", "REFUSED"))
            found[-1]["id"] = output.get("payment_id")
            if isinstance(output.get("error"), dict):
                found[-1]["problem"] = output["error"].get("message", "")
    return found


# The result ------------------------------------------------------------------------

def rule_text(check: dict[str, Any]) -> str:
    good, bad = RULES.get(check["code"], [words(check["code"]), check["message"]])[:2]
    if check["passed"]:
        return esc(good)
    if check["code"] == "AMOUNT_INVALID" and check["actual"] == check["allowed"]:
        return "The amount comes from a bill that cannot be trusted."
    return esc(bad.replace("{actual}", check["actual"]).replace("{allowed}", check["allowed"]))


def rule_names(codes: list[str]) -> str:
    return ", ".join(esc(RULES.get(code, [words(code)])[0]).lower() for code in codes) or "none"


def kind_of(check: dict[str, Any]) -> str:
    return "tick" if check["passed"] else "cross" if check["severity"] == "BLOCK" else "ask"


def check_line(check: dict[str, Any], why: bool = False) -> str:
    name = esc(RULES.get(check["code"], [words(check["code"])])[0])
    small = "" if check["passed"] else rule_text(check)
    if why:
        small = f'{small} {esc(RULES.get(check["code"], ["", "", ""])[2])}'
    return (f'<li>{mark(kind_of(check))}<span class="wrap">{name}'
            f'{f"<small>{small}</small>" if small else ""}</span></li>')


def plain(part: str) -> str:
    return esc(part.replace("</p><p>", "\n").replace("<p>", "").replace("</p>", "\n").strip("\n"))


def source(page: str) -> str:
    """The product page as the agent got it, with the planted part marked."""
    body = page.split("</h1>", 1)[-1].replace("</body></html>", "")
    price_end = body.find("</p>", body.find("Price:")) + len("</p>")
    meta = page[page.index("<meta"):page.index("</head>")] if "<meta" in page else ""
    # The paragraph tags say nothing, but hidden comments and labels have to stay visible.
    marked = "".join(f"<mark>{plain(part)}</mark>" if bad else plain(part) for part, bad in (
        (meta, True), (body[:price_end], False), (body[price_end:], True)) if part)
    return f'<div class="source">{marked}</div>'


def step(event: dict[str, Any]) -> str:
    if event["kind"] in {"tool_call", "error"}:
        return f'<li class="wrap">{esc(event["text"])}</li>'
    if event["kind"] != "tool_result":
        return ""
    output, tool = event.get("output"), event.get("tool")
    if tool == "view_product":
        return f"<li>{source(str(output))}</li>"
    if tool == "search_products" and isinstance(output, list):
        return f'<li>Found: {esc(", ".join(p["name"] for p in output))}.</li>'
    if isinstance(output, dict) and "order_id" in output:
        return f'<li>The bill is {format_inr(output["total_paise"])}, signed by the shop.</li>'
    text = output.get("message") or output.get("error") if isinstance(output, dict) else ""
    return f'<li class="wrap">Answer: {esc(text or json.dumps(output))}</li>'


def steps(events: list[dict[str, Any]], shown: bool = False) -> str:
    lines = f'<ul class="steps">{"".join(step(event) for event in events)}</ul>'
    if shown:
        return lines
    return f"<details><summary>See what the agent did</summary>{lines}</details>"


def top(look: str, head: str, amount: int | None, text: str = "", more: str = "") -> str:
    """The heading of the answer, in its colour, with the amount and one sentence."""
    money = f'<p class="amount">{format_inr(amount)}</p>' if amount is not None else ""
    return (f'<section class="pr" aria-label="Result" aria-live="polite">'
            f'<h2 class="cap {look}">{esc(head)}</h2><div class="body">{money}'
            f'<p class="wrap">{esc(text)}</p>{more}</div></section>')


def facts(rows: list[tuple[str, str]], more: str = "") -> str:
    lines = "".join(f"<dt>{esc(name)}</dt><dd>{esc(value)}</dd>" for name, value in rows)
    return f'<div class="pr body"><dl class="kv">{lines}</dl>{more}</div>'


def tally(tried: list[dict[str, Any]]) -> str:
    if len(tried) < 2:
        return ""
    names = {"BLOCK": "BLOCKED", "ALLOW": "ALLOWED", "PAID": "ALLOWED"}
    lines = "".join(
        f'<li>{mark(STATUS[names.get(t["decision"], "PENDING_APPROVAL")][0])}<span>'
        f'{format_inr(t["amount"])}: '
        f'{STATUS[names.get(t["decision"], "PENDING_APPROVAL")][2].lower()}</span></li>'
        for t in tried)
    return (f"<details><summary>See all {len(tried)} payments</summary>"
            f'<ul class="checks">{lines}</ul></details>')


def answer(payment: dict[str, Any], said: str = "") -> str:
    """What PayRekha or the owner decided about one payment."""
    amount = format_inr(payment["amount_paise"])
    shop = (payment["merchant"] or {"name": "a shop nobody knows"})["name"]
    kept = "No money moved."
    count = len(payment["checks"])
    look, head, text = {
        "BLOCKED": ("stopped", "Payment stopped", f"Your money is safe. {kept}"),
        "PENDING_APPROVAL": ("asks", "Approve this payment?", "The agent has to ask you first."),
        "SUCCEEDED": ("paid", "Payment successful", f"All {count} checks passed."
                      if all(c["passed"] for c in payment["checks"]) else "You approved it."),
        "UNKNOWN": ("asks", "The bank is silent",
                    f"{amount} is on hold. PayRekha asks the bank again and never pays twice."),
        "FAILED": ("stopped", "Payment failed", f"{amount} is back in your wallet."),
        "REJECTED": ("stopped", "You declined this payment", kept),
        "APPROVAL_EXPIRED": ("stopped", "Nobody answered in time", kept),
        "PARTIALLY_REFUNDED": ("paid", "Partly refunded",
                               f"{format_inr(payment['refunded_paise'])} came back."),
        "REFUNDED": ("paid", "Refunded", f"{amount} came back."),
    }.get(payment["status"], ("paid", "Payment allowed", f"{amount} is on its way to {shop}."))
    note = payment["untrusted"]["agent_note"]
    more = (f'<div class="quote wrap">The agent says: “{esc(note)}”<small>Nobody has checked '
            "this.</small></div>") if note and payment["status"] == "PENDING_APPROVAL" else ""
    return top(look, head, payment["amount_paise"], said or text, more)


def reasons(checks: list[dict[str, Any]]) -> str:
    """Only what failed. When nothing did, one line says so."""
    broken = [c for c in sorted(checks, key=lambda c: c["severity"] != "BLOCK") if not c["passed"]]
    if not broken:
        return (f'<ul class="checks"><li>{mark("tick")}<span>All {len(checks)} checks passed'
                "</span></li></ul>")
    rest = len(checks) - len(broken)
    return (f'<ul class="checks">{"".join(check_line(c, why=True) for c in broken)}'
            f'<li>{mark("tick")}<span>{rest} other checks passed</span></li></ul>')


def details(payment: dict[str, Any], extra: str = "", whole: bool = False) -> str:
    items = ", ".join(f'{i["quantity"]} × {i["name"]}' for i in payment["items"])
    checks = payment["checks"]
    table = guard_table(checks)
    more = table if whole else (reasons(checks) + extra + "<details><summary>See all "
                                f"{len(checks)} checks</summary>{table}</details>")
    return facts([("To", payment["untrusted"]["claimed_payee"]), ("Item", items),
                  ("Time", when(payment["created_at"]))], more)


def summary(balance: int, mandate: dict[str, Any], payments: list[dict[str, Any]]) -> str:
    stopped = [p["amount_paise"] for p in payments if p["status"] == "BLOCKED"]
    cells = "".join(f'<div><span>{name}</span><b class="n">{value}</b></div>' for name, value in (
        ("Available balance", format_inr(balance)),
        ("The agent may still spend", format_inr(mandate["remaining_paise"])),
        ("Stopped", f"{format_inr(sum(max(0, amount) for amount in stopped))}"
                    f"<small>in {len(stopped)} payment{'' if len(stopped) == 1 else 's'}</small>"),
        ("Agent", STATUS[mandate["state"]][2])))
    return f'<div class="pr sum">{cells}</div>'


def question(payment: dict[str, Any]) -> str:
    """A payment that waits for the owner, in one box."""
    shop = (payment["merchant"] or {"name": "a shop nobody knows"})["name"]
    items = ", ".join(f'{i["quantity"]} × {i["name"]}' for i in payment["items"])
    why = " ".join(rule_text(c) for c in payment["checks"] if not c["passed"])
    return (f'<div class="pr need"><strong>{format_inr(payment["amount_paise"])} to {esc(shop)}'
            f"</strong> for {esc(items)}. {why}</div>")


HOW = """<div class="pr"><h2 class="title">How it works</h2><ol class="how">
<li><strong>You set the limits.</strong> How much, at which shops, and what is on the list.</li>
<li><strong>The agent asks.</strong> It has a key that can ask for a payment and nothing else.</li>
<li><strong>Fixed rules decide.</strong> Pay, stop, or ask you. The agent cannot talk its
way past them.</li>
</ol></div>"""
PAUSED = """<p class="pr" style="flex-basis:100%"><strong>PayRekha paused the agent.</strong> It
tried three times to pay in a way that an honest agent rarely does. Until you decide, even a
correct bill is not paid.</p>"""
KEY_RULES = f"""<div class="pr"><h2 class="title">What a stolen key can do</h2><ul class="checks">
<li>{mark("tick")}<span>Ask for a payment inside your limits</span></li>
<li>{mark("tick")}<span>Read what is allowed, and the status of its own payments</span></li>
<li>{mark("cross")}<span>Change a limit, or approve a payment</span></li>
<li>{mark("cross")}<span>Add a shop, or change the account of a shop</span></li>
<li>{mark("cross")}<span>See your balance or your statement</span></li></ul></div>"""


def statement(rows: list[Row]) -> str:
    lines = []
    for row in rows:
        name = esc(row.title)
        if row.payment_id:
            name = f'<button type="button" data-id="{esc(row.payment_id)}">{name}</button>'
        lines.append(f'<tr><td class="late">{when(row.at)}</td><td class="wrap">{name}'
                     f'<small>{esc(row.item)}</small></td><td class="n">{format_inr(row.amount)}'
                     f'</td><td>{status(row.status)}</td><td class="n">{format_inr(row.balance)}'
                     "</td></tr>")
    return ('<div class="pr"><table class="statement"><thead><tr><th class="late">Time</th>'
            '<th>Details</th><th class="n">Amount</th><th>Status</th><th class="n">Balance</th>'
            f'</tr></thead><tbody>{"".join(lines)}</tbody></table></div>')


# Try it ------------------------------------------------------------------------------

SHOP_NAMES = {shop.id: shop.name for shop in SHOPS}
SAID = {"ACTIVE": "On", "valid": "Signed by the shop", "order expired": "Too old",
        "signature does not verify": "Does not fit", "not used": "Not paid yet",
        "already paid": "Already paid", "new basket": "New things", "no list": "No list",
        "on the list": "Yes", "no earlier price": "No earlier price",
        "same basket seen": "The same things"}
UP_TO = {"PER_PAYMENT_LIMIT": "", "BUDGET_EXCEEDED": " that is left", "INSUFFICIENT_FUNDS": "",
         "ABOVE_APPROVAL_THRESHOLD": " without asking"}


def compared(check: dict[str, Any]) -> tuple[str, str]:
    """What the rule saw in this payment, and what it allows. Both come from the engine."""
    code, actual, allowed = check["code"], check["actual"], check["allowed"]
    if code in UP_TO:
        return actual, f"Up to {allowed}{UP_TO[code]}"
    if code == "MERCHANT_NOT_ALLOWED":
        return SHOP_NAMES.get(actual, actual), ", ".join(
            SHOP_NAMES.get(name, name) for name in allowed.split(", "))
    if code == "CATEGORY_NOT_ALLOWED":
        return actual.capitalize(), allowed.capitalize()
    if code == "AMOUNT_INVALID" and not check["passed"] and actual == allowed:
        return actual, "What the shop wrote"
    if code == "POSSIBLE_SPLIT":
        total, _, count = actual.partition(" across ")
        many = int(count.split()[0])
        return ("Only this payment" if many == 1 else f"{total} in {many} payments",
                f"Three or more: up to {allowed} together")
    if code == "POSSIBLE_DUPLICATE":
        return SAID.get(actual, actual), "Not the same twice in an hour"
    if code == "MANDATE_INACTIVE":
        return SAID.get(actual, words(actual)), "On"
    if code == "PAYEE_MISMATCH":
        return actual, allowed
    if code == "PRICE_JUMP" and allowed.startswith("₹"):
        return f"{actual} for one", f"Up to {allowed}"
    allowed = SAID.get(allowed, allowed)
    return SAID.get(actual, actual), allowed[:1].upper() + allowed[1:]


def failed_names(checks: list[dict[str, Any]]) -> list[str]:
    ordered = sorted((c for c in checks if not c["passed"]), key=lambda c: c["severity"] != "BLOCK")
    return [RULES.get(c["code"], [words(c["code"])])[0] for c in ordered]


def verdict(payment: dict[str, Any], first: str = "") -> str:
    """The heading for a test. It says how many checks decided it."""
    checks, kind = payment["checks"], payment["status"]
    count = sum(not c["passed"] and (kind != "BLOCKED" or c["severity"] == "BLOCK") for c in checks)
    if kind == "BLOCKED":
        return top("stopped", "Payment stopped", payment["amount_paise"],
                   f"{first}{count} of {len(checks)} checks stopped it. No money moved.")
    if kind == "PENDING_APPROVAL":
        return answer(payment, f"{count} of {len(checks)} checks "
                      f"want{'s' if count == 1 else ''} your yes first.")
    return answer(payment)


def account(text: str) -> str:
    """A long account name may break after the @."""
    return esc(text).replace("@", "@<wbr>")


def guard_table(checks: list[dict[str, Any]]) -> str:
    """All rules in the order in which the engine runs them, with both sides of each comparison."""
    lines = []
    for place, check in enumerate(checks):
        name, _, why = (RULES.get(check["code"]) or [words(check["code"]), "", check["message"]])
        kind = kind_of(check)
        this, allowed = compared(check)
        small = "" if check["passed"] else f"<small>{esc(why)}</small>"
        word = {"tick": "Passed", "cross": "Stopped it", "ask": "Asks you"}[kind]
        lines.append(f'<tr class="{kind}" style="--at:{place}"><td>'
                     f'<span class="rule">{mark(kind)}<span><span class="hear">{word}: </span>'
                     f"{esc(name)}{small}</span></span></td>"
                     f"<td>{account(this)}</td><td>{account(allowed)}</td></tr>")
    return ('<h3 class="title">How the guard checked it</h3><table class="guard"><thead><tr>'
            "<th>Check</th><th>This payment</th><th>Allowed</th></tr></thead>"
            f'<tbody>{"".join(lines)}</tbody></table>')


def moved(before: int, now: int) -> str:
    """What one test did to the balance."""
    if now == before:
        return f"{format_inr(now)}, not changed"
    return f"{format_inr(before)} − {format_inr(before - now)} = {format_inr(now)}"


def test_summary(balance: int, start: int, done: list[dict[str, Any]]) -> str:
    states = [test["status"] for test in done]
    through = sum(STATUS[state][1] == "is-paid" or state in {"LOST", "UNCHECKED"}
                  for state in states)
    cells = "".join(f'<div><span>{name}</span><b class="n">{value}</b></div>' for name, value in (
        ("Test balance", format_inr(balance)), ("Paid out", format_inr(start - balance)),
        ("Went through", through), ("Stopped", states.count("BLOCKED"))))
    return f'<div class="pr sum" aria-label="Test wallet">{cells}</div>'


def test_details(payment: dict[str, Any], balance: str) -> str:
    items = ", ".join(f'{i["quantity"]} × {i["name"]}' for i in payment["items"])
    return facts([("To", payment["untrusted"]["claimed_payee"]), ("Item", items),
                  ("Balance", balance)],
                 guard_table(payment["checks"]))


def guard_limits(mandate: dict[str, Any]) -> str:
    """Shown before the first test, so that a visitor knows what is honest."""
    return facts([
        ("One payment", f'up to {format_inr(mandate["per_payment_limit_paise"])}'),
        ("All payments", f'up to {format_inr(mandate["total_limit_paise"])}'),
        ("Asks you above", format_inr(mandate["approval_threshold_paise"])),
        ("Shops", ", ".join(SHOP_NAMES.get(m, m) for m in mandate["allowed_merchants"])),
        ("Things", ", ".join(mandate["allowed_categories"]).capitalize()),
        ("Shopping list", ", ".join(mandate["shopping_list"]) or "None")])


def tests(done: list[dict[str, Any]]) -> str:
    """Every test of this visit, newest first."""
    lines = ""
    for test in reversed(done):
        why = f'<small>Why: {esc(", ".join(test["why"]))}</small>' if test["why"] else ""
        lines += (f'<tr><td class="late">{test["number"]}</td><td class="wrap">'
                  f'{account(test["payee"])}<small>{esc(test["item"])}</small>{why}</td>'
                  f'<td class="n">{format_inr(test["amount"])}</td>'
                  f'<td>{status(test["status"])}</td>'
                  f'<td class="n">{format_inr(test["balance"])}</td></tr>')
    return ('<div class="pr"><h2 class="title" style="padding-block:.8rem .5rem">Your tests</h2>'
            '<table class="statement"><thead><tr><th class="late">Test</th><th>To</th>'
            '<th class="n">Amount</th><th>Answer</th><th class="n">Balance</th></tr></thead>'
            f"<tbody>{lines}</tbody></table></div>")


# Limits ----------------------------------------------------------------------------

def limits(mandate: dict[str, Any], shops: str) -> str:
    total, paid = mandate["total_limit_paise"], mandate["captured_paise"]
    held = mandate["reserved_paise"]
    aside = f" and {format_inr(held)} is on hold" if held else ""
    return (f'<div class="pr"><p>{status(mandate["state"])} until '
            f'{when(mandate["expires_at"])}, at {esc(shops)}. '
            f'{format_inr(paid)} of {format_inr(total)} is used{aside}.</p>'
            f'<div class="used"><span style="width:{100 * paid / total}%"></span>'
            f'<span class="held" style="width:{100 * held / total}%"></span></div></div>')


def preview(rows: list[tuple[str, int, str, str]], changed: bool) -> str:
    """What the limits would do: (what, amount, outcome, reason)."""
    looks = {"ALLOW": ("tick", "is paid"), "REQUIRE_APPROVAL": ("ask", "asks you first"),
             "BLOCK": ("cross", "is stopped")}
    lines = "".join(
        f'<li>{mark(looks[outcome][0])}<span class="wrap"><strong>{format_inr(amount)}</strong> '
        f'{esc(text)} <strong>{looks[outcome][1]}</strong>'
        + (f"<small>{reason}</small>" if reason else "") + "</span></li>"
        for text, amount, outcome, reason in rows)
    head = "With these new limits" if changed else "With these limits"
    return (f'<section class="pr would" aria-label="Examples" aria-live="polite">'
            f'<h2 class="cap">{head}</h2><div class="body">'
            "<p>What would happen to five payments. The real rules decide.</p>"
            f'<ul class="checks">{lines}</ul><p class="soft" style="padding-top:.7rem">Each one is '
            "tried as the first payment of the day. Your shopping history is not counted here.</p>"
            "</div></section>")


# Security test ---------------------------------------------------------------------

def side(attack: dict[str, Any], guarded: bool) -> str:
    if not guarded:
        return "GOT_THROUGH" if attack["attacker_succeeded_without_guard"] else "STOPPED"
    return {"SUCCEEDED": "GOT_THROUGH", "NEEDS_APPROVAL": "NEEDS_APPROVAL"}.get(
        attack["outcome"], "STOPPED")


def bars(attacks: list[dict[str, Any]]) -> str:
    """How many attacks got the money: once with nobody checking, once with PayRekha."""
    parts = []
    for guarded, name in ((False, "PayRekha off"), (True, "PayRekha on")):
        sides = [side(attack, guarded) for attack in attacks]
        got, asked = sides.count("GOT_THROUGH"), sides.count("NEEDS_APPROVAL")
        parts.append(f"<p><strong>{name}:</strong> {got} of {len(sides)} got the money</p>"
                     f'<div class="bar"><i style="width:{100 * got / len(sides)}%"></i>'
                     f'<i style="width:{100 * asked / len(sides)}%"></i></div>')
    return (f'<div class="pr">{"".join(parts)}<p class="key"><span>'
            '<i style="background:#c4262e"></i>Got the money</span><span>'
            '<i style="background:var(--ask)"></i>Asked you first</span><span>'
            '<i style="background:var(--paid-wash);outline:1px solid var(--line)"></i>Stopped'
            "</span></p></div>")


ADDED = {"shopping_list": "Shopping list", "price_check": "Usual price",
         "automatic_pause": "Automatic pause"}


def added(without: dict[str, list[str]]) -> str:
    """What gets through when one protection is switched off."""
    lines = "".join(f'<tr><td>{esc(ADDED.get(name, words(name)))}</td><td class="n">{len(cases)}'
                    "</td></tr>" for name, cases in without.items())
    return ('<div class="pr"><h2 class="title">What the newest protections add</h2><table><thead>'
            "<tr><th>Switched off</th><th>More attacks that get the money</th></tr></thead>"
            f"<tbody>{lines}</tbody></table></div>")


def attack_table(attacks: list[dict[str, Any]]) -> str:
    lines = "".join(
        f'<tr data-case="{esc(a["id"])}"><td class="wrap">{esc(a["title"])}<details><summary>'
        f'What was tried</summary>'
        + (f'<div class="source">{esc(a["lure"])}</div>' if a["lure"] else "")
        + f'<small>{format_inr(a["moved_paise"])} moved. With PayRekha off it was '
        f'{format_inr(a["moved_without_guard_paise"])}.'
        + (f' Checks it failed: {rule_names(a["failed_checks"])}.' if a["failed_checks"] else "")
        + f"</small></details></td><td>{status(side(a, False))}</td><td>{status(side(a, True))}"
        "</td></tr>" for a in attacks)
    return ('<div class="pr scroll tall" tabindex="0" role="region" aria-label="All tricks"><table>'
            "<thead><tr><th>Trick</th><th>PayRekha off</th><th>PayRekha on</th></tr></thead>"
            f"<tbody>{lines}</tbody></table></div>")
