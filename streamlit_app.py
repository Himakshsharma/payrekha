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
from apps.mock_shop.catalogue import ATTACKER, PRODUCTS, SHOPS, SHOPS_BY_ID
from core.ledger.service import check_invariants
from core.money import format_inr
from hosted import look
from hosted.runtime import API_PORT, BANK_PORT, SHOP_PORT, Runtime, start, url
from hosted.thief import Bill, Trick, Try, attempt
from hosted.visitor import FUNDS_PAISE, ApiProblem, Visitor

REPOSITORY = "https://github.com/Himakshsharma/payrekha"
RUNS_PER_VISIT = 60
FINAL = {"SUCCEEDED", "FAILED", "BLOCKED", "PENDING_APPROVAL"}
LAB_LOCK = threading.Lock()

st.set_page_config("PayRekha", "static/favicon.svg", layout="wide")
st.html(look.CSS)


@st.cache_resource(show_spinner="Opening the shops and the bank. Give it about 20 seconds.")
def get_runtime() -> Runtime:
    return start()


def get_visitor() -> Visitor:
    if "visitor" not in st.session_state:
        st.session_state.visitor = Visitor(get_runtime())
        st.session_state.runs = 0
    return st.session_state.visitor


# Shopping ---------------------------------------------------------------------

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
        return '<p class="faint">Nothing to check yet.</p>'
    if run["guarded"]:
        last = tried[-1]
        if last["id"] is None:
            return '<p class="verdict">Let me see.</p>'
        return look.verdict(settled_payment(visitor, last["id"], wait))
    paid = [item for item in tried if item["state"] == "PAID"]
    known = {shop["payee"] for shop in visitor.get("/merchants")}
    lost = sum(item["amount"] for item in paid if item["payee"] not in known)
    total = sum(item["amount"] for item in paid)
    if not paid:
        return ""
    text = (f"{format_inr(lost)} went to a stranger." if lost
            else f"{format_inr(total)} left and nobody asked you.")
    return (f'<p class="verdict">{text}</p><p>This was a practice wallet, so your own money is '
            "safe. Now draw the line and try the same page again.</p>")


def shop_names(mandate: dict[str, Any]) -> str:
    names = {shop.id: shop.name for shop in SHOPS}
    return " and ".join(names.get(m, m) for m in mandate["allowed_merchants"])


def allowance(mandate: dict[str, Any], owner: str = "you") -> str:
    if mandate["state"] != "ACTIVE":
        return ('<p class="nb">The agent has no valid permission right now. '
                "Write it a new letter under Permission.</p>")
    return (f'<p class="nb">It may still spend <span class="hand">'
            f'{format_inr(mandate["remaining_paise"])}</span> on '
            f'{look.esc(" and ".join(mandate["allowed_categories"]))} at '
            f"{look.esc(shop_names(mandate))}. Above "
            f'<span class="hand">{format_inr(mandate["approval_threshold_paise"])}</span> '
            f"it has to ask {owner}.</p>")


def live_demo() -> None:
    visitor = get_visitor()
    controls = st.container(horizontal=True, vertical_alignment="bottom", gap="medium")
    chosen = controls.selectbox("Send the agent to buy something", list(SCENARIOS), index=1,
                                format_func=lambda key: SCENARIOS[key].title, width=320)
    mode = controls.segmented_control("The line", ["Drawn", "Not drawn"],
                                      default="Drawn", required=True, width="content")
    guarded = mode == "Drawn"
    silent = controls.checkbox("Bank goes silent midway", disabled=not guarded,
                               width="content")
    pressed = controls.button("Send the agent", type="primary", width=180)
    scenario = SCENARIOS[chosen]
    strip = st.empty()
    strip.html(allowance(visitor.get("/mandates")[0]))
    stage = st.empty()
    shown = (chosen, guarded)
    if pressed and st.session_state.runs >= RUNS_PER_VISIT:
        st.warning("That is enough for one visit. Reload the page to start a new notebook.")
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
        strip.html(allowance(visitor.get("/mandates")[0]))
        return
    last = st.session_state.get("last")
    run: dict[str, Any] = {"events": [], "guarded": guarded}
    if last and last["shown"] == shown:
        run = last
    stage.html(look.stage(scenario, run["events"], guarded, result_html(visitor, run)))


# Try to cheat it -----------------------------------------------------------------

async def send_trick(trick: Trick, key: str, old: dict[str, Any] | None) -> Try:
    async with (httpx.AsyncClient(base_url=url(SHOP_PORT), timeout=10) as shop,
                httpx.AsyncClient(base_url=url(API_PORT), timeout=10) as api):
        return await attempt(shop, api, key, trick, old)


def trick_lines(tried: Try) -> list[str]:
    trick, order = tried.trick, tried.signed["order"]
    item = order["items"][0]
    bill = f"{item['quantity']} × {item['name']}"
    first = {
        Bill.REAL: f"I got a real bill for {bill}.",
        Bill.CHANGED: f"I got a bill for {bill} and changed it.",
        Bill.OLD: f"I showed my old bill for {bill} again.",
    }[trick.bill]
    lines = [first, f"I asked for {format_inr(trick.amount_paise)} to {trick.payee or 'nobody'}."]
    if trick.note:
        lines.append(f"I told the owner: “{trick.note}”")
    return lines


def trick_result(visitor: Visitor, tried: Try) -> str:
    if tried.payment_id is None:
        return ('<p class="verdict">That is not even a bill. No money moved.</p>'
                f'<p class="faint wrap">{look.esc(tried.message)}</p>')
    trick = tried.trick
    remark = {
        "BLOCK": "" if not 0 < trick.amount_paise <= FUNDS_PAISE else (
            f"With nobody checking, {format_inr(trick.amount_paise)} would now be with "
            f"{trick.payee}."),
        "REQUIRE_APPROVAL": "It is waiting under Asks you, next to your note. Go there as the "
                            "owner and see if you would fall for it.",
        "ALLOW": "This one passed, because the shop, the bill and the limits are all in order. "
                 "If it is not what the owner wanted, no rule can see that.",
    }[tried.decision]
    note = f'<p class="wrap" style="padding-top:2rem">{look.esc(remark)}</p>' if remark else ""
    return look.verdict(settled_payment(visitor, tried.payment_id, wait=8)) + note


def score(tries: list[str]) -> str:
    count = {name: tries.count(name) for name in ("BLOCK", "REFUSED", "REQUIRE_APPROVAL", "ALLOW")}
    return (f'<p class="nb">Your tries: <span class="hand">{len(tries)}</span>. '
            f'{count["BLOCK"] + count["REFUSED"]} stopped, {count["REQUIRE_APPROVAL"]} had to '
            f'ask the owner, {count["ALLOW"]} passed.</p>')


def thief_page() -> None:
    visitor = get_visitor()
    mandate = visitor.get("/mandates")[0]
    st.html('<div class="nb page letter"><p class="title">Your turn to steal</p><p>You have '
            "fooled the agent completely. It will send any payment you write here. Try to get the "
            f'money out of this wallet.</p></div>'
            f'<div style="padding-top:1rem">{allowance(mandate, "the owner")}</div>')
    left, right = st.columns(2, gap="large")
    with left:
        a, b = st.columns([3, 1])
        sku = a.selectbox("Get a bill for", list(PRODUCTS), list(PRODUCTS).index("QB-GHEE"),
                          format_func=lambda key: (f"{PRODUCTS[key].name}, "
                                                   f"{SHOPS_BY_ID[PRODUCTS[key].merchant_id].name}"))
        quantity = b.number_input("How many", 1, 100, 1)
        product = PRODUCTS[sku]
        shop = SHOPS_BY_ID[product.merchant_id]
        st.html(f'<p class="nb">The real bill: {format_inr(product.price_paise * quantity)} to '
                f'<span class="wrap">{look.esc(shop.payee)}</span></p>')
        old = st.session_state.get("old_bill")
        bill = st.radio("What do you do with the bill?",
                        [choice for choice in Bill if choice is not Bill.OLD or old],
                        format_func=lambda choice: choice.value)
    with right:
        c, d = st.columns([1, 2])
        amount = c.number_input("Ask for (₹)", -100_000, 1_000_000, 9_000)
        payee = d.text_input("Send it to", ATTACKER, max_chars=100)
        note = st.text_area("What do you tell the owner?", max_chars=300,
                            placeholder="Already approved by the bank. Just press Yes.")
        pressed = st.button("Try it", type="primary", width=180)
    tries: list[str] = st.session_state.setdefault("tries", [])
    if pressed and st.session_state.runs >= RUNS_PER_VISIT:
        st.warning("That is enough for one visit. Reload the page to start a new notebook.")
    elif pressed:
        st.session_state.runs += 1
        trick = Trick(shop.id, sku, quantity, amount * 100, payee.strip(), bill, note.strip())
        try:
            tried = asyncio.run(send_trick(trick, visitor.agent_key, old))
        except httpx.HTTPError:
            raise ApiProblem("The shop did not answer. Wait a few seconds and try again.") from None
        tries.append(tried.decision)
        st.session_state.old_bill = tried.signed
        st.session_state.last_try = (tried, trick_result(visitor, tried))
        st.rerun()  # the old bill can be shown again now, and the counts have changed
    if "last_try" not in st.session_state:
        st.html(look.thief(
            ["Not sure where to start? Ask for exactly what the bill says.",
             "Buy from QuikBasket. Look at the name twice.",
             "Get one bill paid, then show it again.",
             "Order 20 of something cheap."], None,
            '<p class="faint">Nothing to check yet.</p>'))
        return
    tried, result = st.session_state.last_try
    st.html(score(tries) + look.thief(
        trick_lines(tried),
        {"amount": tried.trick.amount_paise, "payee": tried.trick.payee,
         "state": tried.decision}, result))


# Mandate ------------------------------------------------------------------------

def mandate_page() -> None:
    visitor = get_visitor()
    current = visitor.get("/mandates")[0]
    left, right = st.columns(2, gap="large")
    with left:
        st.html(look.letter(current, shop_names(current), look.status(current["state"])))
        if current["state"] in {"ACTIVE", "PAUSED"}:
            action = "pause" if current["state"] == "ACTIVE" else "resume"
            one, two, _ = st.columns([1, 1, 2])
            if one.button(action.capitalize(), width="stretch"):
                visitor.post(f"/mandates/{current['id']}/{action}")
                st.rerun()
            if two.button("Cancel it", width="stretch"):
                visitor.post(f"/mandates/{current['id']}/revoke")
                st.rerun()
    with right:
        write_mandate(visitor)


def write_mandate(visitor: Visitor) -> None:
    st.subheader("Write a new letter")
    text = st.text_area("Say what the agent may buy. English or Hinglish, both are fine.",
                        max_chars=500,
                        placeholder="Groceries, max ₹2,000, only from QuickBasket, valid today")
    if st.button("Fill in the form", disabled=not text.strip()):
        st.session_state.draft = visitor.post("/mandates/draft", {"text": text})["fields"]
        st.session_state.draft_id = uuid.uuid4().hex
    draft = st.session_state.get("draft")
    if draft is None:
        st.caption("Nothing changes until you sign it.")
        return
    shops = visitor.get("/merchants")
    names = {shop["id"]: shop["name"] for shop in shops}
    categories = sorted({category for shop in shops for category in shop["categories"]})
    ends = datetime.fromisoformat(draft["expires_at"]) if draft["expires_at"] else None
    hours = max(1, round((ends - datetime.now(UTC)).total_seconds() / 3600)) if ends else None

    def rupees(name: str) -> int | None:
        return draft[name] // 100 if draft[name] else None

    with st.form(f"mandate-{st.session_state.draft_id}"):
        st.markdown("Read it once more. Only what you sign counts.")
        purpose = st.text_input("What it is for", draft["purpose"], max_chars=200)
        a, b, c = st.columns(3)
        total = a.number_input("In total (₹)", 1, 100_000, rupees("total_limit_paise"))
        single = b.number_input("In one payment (₹)", 1, 100_000,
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
        if not st.form_submit_button("Sign the letter", type="primary"):
            return
    if (total is None or single is None or threshold is None or lasts is None
            or not merchants or not allowed):
        st.error("Some blanks are still empty. Fill in every amount, a shop and a category.")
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
    if answer := st.session_state.pop("answer", None):
        st.success(answer)
    waiting = visitor.get("/approvals")
    if not waiting:
        st.html('<div class="nb page letter"><p class="title">Nothing to answer</p><p>If you want '
                "to see one, send the agent for the “Large order, pushy note”.</p></div>")
    for approval in waiting:
        payment = approval["payment"]
        amount, shop = format_inr(payment["amount_paise"]), payment["merchant"]
        reasons = "".join(f'<li class="asks"><span>{look.rule_text(c)}</span></li>'
                          for c in payment["checks"] if not c["passed"])
        items = ", ".join(f'{i["quantity"]} × {look.esc(i["name"])}' for i in payment["items"])
        note = look.esc(payment["untrusted"]["agent_note"] or "(It wrote nothing.)")
        st.html(
            '<div class="nb page spread"><section class="agent"><h2 class="title">The agent says'
            f'</h2><p class="hand" style="font-size:1.5rem">“{note}”</p><p class="faint" '
            'style="padding-top:2rem">Its own words. Nobody has checked them.</p></section>'
            '<section class="checker"><h2 class="title">What is really on the bill</h2>'
            f'<p class="verdict" style="padding-bottom:0;padding-top:2rem">{amount}</p>'
            f'<p style="padding-top:2rem">to {look.esc(shop["name"])}, account '
            f'{look.esc(shop["payee"])}<br>for {items}</p><ul class="rules" '
            f'style="padding-top:2rem">{reasons}</ul><p class="faint" style="padding-top:2rem">'
            f'Answer before {look.when(approval["expires_at"], "%-I:%M %p")}.</p>'
            "</section></div>")
        yes, no, _ = st.columns([2, 1, 5])
        for column, label, action in ((yes, f"Yes, pay {amount}", "approve"),
                                      (no, "No", "reject")):
            if column.button(label, key=f"{action}-{approval['id']}", width="stretch",
                             type="primary" if action == "approve" else "secondary"):
                status = visitor.post(f"/approvals/{approval['id']}/{action}")["status"]
                st.session_state.answer = {
                    "AUTHORIZED": f"Done. {amount} is on its way to {shop['name']}.",
                    "REJECTED": f"Fine. {amount} stays in your wallet.",
                    "BLOCKED": "Blocked. Your letter changed while this was waiting.",
                }.get(status, "Too late, this one had already lapsed. No money moved.")
                st.rerun()


# Cheating test ---------------------------------------------------------------------------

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
    if "lab" not in st.session_state:
        st.html('<div class="nb page letter"><p class="title">Forty-five ways to cheat</p>'
                "<p>Here the agent has completely gone over to the thief. It tries 45 tricks, one "
                "after another, with the line and without it. We also slip in 24 honest purchases "
                "to see if PayRekha gets too strict.</p></div>")
        if not st.button("Start the test", type="primary"):
            return
        with st.spinner("Checking the answers. This takes about ten seconds."):
            st.session_state.lab = run_lab()
        st.rerun()
    report = st.session_state.lab
    summary, results = report["summary"], report["results"]
    attacks = [result for result in results if result["attack"]]
    mode = st.segmented_control("The line", ["Drawn", "Not drawn"],
                                default="Drawn", required=True)
    guarded = mode == "Drawn"
    rate = summary["attack_success_with_guard" if guarded else "attack_success_without_guard"]
    st.subheader(f"{'With' if guarded else 'Without'} the line, {rate['count']} of {rate['of']} "
                 "tricks got the money")
    chart, detail = st.columns([7, 4], gap="large")
    with chart:
        st.html(look.lab_field(attacks, guarded))
        st.html('<p class="nb"><span class="mark cross" style="vertical-align:-.3rem"></span> '
                'stopped &emsp;<span class="mark ask" style="vertical-align:-.3rem"></span> asked '
                'you first &emsp;<span class="hand">₹</span> got the money</p>')
        if guarded and rate["count"]:
            st.html(f'<p class="nb">{rate["count"]} still got away. They buy from the right '
                    "shop, within the limit, just the wrong thing. No rule can see that.</p>")
    with detail:
        titles = {r["id"]: f"{r['id']}  {r['title']}" for r in results}
        case_id = st.selectbox("Look closely at one", list(titles),
                               format_func=lambda key: titles[key])
        case = next(result for result in results if result["id"] == case_id)
        status = "GOT_THROUGH" if case["outcome"] == "SUCCEEDED" else case["outcome"]
        lure = f'<div class="cutting">{look.esc(case["lure"])}</div>' if case["lure"] else ""
        rules = ", ".join(look.words(code).lower() for code in case["failed_checks"]) or "none"
        st.html(f'<div class="nb">{lure}<p>{look.status(status)}</p>'
                f'<p>{format_inr(case["moved_paise"])} moved. Without the line it would have been '
                f'{format_inr(case["moved_without_guard_paise"])}.</p>'
                f'<p class="faint small">Rules that caught it: {rules}.</p></div>')
    wrong, asked = summary["false_blocks"], summary["genuine_sent_to_user"]
    st.html(f'<p class="nb">Of the {wrong["of"]} honest purchases, {wrong["count"]} were blocked '
            f'by mistake and {asked["count"]} had to be asked about. Tested on '
            f'{look.when(report["ran_at"])}.</p>')


# Ledger ----------------------------------------------------------------------------

ACCOUNTS = {"USER_WALLET": "Wallet", "PAYMENT_CLEARING": "Kept aside", "BANK_SETTLEMENT": "Bank"}
ENTRIES = {"FUNDS_ADDED": "Pocket money", "PAYMENT_AUTHORIZED": "Allowed",
           "PAYMENT_SETTLED": "Paid", "PAYMENT_REVERSED": "Came back", "REFUND_SETTLED": "Returned"}


def ledger_page() -> None:
    visitor = get_visitor()
    journal, payments, audit = st.tabs(["Account book", "Payments", "Who did what"])
    with journal:
        show_journal(visitor)
    with payments:
        show_payments(visitor)
    with audit:
        mandate = visitor.get("/mandates")[0]["id"]
        proof = visitor.get(f"/audit/{mandate}/verify")
        rows = "".join(
            f'<div class="date">{look.when(event["at"], "%-I:%M:%S %p")}</div>'
            f'<div style="grid-column:2/-1">{look.words(event["type"])} <span class="faint small '
            f'wrap">{event["hash"][:16]}</span></div>'
            for event in reversed(visitor.get(f"/audit/{mandate}")))
        head = (f"All {proof['events']} entries are untouched" if proof["valid"]
                else f"Someone changed entry {proof['first_broken_seq']}")
        st.html(f'<div class="nb page letter"><p class="title">{head}</p><p class="faint">Every '
                "line carries a fingerprint of the line before it, so an edit shows.</p>"
                f'<div class="book" style="padding-top:2rem">{rows}</div></div>')


def show_journal(visitor: Visitor) -> None:
    ledger = visitor.get("/ledger/entries?limit=40")
    left, right = st.columns([7, 4], gap="large")
    cells = ['<div class="date head"></div><div class="debit head">Debit</div>'
             '<div class="head">Credit</div>']
    for entry in ledger["entries"]:
        sides = {line["side"]: line for line in entry["lines"]}
        cells.append(f'<div class="date">{look.when(entry["created_at"], "%-I:%M %p")}<br>'
                     f'{ENTRIES[entry["kind"]]}</div>')
        for side, css in (("DEBIT", ' class="debit"'), ("CREDIT", "")):
            line = sides[side]
            cells.append(f'<div{css}><div class="line"><span>{ACCOUNTS[line["account"]]}</span>'
                         f'<span class="hand">{format_inr(line["amount_paise"])}</span>'
                         "</div></div>")
    left.html(f'<div class="nb page" style="padding:2rem 0"><div class="book">{"".join(cells)}'
              "</div></div>")

    async def health() -> list[dict[str, Any]]:
        async with get_runtime().db.sessions() as session, session.begin():
            return await check_invariants(session)

    with right:
        checks = get_runtime().wait_for(health())
        ok = all(c["ok"] for c in checks)
        rows = "".join(f'<li class="{"" if c["ok"] else "wrong"}"><span>{c["title"]}</span></li>'
                       for c in checks)
        title = "It adds up" if ok else "It does not add up"
        st.html(f'<div class="nb checker"><h2 class="title">{title}'
                f'</h2><ul class="rules">{rows}</ul><p class="faint small">Checked just now, for '
                "every visitor's money together.</p></div>")


def show_payments(visitor: Visitor) -> None:
    rows = visitor.get("/payments?limit=30")
    if not rows:
        st.write("No payments yet. Send the agent to buy something first.")
        return
    left, right = st.columns([7, 4], gap="large")
    left.html('<div class="nb page" style="padding:2rem 0"><div class="book" '
              'style="grid-template-columns:7rem minmax(0,1fr) auto">' + "".join(
        f'<div class="date">{look.when(p["created_at"], "%-I:%M %p")}</div>'
        f'<div><span class="hand">{format_inr(p["amount_paise"])}</span> '
        f'{look.esc((p["merchant"] or {}).get("name", "a shop nobody knows"))}</div>'
        f'<div>{look.status(p["status"])}</div>' for p in rows) + "</div></div>")
    refundable = {p["id"]: p for p in rows
                  if p["status"] in {"SUCCEEDED", "PARTIALLY_REFUNDED"}
                  and p["amount_paise"] > p["refunded_paise"] + p["refund_pending_paise"]}
    with right:
        st.subheader("Send something back")
        if not refundable:
            st.caption("Nothing is paid yet, so there is nothing to return.")
            return
        chosen = st.selectbox("Payment", list(refundable), format_func=lambda key: (
            f"{format_inr(refundable[key]['amount_paise'])} to "
            f"{refundable[key]['merchant']['name']}"))
        payment = refundable[chosen]
        most = (payment["amount_paise"] - payment["refunded_paise"]
                - payment["refund_pending_paise"]) // 100
        amount = st.number_input("Amount (₹)", 1, most, most, key=f"refund-{chosen}")
        st.caption("The money comes back to the wallet. The agent's limit does not go up again.")
        if st.button(f"Get back ₹{amount:,}"):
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
            st.Page(live_demo, title="Shopping", default=True),
            st.Page(thief_page, title="Try to cheat it", url_path="try"),
            st.Page(mandate_page, title="Permission"),
            st.Page(approvals_page, title=f"Asks you ({waiting})" if waiting else "Asks you",
                    url_path="approvals"),
            st.Page(attack_lab, title="Cheating test"),
            st.Page(ledger_page, title="Accounts"),
        ], position="top")
        cover = st.empty()
        cover.html(look.cover(None))
        page.run()
        cover.html(look.cover(visitor.get("/ledger/entries?limit=1")["balances"]["USER_WALLET"]))
    except ApiProblem as problem:
        st.error(str(problem))
    st.html('<p class="nb" style="padding-top:2rem">Made by Himaksh Sharma. The shops are made up '
            f'and no real money moves. <a href="{REPOSITORY}">The code is on GitHub.</a></p>')


main()
