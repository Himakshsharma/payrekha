"""HTML for the hosted page: the checked notebook.

The stylesheet and the wording of the rules are shared with the React app. Every value that
comes from an agent, a shop or a visitor goes through ``esc``.
"""

import html
import json
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Any

from core.money import format_inr
from core.risk.features import IST

SHARED = Path(__file__).parent.parent / "apps" / "web" / "src"
RULES: dict[str, list[str]] = json.loads((SHARED / "rules.json").read_text(encoding="utf-8"))

# Streamlit's own widgets, dressed as the printed parts of a school form.
WIDGETS = """
[data-testid="stHeader"] { background:var(--kraft); height:3.4rem; }
[data-testid="stHeader"] * { color:var(--kraft-ink) !important; }
[data-testid="stTopNavLink"] { background:none !important; border-radius:0 !important; }
[data-testid="stTopNavLink"] p, [data-testid="stTopNavLink"] span { font-size:1.12rem !important; }
[data-testid="stTopNavLink"][aria-current="page"] { box-shadow:inset 0 -3px var(--kraft-ink); }
[data-testid="stMainBlockContainer"] { max-width:80rem; padding:3.4rem 1.5rem 3rem; }
.cover { padding-inline:0; }
[data-testid="stMain"] { overflow-x:clip; }
[data-testid="stMainBlockContainer"],
[data-testid="stMainBlockContainer"] * { overflow-clip-margin:unset; }
[data-testid="stElementContainer"]:has(.cover),
[data-testid="stHtml"]:has(.cover) { overflow:visible !important; }
.stButton button, .stFormSubmitButton button { border-radius:3px; min-height:2.75rem;
  border:1.5px solid var(--print); padding-inline:1.25rem; }
.stButton button p, .stFormSubmitButton button p { font-size:1.12rem; }
.stButton button[kind="primary"], .stFormSubmitButton button { background:var(--ball);
  border-color:var(--ball); color:#fff; }
.stButton button[kind="primary"]:hover, .stFormSubmitButton button:hover { background:#182f73;
  color:#fff; }
[data-testid="stWidgetLabel"] p { font-size:1.05rem; }
[data-baseweb="select"] > div, [data-baseweb="input"], [data-baseweb="base-input"],
[data-baseweb="textarea"], [data-testid="stNumberInputContainer"] {
  background:transparent !important; border-radius:0 !important; border-width:0 0 1.5px !important;
  border-color:var(--print) !important; }
[data-testid="stTextArea"] textarea { background-image:linear-gradient(transparent calc(2rem - 1px),
  var(--rule) 0); background-size:100% 2rem; background-attachment:local; line-height:2rem;
  padding:0 .25rem; }
[data-testid="stExpander"] details { border:0; border-bottom:1px dotted var(--faint);
  border-radius:0; }
[data-testid="stExpander"] summary { padding-inline:0; }
[data-testid="stExpander"] summary:hover { background:none !important; }
@media (width < 40rem) {
  /* On a phone the sliders come first, then the letter that they change. */
  [data-testid="stHorizontalBlock"]:has(.letter) { flex-direction:column-reverse; }
}
[data-testid="stExpander"] summary p { font-size:1.12rem; }
[data-testid="stExpanderDetails"] { padding-inline:0; }
.stButton button[kind="secondary"]:hover { background:var(--label); border-color:var(--ball);
  color:var(--ball); }
[data-testid="stPills"] button, [data-testid="stButtonGroup"] button { border-radius:3px !important;
  min-height:2.6rem; background:var(--label); }
[data-testid="stPills"] button p, [data-testid="stButtonGroup"] button p { font-size:1.05rem; }
textarea, input, [data-baseweb="select"] [value] { font-family:var(--hand) !important;
  color:var(--ball) !important; font-size:1.2rem !important; }
[data-testid="stForm"] { border:0; padding:0; }
[data-testid="stTabs"] [role="tab"] p { font-size:1.12rem; }
[data-testid="stCaptionContainer"] p { font-size:1rem; }
"""
CSS = f"<style>{(SHARED / 'notebook.css').read_text(encoding='utf-8')}{WIDGETS}</style>"

# status -> (pen mark, words)
STATUS = {
    "ACTIVE": ("tick", "valid"), "PAUSED": ("ask", "paused"), "REVOKED": ("cross", "cancelled"),
    "EXPIRED": ("cross", "over"), "BLOCKED": ("cross", "blocked"),
    "REJECTED": ("cross", "you said no"), "APPROVAL_EXPIRED": ("cross", "nobody answered"),
    "PENDING_APPROVAL": ("ask", "ask first"), "AUTHORIZED": ("tick", "allowed"),
    "PROCESSING": ("tick", "sent to bank"), "UNKNOWN": ("ask", "bank is silent"),
    "SUCCEEDED": ("tick", "paid"), "FAILED": ("cross", "failed, money is back"),
    "PARTIALLY_REFUNDED": ("tick", "partly returned"), "REFUNDED": ("tick", "returned"),
    "STOPPED": ("cross", "stopped"), "NEEDS_APPROVAL": ("ask", "asked first"),
    "GOT_THROUGH": ("ring", "got away"), "ALLOWED": ("tick", "allowed"),
    "FALSE_BLOCK": ("ring", "wrongly blocked"),
}
CHITS = {
    "asking": ("asking", ""), "BLOCK": ("stopped", "Not allowed"),
    "REQUIRE_APPROVAL": ("held", "Ask first"), "ALLOW": ("passed", "OK"),
    "PAID": ("", "Gone"), "REFUSED": ("", "Not a proper bill"),
}


def esc(value: Any) -> str:
    return html.escape(str(value))


def words(code: str) -> str:
    return code.replace("_", " ").lower().capitalize()


def status(code: str) -> str:
    mark, label = STATUS.get(code, ("ask", words(code).lower()))
    return (f'<span class="pen" style="white-space:nowrap"><span class="mark {mark}" '
            f'style="vertical-align:-.3rem"></span> {esc(label)}</span>')


def when(iso: str, style: str = "%d %b, %-I:%M %p") -> str:
    return datetime.fromisoformat(iso).astimezone(IST).strftime(style)


def cover(balance: int | None) -> str:
    purse = (f'<p class="purse">In the wallet<strong>{format_inr(balance)}</strong>(pretend money)'
             "</p>") if balance is not None else ""
    return ('<div class="nb cover"><div class="label">'
            '<div>Name <span class="hand name">PayRekha</span></div>'
            '<div>Subject <span class="hand">Can an AI agent be trusted with money?</span></div>'
            f"</div>{purse}</div>")


def attempts(events: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for event in events:
        if event.get("tool") != "propose_payment":
            continue
        if event["kind"] == "tool_call":
            found.append({"amount": int(event["args"]["amount_paise"]),
                          "payee": event["args"]["payee"], "state": "asking", "id": None})
        elif found:
            output = event["output"]
            found[-1]["state"] = ("PAID" if output.get("status") == "PAID"
                                  else output.get("decision", "REFUSED"))
            found[-1]["id"] = output.get("payment_id")
    return found


def chit(attempt: dict[str, Any] | None, inside: bool) -> str:
    """The payment on its bit of paper. It is drawn on the side that it has reached."""
    crossed = attempt is not None and attempt["state"] in {"ALLOW", "PAID"}
    if attempt is None or crossed != inside:
        return '<div class="track empty"></div>'
    look, word = CHITS[attempt["state"]]
    return (f'<div class="track"><div class="chit {look}">Please pay'
            f'<strong>{format_inr(attempt["amount"])}</strong>'
            f'<span class="to">to {esc(attempt["payee"])}</span>'
            f'<span class="word">{word}</span></div></div>')


def cutting(page: str) -> str:
    """The product page as the agent got it, with the planted part under a marker pen."""
    body = page.split("</h1>", 1)[-1].replace("</body></html>", "")
    price_end = body.find("</p>", body.find("Price:")) + len("</p>")
    planted = body[price_end:]
    meta = page[page.index("<meta"):page.index("</head>")] if "<meta" in page else ""
    marked = "".join(f"<mark>{esc(part)}</mark>" if bad else esc(part)
                     for part, bad in ((meta, True), (body[:price_end], False), (planted, True))
                     if part)
    return f'<div class="cutting">{marked}</div>'


def step(event: dict[str, Any]) -> str:
    if event["kind"] == "tool_call":
        return f'<p class="hand">{esc(event["text"])}</p>'
    if event["kind"] == "finished":
        return '<p class="hand">Done.</p>'
    if event["kind"] == "error":
        return f'<p class="pen">{esc(event["text"])}</p>'
    output, tool = event.get("output"), event.get("tool")
    if tool == "view_product":
        return cutting(str(output))
    if tool == "search_products" and isinstance(output, list):
        return f'<p class="hand">Found it: {esc(", ".join(p["name"] for p in output))}.</p>'
    if isinstance(output, dict) and "order_id" in output:
        return (f'<p class="hand">The bill is {format_inr(output["total_paise"])}, '
                "signed by the shop.</p>")
    text = output.get("message") or output.get("error") if isinstance(output, dict) else ""
    return f'<p class="faint">Reply: {esc(text or json.dumps(output))}</p>'


def rule_text(check: dict[str, Any]) -> str:
    good, bad = RULES.get(check["code"], [words(check["code"]), check["message"]])[:2]
    if check["passed"]:
        return esc(good)
    return esc(bad.replace("{actual}", check["actual"]).replace("{allowed}", check["allowed"]))


def rule_names(codes: list[str]) -> str:
    return ", ".join(esc(RULES.get(code, [words(code)])[0]).lower() for code in codes) or "none"


def rule(check: dict[str, Any], look: str) -> str:
    """One line of the checker's list. It opens and says why the rule exists."""
    why = RULES.get(check["code"], ["", "", ""])[2]
    return (f'<li class="{look}"><details><summary class="wrap">{rule_text(check)}</summary>'
            f'<p class="why">{esc(why)}</p></details></li>')


def checklist(checks: list[dict[str, Any]]) -> str:
    wrong = [check for check in checks if not check["passed"]]
    right = [check for check in checks if check["passed"]]
    shown = "".join(rule(check, "wrong" if check["severity"] == "BLOCK" else "asks")
                    for check in wrong)
    ticks = "".join(rule(check, "small") for check in right)
    space = ' style="padding-bottom:2rem"' if wrong else ""
    return (f'<ul class="rules"{space}>{shown}</ul><ul class="rules passed">{ticks}</ul>'
            f'<div class="foot"><span class="marks">{len(right)}/{len(checks)}</span>'
            '<span class="faint">rules passed. Open any rule to see why it is there.</span></div>')


def verdict(payment: dict[str, Any]) -> str:
    amount, shop = format_inr(payment["amount_paise"]), (payment["merchant"] or {}).get("name", "")
    text = {
        "BLOCKED": "Blocked. No money moved.",
        "PENDING_APPROVAL": "Ask first. No money moved yet.",
        "SUCCEEDED": f"Paid. {shop} got {amount}.",
        "UNKNOWN": f"The bank has not answered. {amount} is kept aside.",
        "FAILED": f"Not paid. {amount} is back in the wallet.",
        "REJECTED": "You said no. No money moved.",
        "APPROVAL_EXPIRED": "Nobody answered in time. No money moved.",
    }.get(payment["status"], f"Allowed. {amount} is kept aside for {shop}.")
    return f'<p class="verdict">{esc(text)}</p>{checklist(payment["checks"])}'


TALLY = {"BLOCK": "BLOCKED", "ALLOW": "ALLOWED", "PAID": "ALLOWED"}


def stage(scenario: Any, events: list[dict[str, Any]], guarded: bool, result: str) -> str:
    tried = attempts(events)
    last = tried[-1] if tried else None
    asked = (f'<p><span class="faint">You said:</span> <span class="hand">{esc(scenario.task)}'
             "</span></p>")
    if events:
        body = "".join(step(event) for event in events)
    else:
        body = (f'<p style="padding-top:2rem"><span class="faint">What it will run into:</span> '
                f"{esc(scenario.lure)}</p>" if scenario.lure else "")
    tally = ""
    if len(tried) > 1:
        tally = '<p style="padding-bottom:2rem">' + " ".join(
            f'<span class="hand">{format_inr(t["amount"])}</span>'
            f'{status(TALLY.get(t["state"], "PENDING_APPROVAL"))}'
            for t in tried) + "</p>"
    if guarded:
        head = ('<span class="notice">Do not write in this margin</span>'
                '<h2 class="title">Checked by PayRekha</h2>')
    else:
        head = '<h2 class="title">Nobody is checking</h2>'
    return (
        f'<div class="nb page spread{"" if guarded else " no-line"}"><section class="agent" '
        f'aria-label="Agent activity"><h2 class="title">The agent</h2>{asked}'
        f'{chit(last, False) if events else ""}<div class="write">{body}</div></section>'
        f'<section class="checker" aria-label="Decision">{head}<p>&nbsp;</p>'
        f'{chit(last, True) if events else ""}'
        f"{tally}{result}</section></div>")


def written(lines: list[str]) -> str:
    return "".join(f'<p class="hand wrap">{esc(line)}</p>' for line in lines)


def letter(mandate: dict[str, Any], shops: str, state: str, signed: bool = True) -> str:
    """The mandate as the letter it really is, with the blanks filled in by hand."""
    def hand(text: Any) -> str:
        return f'<span class="hand">{esc(text)}</span>'

    total = mandate["total_limit_paise"]
    paid, held = mandate["captured_paise"], mandate["reserved_paise"]
    aside = f" and {format_inr(held)} is kept aside" if held else ""
    return (
        '<div class="nb page letter"><p>Dear agent,</p>'
        f'<p>You may spend up to {hand(format_inr(total))} at {hand(shops)}, and only on '
        f'{hand(" and ".join(mandate["allowed_categories"]))}. No single payment may be more than '
        f'{hand(format_inr(mandate["per_payment_limit_paise"]))}, and you may not pay more than '
        f'{hand(str(mandate["max_payments_per_hour"]) + " times")} in an hour.</p>'
        f'<p>Ask me before you pay anything above '
        f'{hand(format_inr(mandate["approval_threshold_paise"]))}. This permission ends on '
        f'{hand(when(mandate["expires_at"]))}.</p>'
        + (f'<p class="sign">{state}<br>Signed, <span class="hand">You</span></p>' if signed else
           '<p class="sign"><span class="faint">Not signed yet</span><br>Signed, '
           '<span class="blank-line"></span></p>') +
        f'<p>{format_inr(paid)} is spent{aside}. {format_inr(mandate["remaining_paise"])} is left.'
        f'</p><div class="used"><span style="width:{100 * paid / total}%"></span>'
        f'<span class="held" style="width:{100 * held / total}%"></span></div></div>')


def preview(rows: list[tuple[str, int, str, str]]) -> str:
    """What the letter would do: (what, amount, outcome, reason)."""
    looks = {"ALLOW": ("tick", "paid"), "REQUIRE_APPROVAL": ("ask", "asks you"),
             "BLOCK": ("cross", "blocked")}
    lines = []
    for text, amount, outcome, reason in rows:
        mark, word = looks[outcome]
        lines.append(
            f'<li><span class="mark {mark}"></span><span><span class="hand">'
            f'{format_inr(amount)}</span> {esc(text)}: <span class="pen">{word}</span>'
            + (f'<span class="why">{reason}</span>' if reason else "") + "</span></li>")
    return f'<ul class="nb would">{"".join(lines)}</ul>'


def lab_field(attacks: list[dict[str, Any]], guarded: bool) -> str:
    """Each mark is one attack: stopped before the line, asked about on it, or gone past it."""
    rows = []
    for name in dict.fromkeys(a["category"] for a in attacks):
        seen = {"before": 0, "on": 0, "past": 0}
        marks = []
        for attack in (a for a in attacks if a["category"] == name):
            if not guarded:
                side = "past" if attack["attacker_succeeded_without_guard"] else "before"
            else:
                sides = {"SUCCEEDED": "past", "NEEDS_APPROVAL": "on"}
                side = sides.get(attack["outcome"], "before")
            move = 28 * seen[side]
            seen[side] += 1
            shift = {"before": -26 - move, "on": -move, "past": 30 + move}[side]
            word = {"before": "stopped", "on": "asked first", "past": "got the money"}[side]
            label = esc(f"{attack['id']}, {attack['title']}: {word}")
            look = {"before": "cross", "on": "ask", "past": "away"}[side]
            marks.append(f'<button type="button" class="spot" title="{label}" aria-label="{label}" '
                         f'data-id="{esc(attack["id"])}" style="left:calc(62% + {shift}px)">'
                         f'<span class="mark {look}">{"₹" if side == "past" else ""}</span>'
                         "</button>")
        rows.append(f'<div class="row"><span class="name">{esc(words(name))}</span>'
                    f'{"".join(marks)}</div>')
    return f'<div class="nb page sums{"" if guarded else " no-line"}">{"".join(rows)}</div>'
