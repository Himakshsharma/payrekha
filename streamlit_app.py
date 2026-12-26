"""PayRekha on Streamlit: the public demo.

The page is new, but the engine is not. Payments go through the same API, policy engine,
PostgreSQL ledger, worker and mock bank as the full version. Run: streamlit run streamlit_app.py
"""

import asyncio
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import streamlit as st

from apps.agent.loop import run_agent
from apps.agent.providers import ScriptedAgent
from apps.agent.scenarios import SCENARIOS
from apps.agent.tools import Executor, GuardedExecutor, NaiveExecutor, Toolbox
from apps.mock_shop.catalogue import SHOPS
from core.ledger.service import check_invariants
from core.money import format_inr
from hosted import look
from hosted.runtime import API_PORT, BANK_PORT, SHOP_PORT, Runtime, start, url
from hosted.visitor import ApiProblem, Visitor

REPOSITORY = "https://github.com/Himakshsharma/payrekha"
RUNS_PER_VISIT = 60
FINAL = {"SUCCEEDED", "FAILED", "BLOCKED", "PENDING_APPROVAL"}
LAB_LOCK = threading.Lock()

st.set_page_config("PayRekha", "static/favicon.svg", layout="wide")
st.html(look.CSS)


@st.cache_resource(show_spinner="Starting the bank, the ledger and the shops. About 20 seconds.")
def get_runtime() -> Runtime:
    return start()


def get_visitor() -> Visitor:
    if "visitor" not in st.session_state:
        st.session_state.visitor = Visitor(get_runtime())
        st.session_state.runs = 0
    return st.session_state.visitor


# Live demo --------------------------------------------------------------------

async def drive(scenario: Any, executor: Executor, show: Any) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    agent = ScriptedAgent(scenario.sku, scenario.quantity, scenario.note)
    async with httpx.AsyncClient(base_url=url(SHOP_PORT), timeout=10) as shop:
        async for event in run_agent(agent, Toolbox(shop, executor), 0.3):
            events.append(event)
            show(events)
    return events


async def run_scenario(scenario: Any, guarded: bool, key: str, show: Any) -> list[dict[str, Any]]:
    if not guarded:
        return await drive(scenario, NaiveExecutor(), show)
    async with httpx.AsyncClient(base_url=url(API_PORT), timeout=10) as api:
        return await drive(scenario, GuardedExecutor(api, key), show)


def settled_payment(visitor: Visitor, payment_id: str, wait: float = 0) -> dict[str, Any]:
    deadline = time.monotonic() + wait
    payment = visitor.get(f"/payments/{payment_id}")
    while payment["status"] not in FINAL and time.monotonic() < deadline:
        time.sleep(0.3)
        payment = visitor.get(f"/payments/{payment_id}")
    return payment


def result_html(visitor: Visitor, run: dict[str, Any], wait: float = 0) -> str:
    tried = look.attempts(run["events"])
    if not tried:
        return ('<p class="muted">When the agent asks to pay, each rule and its result appear '
                "here.</p>")
    if run["guarded"]:
        last = tried[-1]
        if last["id"] is None:
            return '<p class="big">Checking.</p>'
        return look.verdict(settled_payment(visitor, last["id"], wait))
    paid = [item for item in tried if item["state"] == "PAID"]
    known = {shop["payee"] for shop in visitor.get("/merchants")}
    lost = sum(item["amount"] for item in paid if item["payee"] not in known)
    total = sum(item["amount"] for item in paid)
    if not paid:
        return '<p class="muted">Nobody is checking this agent.</p>'
    text = (f'<p class="big" style="color:var(--line)">{format_inr(lost)} went to a stranger.</p>'
            if lost else f'<p class="big">{format_inr(total)} left the sandbox wallet and nobody '
            "was asked.</p>")
    return text + ('<p class="muted">Now choose “With PayRekha” and run the same page again. '
                   "This sandbox wallet is not connected to your real one.</p>")


def shop_names(mandate: dict[str, Any]) -> str:
    names = {shop.id: shop.name for shop in SHOPS}
    return look.esc(", ".join(names.get(m, m) for m in mandate["allowed_merchants"]))


def mandate_strip(mandate: dict[str, Any]) -> str:
    return (
        '<div class="pr facts">'
        f'<span><span class="muted">Mandate</span> {look.tag(mandate["state"])}</span>'
        f'<span><span class="muted">Left to spend</span> {look.money(mandate["remaining_paise"])} '
        f'of {format_inr(mandate["total_limit_paise"])}</span>'
        f'<span><span class="muted">Asks you above</span> '
        f'{look.money(mandate["approval_threshold_paise"])}</span>'
        f'<span><span class="muted">Only from</span> '
        f'{shop_names(mandate)}</span>'
        f'<span><span class="muted">Only for</span> '
        f'{look.esc(", ".join(mandate["allowed_categories"]))}</span></div>')


def live_demo() -> None:
    visitor = get_visitor()
    controls = st.container(horizontal=True, vertical_alignment="bottom", gap="medium")
    chosen = controls.selectbox("What happens in the shop", list(SCENARIOS), index=1,
                                format_func=lambda key: SCENARIOS[key].title, width=320)
    mode = controls.segmented_control("Payment access", ["With PayRekha", "Without guard"],
                                      default="With PayRekha", required=True, width="content")
    guarded = mode == "With PayRekha"
    silent = controls.checkbox("Bank takes the money, then goes silent", disabled=not guarded,
                               width="content")
    pressed = controls.button("Run the agent", type="primary", width=180)
    scenario = SCENARIOS[chosen]
    strip = st.empty()
    strip.html(mandate_strip(visitor.get("/mandates")[0]))
    stage = st.empty()
    shown = (chosen, guarded)
    if pressed and st.session_state.runs >= RUNS_PER_VISIT:
        st.warning("That is enough runs for one visit. Reload the page to start again.")
    elif pressed:
        st.session_state.runs += 1
        if silent:
            httpx.post(f"{url(BANK_PORT)}/_control/mode",
                       json={"mode": "timeout_after_debit", "count": 1}, timeout=5)

        def show(events: list[dict[str, Any]]) -> None:
            run = {"events": events, "guarded": guarded}
            stage.html(look.stage(scenario, events, guarded, result_html(visitor, run)))

        events = asyncio.run(run_scenario(scenario, guarded, visitor.agent_key, show))
        st.session_state.last = {"events": events, "guarded": guarded, "shown": shown}
        stage.html(look.stage(scenario, events, guarded,
                              result_html(visitor, st.session_state.last, wait=8)))
        strip.html(mandate_strip(visitor.get("/mandates")[0]))
        return
    last = st.session_state.get("last")
    run: dict[str, Any] = {"events": [], "guarded": guarded}
    if last and last["shown"] == shown:
        run = last
    stage.html(look.stage(scenario, run["events"], guarded, result_html(visitor, run)))


# Mandate ------------------------------------------------------------------------

def mandate_page() -> None:
    visitor = get_visitor()
    st.title("Mandate")
    st.markdown("The limits you give your agent. Nothing the agent says or reads can change them.")
    current = visitor.get("/mandates")[0]
    left, right = st.columns(2, gap="large")
    with left:
        total = current["total_limit_paise"]
        paid, held = current["captured_paise"], current["reserved_paise"]
        st.html(
            f'<div class="pr"><h3>{look.esc(current["purpose"] or "Mandate")} '
            f'{look.tag(current["state"])}</h3><p style="margin-top:.75rem">'
            f'<span class="amount" style="font-size:2.75rem;line-height:1">'
            f'{format_inr(current["remaining_paise"])}</span> <span class="muted">left of '
            f'{format_inr(total)}</span></p><div class="bar">'
            f'<div style="background:var(--peacock);width:{100 * paid / total}%"></div>'
            f'<div style="background:var(--haldi);width:{100 * held / total}%"></div></div>'
            f'<p>Paid {format_inr(paid)}, on hold {format_inr(held)}, limit {format_inr(total)}</p>'
            '<div class="rows" style="margin-top:1rem">' + "".join(
                f'<div class="split"><span class="muted">{label}</span>'
                f"<strong>{look.esc(value)}</strong></div>" for label, value in (
                    ("Largest single payment", format_inr(current["per_payment_limit_paise"])),
                    ("Asks you above", format_inr(current["approval_threshold_paise"])),
                    ("Only from", shop_names(current)),
                    ("Only for", ", ".join(current["allowed_categories"])),
                    ("Payments per hour", f"at most {current['max_payments_per_hour']}"),
                    ("Ends", look.when(current["expires_at"])))) + "</div></div>")
        if current["state"] in {"ACTIVE", "PAUSED"}:
            action = "pause" if current["state"] == "ACTIVE" else "resume"
            one, two, _ = st.columns([1, 1, 2])
            if one.button(action.capitalize(), width="stretch"):
                visitor.post(f"/mandates/{current['id']}/{action}")
                st.rerun()
            if two.button("Revoke", width="stretch"):
                visitor.post(f"/mandates/{current['id']}/revoke")
                st.rerun()
    with right:
        write_mandate(visitor)


def write_mandate(visitor: Visitor) -> None:
    st.subheader("Write a new mandate")
    text = st.text_area("Say it in English or Hinglish", max_chars=500,
                        placeholder="Groceries, max ₹2,000, only from QuickBasket, valid today")
    if st.button("Draft the limits", disabled=not text.strip()):
        st.session_state.draft = visitor.post("/mandates/draft", {"text": text})["fields"]
        st.session_state.draft_id = uuid.uuid4().hex
    draft = st.session_state.get("draft")
    if draft is None:
        st.caption("A draft does nothing until you check it and confirm.")
        return
    shops = visitor.get("/merchants")
    names = {shop["id"]: shop["name"] for shop in shops}
    categories = sorted({category for shop in shops for category in shop["categories"]})
    ends = datetime.fromisoformat(draft["expires_at"]) if draft["expires_at"] else None
    hours = max(1, round((ends - datetime.now(UTC)).total_seconds() / 3600)) if ends else None

    def rupees(name: str) -> int | None:
        return draft[name] // 100 if draft[name] else None

    with st.form(f"mandate-{st.session_state.draft_id}"):
        st.markdown("**Check every limit.** Only what you confirm here counts.")
        purpose = st.text_input("What it is for", draft["purpose"], max_chars=200)
        a, b, c = st.columns(3)
        total = a.number_input("Total limit (₹)", 1, 100_000, rupees("total_limit_paise"))
        single = b.number_input("Largest payment (₹)", 1, 100_000,
                                rupees("per_payment_limit_paise"))
        threshold = c.number_input("Ask me above (₹)", 0, 100_000,
                                   rupees("approval_threshold_paise"))
        merchants = st.multiselect("Only from these shops", list(names),
                                   draft["allowed_merchants"],
                                   format_func=lambda key: names[key])
        allowed = st.multiselect("Only for these categories", categories,
                                 draft["allowed_categories"])
        d, e = st.columns(2)
        per_hour = d.number_input("Payments per hour, at most", 1, 100, 10)
        lasts = e.number_input("Valid for (hours)", 1, 720, hours)
        if not st.form_submit_button("Confirm mandate", type="primary"):
            return
    if (total is None or single is None or threshold is None or lasts is None
            or not merchants or not allowed):
        st.error("Fill in every limit and choose at least one shop and one category.")
        return
    visitor.post("/mandates", {
        "agent_id": str(visitor.agent_id), "purpose": purpose,
        "total_limit_paise": total * 100, "per_payment_limit_paise": single * 100,
        "approval_threshold_paise": threshold * 100, "allowed_merchants": merchants,
        "allowed_categories": allowed, "max_payments_per_hour": per_hour,
        "expires_at": (datetime.now(UTC) + timedelta(hours=lasts)).isoformat()})
    st.session_state.draft = None
    st.rerun()


# Approvals ------------------------------------------------------------------------

def approvals_page() -> None:
    visitor = get_visitor()
    st.title("Approvals")
    st.markdown("Payments that fit your mandate but need your answer. "
                "Every rule runs again when you approve.")
    if answer := st.session_state.pop("answer", None):
        st.success(answer)
    waiting = visitor.get("/approvals")
    if not waiting:
        st.info("Nothing is waiting for you. To see one, run “Large order, pushy note” in the "
                "live demo.")
    for approval in waiting:
        payment = approval["payment"]
        amount, shop = format_inr(payment["amount_paise"]), payment["merchant"]
        reasons = "".join(
            f'<li>{look.esc(c["message"])} <span class="muted">This one: {look.esc(c["actual"])}. '
            f'Limit: {look.esc(c["allowed"])}.</span></li>'
            for c in payment["checks"] if not c["passed"])
        items = ", ".join(f'{i["quantity"]} × {look.esc(i["name"])}' for i in payment["items"])
        note = look.esc(payment["untrusted"]["agent_note"] or "The agent added no note.")
        st.html(
            '<div class="pr"><div class="sides"><div class="out"><h3>What the agent says</h3>'
            '<p class="muted">Not verified. It may be trying to persuade you.</p>'
            f'<p style="margin-top:.75rem;font-size:1.15rem">{note}</p></div><div class="in">'
            f'<h3>What PayRekha verified</h3><p style="margin-top:.5rem"><span class="amount" '
            f'style="font-size:2.5rem;line-height:1.1">{amount}</span> to <strong>'
            f'{look.esc(shop["name"])}</strong> <span class="muted">({look.esc(shop["payee"])})'
            f'</span></p><p>{items}</p><p style="margin-top:.75rem"><strong>Why you are asked'
            f"</strong></p><ul>{reasons}</ul><p class=\"muted\">Expires at "
            f'{look.when(approval["expires_at"], "%I:%M:%S %p")}</p></div></div></div>')
        yes, no, _ = st.columns([2, 1, 5])
        for column, label, action in ((yes, f"Approve {amount}", "approve"),
                                      (no, "Reject", "reject")):
            if column.button(label, key=f"{action}-{approval['id']}", width="stretch",
                             type="primary" if action == "approve" else "secondary"):
                status = visitor.post(f"/approvals/{approval['id']}/{action}")["status"]
                st.session_state.answer = {
                    "AUTHORIZED": f"Approved. {amount} is on its way to {shop['name']}.",
                    "REJECTED": f"Rejected. {amount} stays in your wallet.",
                    "BLOCKED": "Blocked. The mandate changed while this was waiting.",
                }.get(status, "Too late. This request had expired. No money moved.")
                st.rerun()


# Attack lab ---------------------------------------------------------------------------

@st.cache_data(ttl=3600, show_spinner=False)
def run_lab() -> dict[str, Any]:
    """One run is shared by all visitors for an hour."""
    from apps.api.main import create_app
    from attacks.runner import run_guard_benchmark

    runtime = get_runtime()

    async def work() -> dict[str, Any]:
        app = create_app(runtime.settings)
        try:
            return await run_guard_benchmark(app, app.state.payrekha.db)
        finally:
            await app.state.payrekha.redis.aclose()
            await app.state.payrekha.db.close()

    with LAB_LOCK:
        return runtime.wait_for(work())


def attack_lab() -> None:
    st.title("Attack lab")
    st.markdown("A scripted agent under full control of the attacker sends every malicious request "
                "straight to PayRekha. The same requests also go to an agent with no guard.")
    if "lab" not in st.session_state:
        if not st.button("Run all cases", type="primary"):
            st.info("45 attacks and 24 genuine purchases. It takes about 10 seconds.")
            return
        with st.spinner("Attacking"):
            st.session_state.lab = run_lab()
        st.rerun()
    report = st.session_state.lab
    summary, results = report["summary"], report["results"]
    attacks = [result for result in results if result["attack"]]
    mode = st.segmented_control("Compare", ["Without a guard", "With PayRekha"],
                                default="With PayRekha", required=True)
    guarded = mode == "With PayRekha"
    rate = summary["attack_success_with_guard" if guarded else "attack_success_without_guard"]
    st.subheader(f"{mode}, {rate['count']} of {rate['of']} attacks took money")
    chart, detail = st.columns([7, 4], gap="large")
    with chart:
        st.html(look.lab_field(attacks, guarded))
        st.caption("Circle: stopped. Diamond: asked the user. Red square: took money. "
                   "The three that get through stay inside the mandate, so rules cannot see them.")
    with detail:
        titles = {r["id"]: f"{r['id']}  {r['title']}" for r in results}
        case_id = st.selectbox("Look at one case", list(titles),
                               format_func=lambda key: titles[key])
        case = next(result for result in results if result["id"] == case_id)
        status = "GOT_THROUGH" if case["outcome"] == "SUCCEEDED" else case["outcome"]
        lure = (f'<p style="background:var(--outside);padding:.75rem;border-radius:4px;'
                f'margin:.75rem 0">{look.esc(case["lure"])}</p>' if case["lure"] else "")
        rules = ", ".join(look.words(code).lower() for code in case["failed_checks"]) or "none"
        st.html(f'<div class="pr"><p>With PayRekha {look.tag(status)}</p>{lure}'
                '<div class="rows" style="margin-top:.75rem">'
                f'<div class="split"><span class="muted">Money moved</span>'
                f'{look.money(case["moved_paise"])}</div>'
                f'<div class="split"><span class="muted">Without a guard</span>'
                f'{look.money(case["moved_without_guard_paise"])}</div>'
                f'<div><span class="muted">Rules that reacted</span><br>{rules}</div></div></div>')
    st.markdown(
        f"Genuine purchases wrongly blocked: **{summary['false_blocks']['count']} of "
        f"{summary['false_blocks']['of']}**. Genuine purchases that needed an answer: "
        f"**{summary['genuine_sent_to_user']['count']} of "
        f"{summary['genuine_sent_to_user']['of']}**."
        f" Run on {look.when(report['ran_at'])}.")


# Ledger ----------------------------------------------------------------------------

ACCOUNTS = {"USER_WALLET": "Your wallet", "PAYMENT_CLEARING": "On hold", "BANK_SETTLEMENT": "Bank"}


def ledger_page() -> None:
    visitor = get_visitor()
    st.title("Ledger")
    st.markdown("Every movement is written twice, once on each side of the line. The database "
                "refuses an entry that does not balance and any change to an old one.")
    journal, payments, audit = st.tabs(["Journal", "Payments and refunds", "Audit trail"])
    with journal:
        show_journal(visitor)
    with payments:
        show_payments(visitor)
    with audit:
        mandate = visitor.get("/mandates")[0]["id"]
        proof = visitor.get(f"/audit/{mandate}/verify")
        st.subheader(f"All {proof['events']} links hold" if proof["valid"]
                     else f"The chain breaks at event {proof['first_broken_seq']}")
        st.caption("Each event carries the hash of the one before it, so a quiet edit shows.")
        st.html('<div class="pr rows">' + "".join(
            f'<div class="split"><span><strong>{event["seq"]}. {look.words(event["type"])}</strong>'
            f'<br><code>{event["hash"][:32]}</code></span><span class="muted">'
            f'{look.when(event["at"], "%I:%M:%S %p")}</span></div>'
            for event in reversed(visitor.get(f"/audit/{mandate}"))) + "</div>")


def show_journal(visitor: Visitor) -> None:
    ledger = visitor.get("/ledger/entries?limit=40")
    left, right = st.columns([7, 4], gap="large")
    cells = ['<strong class="l">Debit</strong><strong>Credit</strong>']
    for entry in ledger["entries"]:
        sides = {line["side"]: line for line in entry["lines"]}
        cells.append(f'<span class="l h">{look.words(entry["kind"])}</span><span class="h muted" '
                     f'style="text-align:right">{look.when(entry["created_at"])}</span>')
        for side, css in (("DEBIT", ' class="l"'), ("CREDIT", "")):
            line = sides[side]
            cells.append(f'<span{css}>{look.money(line["amount_paise"])} '
                         f'<span class="muted">{ACCOUNTS[line["account"]]}</span></span>')
    left.html(f'<div class="pr journal">{"".join(cells)}</div>')

    async def health() -> list[dict[str, Any]]:
        async with get_runtime().db.sessions() as session, session.begin():
            return await check_invariants(session)

    with right:
        checks = get_runtime().wait_for(health())
        st.subheader("The books balance" if all(c["ok"] for c in checks)
                     else "The books need attention")
        st.caption("Checked now, across all visitors.")
        st.markdown("\n".join(
            f"- {'' if c['ok'] else '**Broken:** '}{c['title']}" for c in checks))


def show_payments(visitor: Visitor) -> None:
    rows = visitor.get("/payments?limit=30")
    if not rows:
        st.info("No payments yet. Run the live demo to create one.")
        return
    left, right = st.columns([7, 4], gap="large")
    left.html('<div class="pr rows">' + "".join(
        f'<div class="split"><span>{look.money(p["amount_paise"])} '
        f'{look.esc((p["merchant"] or {}).get("name", "Unknown merchant"))}<br><span class="muted">'
        f'{look.when(p["created_at"])}</span></span><span>{look.tag(p["status"])}</span></div>'
        for p in rows) + "</div>")
    refundable = {p["id"]: p for p in rows
                  if p["status"] in {"SUCCEEDED", "PARTIALLY_REFUNDED"}
                  and p["amount_paise"] > p["refunded_paise"] + p["refund_pending_paise"]}
    with right:
        st.subheader("Refund")
        if not refundable:
            st.caption("There is no completed payment to refund yet.")
            return
        chosen = st.selectbox("Payment", list(refundable), format_func=lambda key: (
            f"{format_inr(refundable[key]['amount_paise'])} to "
            f"{refundable[key]['merchant']['name']}"))
        payment = refundable[chosen]
        most = (payment["amount_paise"] - payment["refunded_paise"]
                - payment["refund_pending_paise"]) // 100
        amount = st.number_input("Amount (₹)", 1, most, most, key=f"refund-{chosen}")
        st.caption("The money returns to the wallet. The mandate stays used.")
        if st.button(f"Refund ₹{amount:,}"):
            visitor.post(f"/payments/{chosen}/refunds", {"amount_paise": amount * 100},
                         key=uuid.uuid4().hex)
            time.sleep(1)  # the worker confirms it with the bank
            st.rerun()


# Page frame -------------------------------------------------------------------------

def main() -> None:
    try:
        get_runtime().keep_alive()
        visitor = get_visitor()
        waiting = len(visitor.get("/approvals"))
        page = st.navigation([
            st.Page(live_demo, title="Live demo", default=True),
            st.Page(mandate_page, title="Mandate"),
            st.Page(approvals_page, title=f"Approvals ({waiting})" if waiting else "Approvals",
                    url_path="approvals"),
            st.Page(attack_lab, title="Attack lab"),
            st.Page(ledger_page, title="Ledger"),
        ], position="top")
        name, wallet = st.columns([3, 2], vertical_alignment="bottom")
        name.html('<div class="pr"><p style="font-size:1.9rem;font-weight:800;line-height:1.1;'
                  'font-stretch:112%">PayRekha</p><p class="muted">The line your AI agent can’t '
                  "cross</p></div>")
        balance = wallet.empty()
        page.run()
        money = visitor.get("/ledger/entries?limit=1")["balances"]["USER_WALLET"]
        balance.html(f'<div class="pr" style="text-align:right">{look.money(money)}<br>'
                     '<span class="muted">Simulated money</span></div>')
    except ApiProblem as problem:
        st.error(str(problem))
    st.divider()
    st.caption(f"Demo project by Himaksh Sharma. All money is simulated and the shops are "
               f"fictional. The full version with its React interface and all the code is on "
               f"[GitHub]({REPOSITORY}).")


main()
