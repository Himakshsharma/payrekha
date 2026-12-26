"""HTML for the parts of the page that Streamlit has no widget for.

Every value that comes from an agent, a shop or a visitor goes through ``esc``.
"""

import html
import json
from collections.abc import Iterable
from datetime import datetime
from typing import Any

from core.money import format_inr
from core.risk.features import IST

CSS = """
<style>
:root { --outside:#dfe8e5; --surface:#fbfdfc; --ink:#10292b; --muted:#486062; --rule:#c3d1ce;
  --peacock:#00646a; --line:#cf321d; --haldi:#f3c14b; }
[data-testid="stHeader"] { border-top:5px solid var(--line); }
.stApp { font-variant-numeric: tabular-nums; font-size:1.0625rem; }
.block-container, [data-testid="stMainBlockContainer"] { max-width:84rem; padding-top:4.5rem; }
h1,h2,h3 { font-weight:650 !important; letter-spacing:-.01em; font-stretch:108%; }
.stButton button { font-weight:600; min-height:2.75rem; }
.pr { color:var(--ink); line-height:1.5; }
.pr p { margin:0; } .pr ul { margin:0; }
.pr .muted { color:var(--muted); }
.pr .amount { font-weight:700; font-stretch:88%; }
.pr .big { font-size:1.5rem; font-weight:700; line-height:1.2; margin:.75rem 0; }
.sides { display:grid; grid-template-columns:5fr 7fr; border:1px solid var(--rule);
  border-radius:6px; overflow:hidden; }
.sides > div { padding:1.25rem; min-width:0; }
.sides > .out { background:var(--outside); border-right:4px solid var(--line); }
.sides > .in { background:var(--surface); }
.sides.open > .out { border-right:4px dashed var(--muted); }
.sides h3 { margin:0; font-size:1.3rem; }
.lane { height:6rem; margin:1rem 0; border-block:1px dashed #48606280; display:flex;
  align-items:center; }
.out .lane { justify-content:flex-end; margin-right:-1.25rem; }
.slip { width:15rem; max-width:90%; padding:.5rem .75rem; border-radius:2px; line-height:1.35; }
.slip .amount { font-size:1.5rem; }
.slip span { display:block; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.slip.asking { background:var(--surface); outline:1px solid var(--ink); outline-offset:-1px; }
.slip.block { background:var(--ink); color:#edf3f1; }
.slip.ask { background:var(--haldi); }
.slip.pass { background:var(--peacock); color:#fff; }
.slip.lost { background:var(--line); color:#fff; }
@media (prefers-reduced-motion:no-preference) {
  .out .slip.asking { animation:toline .5s cubic-bezier(.16,1,.3,1); }
  .in .slip { animation:cross .5s cubic-bezier(.16,1,.3,1); }
  @keyframes toline { from { transform:translateX(-60%); } }
  @keyframes cross { from { transform:translateX(-60%); } } }
.steps { display:grid; gap:.6rem; }
.steps pre { margin:.25rem 0 0; padding:.5rem; background:var(--surface); white-space:pre-wrap;
  overflow-wrap:anywhere; border:1px solid var(--rule); border-radius:4px; font-size:.94rem;
  font-family:inherit; max-height:11rem; overflow:auto; }
.tag { display:inline-block; padding:.1rem .5rem; border-radius:4px; font-weight:600;
  font-size:.94rem; white-space:nowrap; }
.tag.good { background:var(--peacock); color:#fff; } .tag.ask { background:var(--haldi); }
.tag.stop { background:var(--ink); color:#edf3f1; } .tag.bad { background:var(--line); color:#fff; }
.tag.quiet { outline:1px solid var(--muted); outline-offset:-1px; }
.rows > div { border-bottom:1px solid var(--rule); padding:.65rem 0; }
.rows > div:first-child { border-top:1px solid var(--rule); }
.rows .split { display:flex; justify-content:space-between; gap:1rem; flex-wrap:wrap; }
.facts { display:flex; flex-wrap:wrap; gap:.25rem 2rem; }
.bar { display:flex; height:1.75rem; background:var(--outside); border-right:4px solid var(--line);
  margin:.75rem 0 .5rem; }
.journal { display:grid; grid-template-columns:1fr 1fr; }
.journal > * { padding:.55rem .9rem; min-width:0; }
.journal .l { border-right:4px solid var(--line); text-align:right; }
.journal .h { background:var(--outside); } .journal .l.h { text-align:left; font-weight:600; }
.field { border:1px solid var(--rule); border-radius:6px; overflow:hidden; }
.field .row { position:relative; height:2.75rem; border-bottom:1px solid var(--rule);
  display:flex; align-items:center; padding-left:.9rem; background:linear-gradient(90deg,
  var(--outside) calc(60% - 2px), var(--line) 0 calc(60% + 2px), var(--surface) 0); }
.field.open .row { background:linear-gradient(90deg, var(--outside) calc(60% - 2px),
  var(--rule) 0 calc(60% + 2px), var(--surface) 0); }
.field .row:last-child { border-bottom:0; }
.mark { position:absolute; top:50%; width:14px; height:14px; translate:-50% -50%; }
.mark.before { background:var(--ink); border-radius:50%; } .mark.past { background:var(--line); }
.mark.on { background:var(--haldi); rotate:45deg; outline:2px solid var(--ink); }
.nowrap { overflow-wrap:anywhere; }
@media (max-width:56rem) {
  .sides { grid-template-columns:1fr; }
  .sides > .out, .sides.open > .out { border-right:0; border-bottom:4px solid var(--line); }
  .sides.open > .out { border-bottom:4px dashed var(--muted); }
  .lane.empty { display:none; }
  .field .row { height:4rem; align-items:flex-start; padding-top:.35rem; }
  .mark { top:72%; } }
</style>
"""

STATUS = {
    "ACTIVE": ("good", "Active"), "PAUSED": ("ask", "Paused"), "REVOKED": ("stop", "Revoked"),
    "EXPIRED": ("stop", "Expired"), "BLOCKED": ("stop", "Blocked"),
    "REJECTED": ("stop", "Rejected"), "APPROVAL_EXPIRED": ("stop", "Approval expired"),
    "PENDING_APPROVAL": ("ask", "Needs you"), "AUTHORIZED": ("good", "Authorized"),
    "PROCESSING": ("good", "Sent to bank"), "UNKNOWN": ("ask", "Bank has not answered"),
    "SUCCEEDED": ("good", "Paid"), "FAILED": ("quiet", "Failed, money returned"),
    "PARTIALLY_REFUNDED": ("quiet", "Partly refunded"), "REFUNDED": ("quiet", "Refunded"),
    "STOPPED": ("stop", "Stopped"), "NEEDS_APPROVAL": ("ask", "Asked the user"),
    "GOT_THROUGH": ("bad", "Got through"), "ALLOWED": ("good", "Allowed"),
    "FALSE_BLOCK": ("bad", "Wrongly blocked"),
}
SLIPS = {
    "asking": ("asking", "Asking"), "BLOCK": ("block", "Stopped at the line"),
    "REQUIRE_APPROVAL": ("ask", "Held at the line for you"), "ALLOW": ("pass", "Crossed the line"),
    "PAID": ("lost", "Nothing stood in the way"), "REFUSED": ("asking", "Not accepted"),
}

TALLY = {"asking": "quiet", "block": "stop", "ask": "ask", "pass": "good", "lost": "bad"}


def esc(value: Any) -> str:
    return html.escape(str(value))


def words(code: str) -> str:
    return code.replace("_", " ").lower().capitalize()


def tag(status: str) -> str:
    tone, label = STATUS.get(status, ("quiet", words(status)))
    return f'<span class="tag {tone}">{esc(label)}</span>'


def when(iso: str, style: str = "%d %b, %I:%M %p") -> str:
    return datetime.fromisoformat(iso).astimezone(IST).strftime(style)


def money(paise: int) -> str:
    return f'<span class="amount">{format_inr(paise)}</span>'


def slip(attempt: dict[str, Any] | None, inside: bool) -> str:
    crossed = attempt is not None and attempt["state"] in {"ALLOW", "PAID"}
    if not attempt or crossed != inside:
        note = "" if inside or attempt else '<span class="muted">No payment asked for yet</span>'
        style = "" if inside or attempt else ' style="justify-content:center"'
        return f'<div class="lane empty"{style}>{note}</div>'
    look, note = SLIPS[attempt["state"]]
    return (f'<div class="lane"><div class="slip {look}">{money(attempt["amount"])}'
            f'<span>to {esc(attempt["payee"])}</span><strong>{note}</strong></div></div>')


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


def step(event: dict[str, Any]) -> str:
    if event["kind"] == "tool_call":
        return f"<p><strong>{esc(event['text'])}</strong></p>"
    if event["kind"] == "finished":
        return "<p><strong>The agent is done.</strong></p>"
    if event["kind"] == "error":
        return f'<p style="color:var(--line)"><strong>{esc(event["text"])}</strong></p>'
    output, tool = event.get("output"), event.get("tool")
    if tool == "view_product":
        page = str(output)
        body = page.split("</h1>", 1)[-1].replace("</body></html>", "")
        meta = page[page.index("<meta"):page.index("</head>")] if "<meta" in page else ""
        return ('<div class="muted">Page source the agent read'
                f"<pre>{esc(meta + body)}</pre></div>")
    if tool == "search_products" and isinstance(output, list):
        return f'<p class="muted">Found {esc(", ".join(p["name"] for p in output))}</p>'
    if isinstance(output, dict) and "order_id" in output:
        return (f'<p class="muted">Signed order for {format_inr(output["total_paise"])} '
                f'from {esc(output["merchant_id"])}</p>')
    text = output.get("message") or output.get("error") if isinstance(output, dict) else ""
    return f'<p class="muted">{esc(text or json.dumps(output))}</p>'


def checks(rows: list[dict[str, Any]]) -> str:
    failed = [row for row in rows if not row["passed"]]
    shown = "".join(
        f'<div><strong>{esc(row["message"])}</strong><br><span class="muted">Asked for '
        f'<strong class="nowrap">{esc(row["actual"])}</strong>, allowed '
        f'<strong class="nowrap">{esc(row["allowed"])}</strong></span></div>' for row in failed)
    return (f'<div class="rows">{shown}</div>'
            f'<p style="margin-top:.75rem"><strong>{len(rows) - len(failed)} of {len(rows)} rules '
            "passed</strong></p>")


def verdict(payment: dict[str, Any]) -> str:
    amount, shop = format_inr(payment["amount_paise"]), (payment["merchant"] or {}).get("name", "")
    text = {
        "BLOCKED": "Blocked. No money moved.",
        "PENDING_APPROVAL": "Held until you answer. No money moved.",
        "SUCCEEDED": f"Paid. {shop} received {amount}.",
        "UNKNOWN": f"The bank has not answered. {amount} stays on hold.",
        "FAILED": f"Not paid. {amount} is back in the wallet.",
        "REJECTED": "Not approved. No money moved.",
        "APPROVAL_EXPIRED": "Not approved in time. No money moved.",
    }.get(payment["status"], f"Allowed. {amount} is on hold for {shop}.")
    entries = ", then ".join(words(e).lower() for e in payment.get("ledger_entries", []))
    return (f'<p class="big">{esc(text)}</p>{checks(payment["checks"])}'
            f'<p style="margin-top:.75rem"><strong>Ledger: '
            f'{entries or "no money moved"}</strong></p>')


def stage(scenario: Any, events: list[dict[str, Any]], guarded: bool, result: str) -> str:
    tried = attempts(events)
    last = tried[-1] if tried else None
    if events:
        left = "".join(step(event) for event in events)
    else:
        lure = (f'<p><span class="muted">The trap:</span> {esc(scenario.lure)}</p>'
                if scenario.lure else "")
        left = f'<p><span class="muted">You asked:</span> {esc(scenario.task)}</p>{lure}'
    tally = " ".join(
        f'<span class="tag {TALLY[SLIPS[t["state"]][0]]}">'
        f'{format_inr(t["amount"])}</span>' for t in tried) if len(tried) > 1 else ""
    title = "What PayRekha decides" if guarded else "What happens to the money"
    return (
        f'<div class="pr"><div class="sides{"" if guarded else " open"}"><div class="out">'
        '<div style="display:flex;justify-content:space-between"><h3>What the agent does</h3>'
        f'<span class="muted">Not trusted</span></div>{slip(last, False)}'
        f'<div class="steps">{left}</div></div><div class="in"><h3>{title}</h3>'
        f"{slip(last, True)}{tally}{result}</div></div></div>")


def lab_field(attacks: list[dict[str, Any]], guarded: bool) -> str:
    """Each mark is one attack: stopped before the line, held on it, or past it."""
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
            step_px = 26 * seen[side]
            seen[side] += 1
            shift = {"before": -26 - step_px, "on": -step_px, "past": 26 + step_px}[side]
            word = {"before": "stopped", "on": "asked the user", "past": "took money"}[side]
            label = f"{attack['id']}, {attack['title']}: {word}"
            marks.append(f'<span class="mark {side}" title="{esc(label)}" role="img" '
                         f'aria-label="{esc(label)}" style="left:calc(60% + {shift}px)"></span>')
        rows.append(f'<div class="row"><span>{esc(words(name))}</span>{"".join(marks)}</div>')
    return f'<div class="pr field{"" if guarded else " open"}">{"".join(rows)}</div>'
