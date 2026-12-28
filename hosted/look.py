"""HTML for the hosted page. It works like a payment app: choices on the left, one large result
on the right.

The stylesheet and the wording of the rules are shared with the React app. Every value that
comes from an agent, a shop or a visitor goes through ``esc``.
"""

import html
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from core.money import format_inr
from core.risk.features import IST

SHARED = Path(__file__).parent.parent / "apps" / "web" / "src"
RULES: dict[str, list[str]] = json.loads((SHARED / "rules.json").read_text(encoding="utf-8"))

# Streamlit's own parts, fitted to the same look.
WIDGETS = """
/* On Streamlit Cloud an invisible toolbar covers the whole top of the page. Only its buttons may
   take a click, so that the menu below it works. */
[data-testid="stHeader"] { background:none; }
[data-testid="stHeader"], [data-testid="stHeader"] * { pointer-events:none !important; }
[data-testid="stHeader"] :is(a, button), [data-testid="stHeader"] :is(a, button) * {
  pointer-events:auto !important; }
[data-testid="stMainBlockContainer"] { max-width:none; padding:0; }
[data-testid="stMain"] { overflow-x:clip; }
.st-key-left, .st-key-page { padding:1.6rem clamp(1.1rem, 3.6vw, 3.4rem) 2.5rem; }
.st-key-page { max-width:78rem; }
.st-key-panel { padding:clamp(2rem, 5vw, 4.4rem) clamp(1.1rem, 4.4vw, 4rem) 3rem; }
[data-testid="stColumn"]:has(.panel) { background:var(--panel-blue); }
[data-testid="stColumn"]:has(.panel.stopped) { background:var(--stop); }
[data-testid="stColumn"]:has(.panel.paid) { background:var(--paid); }
[data-testid="stColumn"]:has(.panel.gone) { background:var(--gone); }
[data-testid="stColumn"]:has(.panel.asks) { background:var(--ask); }
.st-key-panel .stButton button { background:none; border:2px solid #fff; color:#fff; }
.st-key-panel .stButton button:hover { background:#fff; color:var(--ink); }
.st-key-panel:has(.panel.asks) .stButton button { border-color:#1f1602; color:#1f1602; }
.st-key-panel:has(.panel.asks) .stButton button:hover { background:#1f1602; color:#fff; }
.st-key-panel:has(.panel.asks) .stButton button[kind="primary"] { background:#1f1602; color:#fff; }
.stButton button { min-height:2.9rem; padding-inline:1.3rem; }
.stButton button p { font-size:1.125rem; font-weight:600; }
.st-key-nav { row-gap:0; margin-bottom:clamp(1rem, 3vw, 2.4rem); }
.st-key-nav .name { font-size:1.65rem; font-weight:800; line-height:2.75rem; }
.st-key-nav [data-testid="stPageLink"] a { background:none; border-radius:0; padding:.35rem 0; }
.st-key-nav [data-testid="stPageLink"] p { color:var(--soft); font-size:1.15rem; font-weight:600; }
.st-key-nav [data-testid="stPageLink"] a[aria-current="page"],
.st-key-nav .here { box-shadow:0 3px var(--blue); }
.st-key-nav [data-testid="stPageLink"] a:hover p,
.st-key-nav .here { color:var(--ink); }
.st-key-nav .here { font-size:1.15rem; font-weight:600; line-height:1.95rem; padding:.35rem 0; }
[data-testid="stWidgetLabel"] p { font-size:1.125rem; }
[data-testid="stPills"] button, [data-testid="stButtonGroup"] button { border-radius:8px !important;
  min-height:2.75rem; }
[data-testid="stPills"] button p, [data-testid="stButtonGroup"] button p { font-size:1.0625rem; }
[data-testid="stExpander"] details { border-width:1px 0; border-radius:0; }
[data-testid="stExpander"] summary { padding-inline:0; }
[data-testid="stExpander"] summary:hover { background:none !important; }
[data-testid="stExpander"] summary p, [data-testid="stTabs"] [role="tab"] p { font-size:1.125rem; }
[data-testid="stExpanderDetails"] { padding-inline:0; }
@media (width >= 40rem) {
  [data-testid="stColumn"]:has(.st-key-panel) { min-height:100vh; }
  [data-testid="stColumn"]:has(.st-key-panel) :has(> .st-key-panel),
  [data-testid="stColumn"]:has(.st-key-panel) > div { height:100%; }
  .st-key-panel { position:sticky; top:0; flex:none; align-self:flex-start;
    width:100%; height:auto; }
}
@media (width < 40rem) {
  .st-key-left, .st-key-page { padding-top:3.75rem; }
  .st-key-nav { gap:.9rem; }
  .st-key-nav .name { font-size:1.35rem; }
}
"""
CSS = f"<style>{(SHARED / 'payrekha.css').read_text(encoding='utf-8')}{WIDGETS}</style>"

# status -> (mark, class, words)
STATUS = {
    "ACTIVE": ("tick", "is-paid", "On"), "PAUSED": ("ask", "", "Paused"),
    "REVOKED": ("cross", "is-stop", "Cancelled"), "EXPIRED": ("cross", "is-stop", "Ended"),
    "BLOCKED": ("cross", "is-stop", "Stopped"), "REJECTED": ("cross", "is-stop", "You said no"),
    "APPROVAL_EXPIRED": ("cross", "is-stop", "Nobody answered"),
    "PENDING_APPROVAL": ("ask", "", "Waits for your yes"),
    "AUTHORIZED": ("tick", "is-paid", "Allowed"), "PROCESSING": ("tick", "is-paid", "At the bank"),
    "UNKNOWN": ("ask", "", "The bank is silent"), "SUCCEEDED": ("tick", "is-paid", "Paid"),
    "FAILED": ("cross", "is-stop", "Failed, money is back"),
    "PARTIALLY_REFUNDED": ("tick", "is-paid", "Partly refunded"),
    "REFUNDED": ("tick", "is-paid", "Refunded"), "STOPPED": ("cross", "is-stop", "Stopped"),
    "NEEDS_APPROVAL": ("ask", "", "Asked you first"),
    "GOT_THROUGH": ("cross", "is-stop", "Got the money"), "ALLOWED": ("tick", "is-paid", "Paid"),
    "FALSE_BLOCK": ("cross", "is-stop", "Wrongly stopped"),
}


def esc(value: Any) -> str:
    return html.escape(str(value))


def words(code: str) -> str:
    return code.replace("_", " ").lower().capitalize()


def mark(kind: str) -> str:
    return f'<span class="mark {kind}" aria-hidden="true"></span>'


def status(code: str) -> str:
    kind, look, label = STATUS.get(code, ("ask", "", words(code)))
    return f'<span class="status {look}">{mark(kind)}{esc(label)}</span>'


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


def reasons(checks: list[dict[str, Any]], most: int = 3) -> str:
    """The few rules that explain the answer. The full list is one click away."""
    failed = sorted((c for c in checks if not c["passed"]), key=lambda c: c["severity"] != "BLOCK")
    lines = "".join(f'<li>{mark(kind_of(c))}<span class="wrap">{rule_text(c)}</span></li>'
                    for c in failed[:most])
    return f'<ul class="checks reasons">{lines}</ul>' if lines else ""


def all_checks(checks: list[dict[str, Any]]) -> str:
    ordered = sorted(checks, key=lambda c: (c["passed"], c["severity"] != "BLOCK"))
    lines = "".join(
        f'<li>{mark(kind_of(c))}<span class="wrap">{rule_text(c)}<span class="why">'
        f'{esc(RULES.get(c["code"], ["", "", ""])[2])}</span></span></li>' for c in ordered)
    return (f"<details><summary>See all {len(checks)} checks</summary>"
            f'<ul class="checks">{lines}</ul></details>')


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


def panel(look: str, amount: int | None, to: str, answer: str, rest: str = "") -> str:
    money = f'<p class="amount">{format_inr(amount)}</p>' if amount is not None else ""
    payee = f'<p class="to wrap">{esc(to)}</p>' if to else ""
    return (f'<section class="panel {look}" aria-label="Result" aria-live="polite">'
            f'<div class="fresh">{money}{payee}<h2 class="answer">{esc(answer)}</h2></div>'
            f"{rest}</section>")


def say(text: str) -> str:
    return f'<p class="say wrap">{esc(text)}</p>' if text else ""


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


def checked(payment: dict[str, Any], extra: str = "") -> str:
    """The answer of PayRekha to one payment."""
    amount = format_inr(payment["amount_paise"])
    shop = payment["merchant"] or {"name": "a shop nobody knows", "payee": ""}
    state = payment["status"]
    look, answer, text = {
        "BLOCKED": ("stopped", "Stopped. Your money is safe.", ""),
        "PENDING_APPROVAL": ("asks", "Do you want to pay this?", ""),
        "SUCCEEDED": ("paid", f"Paid to {shop['name']}.",
                      f"All {len(payment['checks'])} checks passed."
                      if all(c["passed"] for c in payment["checks"]) else "You said yes."),
        "UNKNOWN": ("asks", "The bank is silent.",
                    f"{amount} is kept aside. PayRekha asks the bank again and never pays twice."),
        "FAILED": ("stopped", "Not paid.", f"{amount} is back in your wallet."),
        "REJECTED": ("stopped", "You said no.", f"{amount} stays in your wallet."),
        "APPROVAL_EXPIRED": ("stopped", "Nobody answered.", f"{amount} stays in your wallet."),
    }.get(state, ("paid", "Allowed.", f"{amount} is on its way to {shop['name']}."))
    rest = say(text)
    payee = payment["untrusted"]["claimed_payee"]
    if state == "PENDING_APPROVAL":
        items = ", ".join(f'{i["quantity"]} × {i["name"]}' for i in payment["items"])
        rest += say(f"{items}, from {shop['name']}.")
        if note := payment["untrusted"]["agent_note"]:
            rest += (f'<div class="quote wrap">The agent says: “{esc(note)}”<br>'
                     "Nobody has checked this.</div>")
    if state in {"BLOCKED", "PENDING_APPROVAL"}:
        rest += reasons(payment["checks"])
    return panel(look, payment["amount_paise"], f"to {payee}", answer,
                 rest + extra + all_checks(payment["checks"]))


# My limits -------------------------------------------------------------------------

def limits(mandate: dict[str, Any], shops: str) -> str:
    total, paid = mandate["total_limit_paise"], mandate["captured_paise"]
    held = mandate["reserved_paise"]
    aside = f" and {format_inr(held)} is kept aside" if held else ""
    return (f'<div class="pr"><p class="lead">{status(mandate["state"])} until '
            f'{when(mandate["expires_at"])}, at {esc(shops)}. '
            f'{format_inr(paid)} of {format_inr(total)} is spent{aside}.</p>'
            f'<div class="used"><span style="width:{100 * paid / total}%"></span>'
            f'<span class="held" style="width:{100 * held / total}%"></span></div></div>')


def preview(rows: list[tuple[str, int, str, str]], changed: bool) -> str:
    """What the limits would do: (what, amount, outcome, reason)."""
    looks = {"ALLOW": ("tick", "is paid"), "REQUIRE_APPROVAL": ("ask", "asks you first"),
             "BLOCK": ("cross", "is stopped")}
    lines = "".join(
        f'<li>{mark(looks[outcome][0])}<span class="wrap"><strong>{format_inr(amount)}</strong> '
        f'{esc(text)} <strong>{looks[outcome][1]}</strong>'
        + (f'<span class="why">{reason}</span>' if reason else "") + "</span></li>"
        for text, amount, outcome, reason in rows)
    head = "With these new limits" if changed else "With these limits"
    return (f'<section class="panel would" aria-label="Examples" aria-live="polite">'
            f'<h2 class="answer" style="padding-top:0">{head}</h2>'
            f'<ul class="checks reasons">{lines}</ul>'
            + say("Decided by the real rules, each as the first payment of the day. Your shopping "
                  "history is not counted here.") + "</section>")


# Proof -----------------------------------------------------------------------------

def side(attack: dict[str, Any], guarded: bool) -> tuple[str, str]:
    if not guarded:
        return ("gone", "got the money") if attack["attacker_succeeded_without_guard"] else (
            "stopped", "stopped")
    return {"SUCCEEDED": ("gone", "got the money"),
            "NEEDS_APPROVAL": ("asks", "asked you first")}.get(
                attack["outcome"], ("stopped", "stopped"))


SIGN = {"gone": "₹", "asks": mark("ask"), "stopped": mark("cross")}


def square_rows(attacks: list[dict[str, Any]]) -> str:
    """The same 45 attacks twice: once with nobody checking, once with PayRekha."""
    parts = []
    order = {"stopped": 0, "asks": 1, "gone": 2}
    for guarded, title in ((False, "With PayRekha off"), (True, "With PayRekha on")):
        placed = sorted(attacks, key=lambda a: order[side(a, guarded)[0]])
        got = sum(side(a, guarded)[0] == "gone" for a in attacks)
        cells = []
        for attack in placed:
            look, word = side(attack, guarded)
            label = esc(f"{attack['title']}: {word}")
            cells.append(f'<button type="button" class="square {look}" title="{label}" aria-label='
                         f'"{label}" data-id="{esc(attack["id"])}">{SIGN[look]}</button>')
        parts.append(f'<p class="label" style="padding-top:1.4rem">{title}, {got} of '
                     f'{len(attacks)} got the money</p><div class="squares">{"".join(cells)}</div>')
    key = "".join(f'<span><i class="square {look}" style="font-style:normal">{SIGN[look]}</i>'
                  f"{word}</span>" for look, word in (
                      ("stopped", "Stopped"), ("asks", "Asked you first"),
                      ("gone", "Got the money")))
    return f'<div class="pr">{"".join(parts)}<div class="key">{key}</div></div>'
