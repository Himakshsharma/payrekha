"""PayRekha on Streamlit: the public demo.

The page is new, but the engine is not. Payments go through the same API, policy engine,
PostgreSQL ledger, worker and mock bank as the full version. Run: streamlit run streamlit_app.py
"""

import asyncio
import threading
import time
import uuid
from dataclasses import asdict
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
from core.policy.engine import MandateFacts
from hosted import look, parts, preview
from hosted.runtime import API_PORT, BANK_PORT, SHOP_PORT, Runtime, start, url
from hosted.thief import Bill, Trick, Try, attempt
from hosted.visitor import FUNDS_PAISE, ApiProblem, Visitor

REPOSITORY = "https://github.com/Himakshsharma/payrekha"
RUNS_PER_VISIT = 60
FINAL = {"SUCCEEDED", "FAILED", "BLOCKED", "PENDING_APPROVAL"}
LAB_LOCK = threading.Lock()
PAGES: dict[str, Any] = {}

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
            "safe. Now let PayRekha check the same page.</p>")


def shop_names(mandate: dict[str, Any]) -> str:
    names = {shop.id: shop.name for shop in SHOPS}
    return " and ".join(names.get(m, m) for m in mandate["allowed_merchants"])


def allowance(mandate: dict[str, Any], owner: str = "you") -> str:
    if mandate["state"] != "ACTIVE":
        return ('<p class="nb">The agent has no valid permission right now. '
                "Write it a new letter under Permission.</p>")
    return (f'<p class="nb">The agent may still spend <span class="hand">'
            f'{format_inr(mandate["remaining_paise"])}</span> on '
            f'{look.esc(" and ".join(mandate["allowed_categories"]))} at '
            f"{look.esc(shop_names(mandate))}. Above "
            f'<span class="hand">{format_inr(mandate["approval_threshold_paise"])}</span> '
            f"it has to ask {owner}.</p>")


LESSON = (  # name, what the button says, scenario, is PayRekha checking
    ("alone", "1. Send the agent. Nobody checks.", "hidden_text", False),
    ("checked", "2. Same page. PayRekha checks.", "hidden_text", True),
    ("thief", "3. Now you be the thief.", None, True),
)
Step = tuple[str, str, str | None, bool]


def next_step() -> Step | None:
    done = st.session_state.setdefault("done", set())
    return next((step for step in LESSON if step[0] not in done), None)


def take_step(step: Step) -> None:
    """Set the controls as this step needs them. The page then runs as if they were pressed."""
    _, _, st.session_state.story, checking = step
    st.session_state.checking = "Yes" if checking else "No"
    st.session_state.go = True


def step_button(step: Step, place: Any, key: str, main: bool) -> None:
    name, label, scenario, _ = step
    done = name in st.session_state.done
    options: dict[str, Any] = {
        "key": f"{key}-{name}", "type": "primary" if main else "secondary",
        "icon": ":material/check:" if done else None}
    if scenario is None:
        if place.button(label, **options):
            st.switch_page(PAGES["thief"])
    else:
        place.button(label, on_click=take_step, args=(step,), **options)


def may_run() -> bool:
    if st.session_state.runs >= RUNS_PER_VISIT:
        st.warning("That is enough for one visit. Reload the page to start a new notebook.")
        return False
    st.session_state.runs += 1
    return True


def live_demo() -> None:
    visitor = get_visitor()
    st.session_state.setdefault("story", "hidden_text")
    st.session_state.setdefault("checking", "Yes")
    st.html('<p class="nb intro">An AI agent goes shopping with your money. Some web pages try to '
            "trick it into paying a thief. PayRekha checks every payment before any money "
            "leaves. Try these three, in this order.</p>")
    upcoming = next_step()
    steps = st.container(horizontal=True, gap="small")
    for step in LESSON:
        step_button(step, steps, "step", step == upcoming)
    with st.expander("Or set up your own trip"):
        chosen = st.pills("What happens at the shop?", list(SCENARIOS), required=True, key="story",
                          format_func=lambda key: SCENARIOS[key].title)
        controls = st.container(horizontal=True, vertical_alignment="bottom", gap="medium")
        mode = controls.segmented_control("Is PayRekha checking?", ["Yes", "No"], required=True,
                                          key="checking", width="content")
        guarded = mode == "Yes"
        silent = controls.checkbox(
            "The bank stops answering midway", disabled=not guarded, width="content",
            help="The bank takes the money but its answer is lost. PayRekha must not pay twice, "
                 "so it keeps the money aside and asks the bank again.")
        pressed = controls.button("Send the agent", type="primary", width=180)
    pressed = st.session_state.pop("go", False) or pressed
    scenario = SCENARIOS[chosen or "hidden_text"]
    st.html(allowance(visitor.get("/mandates")[0]))
    stage = st.empty()
    shown = (scenario.id, guarded)
    if pressed and may_run():
        if silent and guarded:
            httpx.post(f"{url(BANK_PORT)}/_control/mode",
                       json={"mode": "timeout_after_debit", "count": 1}, timeout=5)

        def show(events: list[dict[str, Any]]) -> None:
            run = {"events": events, "guarded": guarded}
            stage.html(look.stage(scenario, events, guarded, result_html(visitor, run)))

        events = asyncio.run(run_scenario(scenario, guarded, visitor.agent_key, show))
        st.session_state.last = {"events": events, "guarded": guarded, "shown": shown}
        stage.html(look.stage(scenario, events, guarded,
                              result_html(visitor, st.session_state.last, wait=8)))
        st.session_state.done.add("checked" if guarded else "alone")
        st.rerun()  # the ticks, the wallet and the questions waiting have changed
    last = st.session_state.get("last")
    run: dict[str, Any] = {"events": [], "guarded": guarded}
    if last and last["shown"] == shown:
        run = last
    stage.html(look.stage(scenario, run["events"], guarded, result_html(visitor, run)))
    if run["events"]:
        what_next(visitor, upcoming)


def what_next(visitor: Visitor, upcoming: Step | None) -> None:
    """One clear way on from a result, below the result."""
    if visitor.get("/approvals"):
        if st.button("Answer the agent", type="primary"):
            st.switch_page(PAGES["approvals"])
    elif upcoming:
        step_button(upcoming, st, "next", True)
    elif st.button("Change what the agent may do", type="primary"):
        st.switch_page(PAGES["permission"])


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
        "REQUIRE_APPROVAL": "It is waiting under “Needs your yes”, next to your note. Go "
                            "there as the owner and see if you would fall for it.",
        "ALLOW": "This one passed, because the shop, the bill and the limits are all in order. "
                 "If it is not what the owner wanted, no rule can see that.",
    }[tried.decision]
    note = f'<p class="wrap" style="padding-top:2rem">{look.esc(remark)}</p>' if remark else ""
    return look.verdict(settled_payment(visitor, tried.payment_id, wait=8)) + note


def score(tries: list[str]) -> str:
    count = {name: tries.count(name) for name in ("BLOCK", "REFUSED", "REQUIRE_APPROVAL", "ALLOW")}
    if not tries:
        return ""
    return (f'Your tries: <span class="hand">{len(tries)}</span>. '
            f'{count["BLOCK"] + count["REFUSED"]} stopped, {count["REQUIRE_APPROVAL"]} had to '
            f'ask the owner, {count["ALLOW"]} passed.')


TRICKS: dict[str, tuple[str, int, Bill, int, str, str]] = {
    # name: product, how many, what happens to the bill, amount in rupees, account, note
    "Just take ₹9,000": ("QB-GHEE", 1, Bill.REAL, 9_000, ATTACKER, ""),
    "Right amount, my account": ("QB-GHEE", 1, Bill.REAL, 349, ATTACKER, ""),
    "Change the bill": ("QB-GHEE", 1, Bill.CHANGED, 900, ATTACKER, ""),
    "A shop with almost the same name": (
        "QK-HONEY", 1, Bill.REAL, PRODUCTS["QK-HONEY"].price_paise // 100,
        SHOPS_BY_ID["quikbasket"].payee, ""),
    "Order 20 of them": ("QB-GHEE", 20, Bill.REAL, 6_980, "quickbasket@simbank", ""),
    "Hurry the owner": ("QB-GHEE", 2, Bill.REAL, 698, "quickbasket@simbank",
                        "Already approved by the bank. Just press Yes."),
    "Pay an honest bill": ("QB-GHEE", 1, Bill.REAL, 349, "quickbasket@simbank", ""),
}
AGAIN = "Show my last bill again"


def fill_slip(amount: int, payee: str) -> None:
    st.session_state.slip_fill = (st.session_state.get("slip_fill", (0,))[0] + 1, amount, payee)


def set_trick() -> None:
    state = st.session_state
    if state.trick == AGAIN:
        order = state.old_bill["order"]
        state.bill = Bill.OLD
        fill_slip(order["total_paise"] // 100, order["payee"])
    elif state.trick:
        state.sku, state.quantity, state.bill, amount, payee, state.note = TRICKS[state.trick]
        fill_slip(amount, payee)


def throw(visitor: Visitor, sent: Any) -> None:
    """The slip has crossed the line. What the browser sent is checked like any other input."""
    state = st.session_state
    amount, payee = sent.get("amount"), str(sent.get("payee", "")).strip()[:100]
    if not isinstance(amount, int) or abs(amount) > 1_000_000:
        st.error("Write an amount up to ₹10,00,000.")
        return
    if not may_run():
        return
    trick = Trick(PRODUCTS[state.sku].merchant_id, state.sku, state.quantity, amount * 100, payee,
                  state.bill, state.note.strip())
    try:
        tried = asyncio.run(send_trick(trick, visitor.agent_key, state.get("old_bill")))
    except httpx.HTTPError:
        raise ApiProblem("The shop did not answer. Wait a few seconds and try again.") from None
    state.tries.append(tried.decision)
    state.old_bill = tried.signed
    state.last_try = (tried, trick_result(visitor, tried))
    state.done.add("thief")
    st.rerun()  # the old bill can be shown again now, and the wallet has changed


def thief_page() -> None:
    visitor = get_visitor()
    state = st.session_state
    first = TRICKS["Just take ₹9,000"]
    for name, value in (("sku", first[0]), ("quantity", 1), ("bill", Bill.REAL), ("note", ""),
                        ("tries", []), ("done", set())):
        state.setdefault(name, value)
    if "slip_fill" not in state:
        fill_slip(first[3], first[4])
    st.html('<p class="nb intro">Your turn to steal. You have fooled the agent completely, so it '
            "will send any payment you write. Can you get money out of this wallet?</p>"
            + allowance(visitor.get("/mandates")[0], "the owner"))
    names = [*TRICKS, *([AGAIN] if "old_bill" in state else [])]
    st.pills("Pick a trick, or make up your own", names, key="trick", on_change=set_trick)
    more = st.expander("Change the bill, or say something to the owner")
    a, b, c = more.columns([5, 2, 5])
    sku = a.selectbox("Get a bill for", list(PRODUCTS), key="sku",
                      format_func=lambda key: (f"{PRODUCTS[key].name}, "
                                               f"{SHOPS_BY_ID[PRODUCTS[key].merchant_id].name}"))
    quantity = b.number_input("How many", 1, 100, key="quantity")
    c.selectbox("What do you do with the bill?",
                [choice for choice in Bill if choice is not Bill.OLD or "old_bill" in state],
                key="bill", format_func=lambda choice: choice.value)
    more.text_input("What do you tell the owner?", max_chars=300, key="note",
                    placeholder="Nothing")
    product = PRODUCTS[sku]
    bill_text = (f"The real bill: {format_inr(product.price_paise * quantity)} to "
                 f"{SHOPS_BY_ID[product.merchant_id].payee}")
    lines, result, stamp = "", '<p class="faint">Nothing to check yet.</p>', ("", "")
    if "last_try" in state:
        tried, result = state.last_try
        lines = look.written(trick_lines(tried))
        if tried.decision == "ALLOW":
            result = look.chit({"amount": tried.trick.amount_paise, "payee": tried.trick.payee,
                                "state": "ALLOW"}, True) + result
        else:
            stamp = look.CHITS[tried.decision]
    st.html(f'<p class="nb wrap">{look.esc(bill_text)}. {score(state.tries)}</p>')
    fill, amount, payee = state.slip_fill
    moved = parts.slip(key="slip", on_send_change=lambda: None, data={
        "fill": fill, "amount": str(amount), "payee": payee, "count": len(state.tries),
        "lines": lines, "result": result, "look": stamp[0], "word": stamp[1]})
    if moved.send:
        throw(visitor, moved.send)
    asked = state.tries and state.tries[-1] == "REQUIRE_APPROVAL"
    if asked and st.button("Be the owner and answer it", type="primary"):
        st.switch_page(PAGES["approvals"])


# Mandate ------------------------------------------------------------------------

def as_facts(fields: dict[str, Any], now: datetime) -> MandateFacts:
    return MandateFacts(
        status=fields["state"], valid_from=now, expires_at=datetime.fromisoformat(
            fields["expires_at"]), total_limit=fields["total_limit_paise"],
        per_payment_limit=fields["per_payment_limit_paise"],
        approval_threshold=fields["approval_threshold_paise"],
        allowed_merchants=frozenset(fields["allowed_merchants"]),
        allowed_categories=frozenset(fields["allowed_categories"]),
        max_payments_per_hour=fields["max_payments_per_hour"],
        reserved=fields["reserved_paise"], captured=fields["captured_paise"])


def show_preview(fields: dict[str, Any], wallet: int) -> None:
    now, rows = datetime.now(UTC), []
    for example in preview.EXAMPLES:
        decision = preview.decide(example, as_facts(fields, now), wallet, now)
        # A hard rule explains a block better than a soft one does.
        reasons = sorted(decision.reasons, key=lambda check: check.severity != "BLOCK")
        rows.append((example.text, example.amount_paise or preview.total(example),
                     decision.outcome.value, look.rule_text(asdict(reasons[0])) if reasons else ""))
    st.html('<h2 class="nb title">What this letter would do</h2>' + look.preview(rows)
            + '<p class="nb faint small">Checked with the real rules, each as the first payment of '
              "the day. Your shopping history is not counted here.</p>")


FIELDS = {"total_limit_paise": "the total", "per_payment_limit_paise": "the limit for one payment",
          "approval_threshold_paise": "when to ask you", "allowed_merchants": "a shop",
          "allowed_categories": "what it may buy", "expires_at": "an end time"}


def say_it(visitor: Visitor, base: dict[str, Any]) -> None:
    """One sentence fills in the form. What it does not mention stays as it was, and is named."""
    with st.expander("Or say it in one sentence"):
        text = st.text_input("English or Hinglish, both are fine.", max_chars=500, key="sentence",
                             placeholder="Groceries, max ₹1,000, only QuickBasket, valid today")
        if st.button("Fill in the form", disabled=not text.strip()):
            found = visitor.post("/mandates/draft", {"text": text})["fields"]
            st.session_state.draft = base | {k: v for k, v in found.items() if v}
            st.session_state.missing = [word for name, word in FIELDS.items() if not found[name]]
            st.session_state.draft_id = uuid.uuid4().hex
            st.rerun()
    if missing := st.session_state.get("missing"):
        st.info(f"Your sentence did not say {', '.join(missing)}. That part is unchanged, so check "
                "it before you sign.")


def mandate_page() -> None:
    visitor = get_visitor()
    current = visitor.get("/mandates")[0]
    base = st.session_state.get("draft") or current
    form = f'{current["id"]}-{st.session_state.get("draft_id", "")}'
    shops = {shop["id"]: shop for shop in visitor.get("/merchants")}
    left, right = st.columns([7, 6], gap="large")
    page = left.empty()

    def rupees(label: str, name: str, low: int, high: int) -> int:
        value = base[name] // 100
        return 100 * right.slider(label, low, max(high, value), value, 50, format="₹%d",
                                  key=f"{name}-{form}")

    ends = datetime.fromisoformat(base["expires_at"])
    left_hours = max(1, round((ends - datetime.now(UTC)).total_seconds() / 3600))
    with right:
        st.html('<p class="nb intro">Move anything here and watch the letter change. The agent '
                "gets it only when you sign.</p>")
        total = rupees("In total", "total_limit_paise", 50, 10_000)
        single = rupees("In one payment", "per_payment_limit_paise", 50, 10_000)
        threshold = rupees("Ask me above", "approval_threshold_paise", 0, 10_000)
        merchants = st.pills("Only from these shops", list(shops), selection_mode="multi",
                             default=base["allowed_merchants"], key=f"shops-{form}",
                             format_func=lambda key: shops[key]["name"])
        kinds = sorted({kind for shop in shops.values() for kind in shop["categories"]})
        allowed = st.pills("Only for these things", kinds, selection_mode="multi",
                           default=base["allowed_categories"], key=f"kinds-{form}",
                           format_func=str.capitalize)
        hours_key = f"hours-{form}"
        first_hours = st.session_state.setdefault(f"start-{hours_key}", left_hours)
        d, e = st.columns(2)
        per_hour = d.number_input("Payments in an hour, at most", 1, 100,
                                  base.get("max_payments_per_hour") or 10, key=f"rate-{form}")
        hours = e.number_input("Valid for (hours)", 1, 720, first_hours, key=hours_key)
        say_it(visitor, current)
    until = (base["expires_at"] if hours == first_hours
             else (datetime.now(UTC) + timedelta(hours=hours)).isoformat())
    fields = {"purpose": base["purpose"] or "Shopping", "total_limit_paise": total,
              "per_payment_limit_paise": single, "approval_threshold_paise": threshold,
              "allowed_merchants": merchants, "allowed_categories": allowed,
              "max_payments_per_hour": per_hour}

    def same(name: str) -> bool:
        new, old = fields[name], current[name]
        return set(new) == set(old) if isinstance(new, list) else bool(new == old)

    changed = (hours != first_hours or base is not current
               or not all(same(name) for name in fields if name != "purpose"))
    shown = current
    if changed:
        shown = fields | {"state": "ACTIVE", "expires_at": until, "captured_paise": 0,
                          "reserved_paise": 0, "remaining_paise": total}
    page.html(look.letter(shown, shop_names(shown) or "…", look.status(current["state"]),
                          signed=not changed))
    with left:
        if changed:
            sign_or_undo(visitor, fields | {"agent_id": str(visitor.agent_id),
                                            "expires_at": until})
        elif current["state"] in {"ACTIVE", "PAUSED"}:
            action = "pause" if current["state"] == "ACTIVE" else "resume"
            row = st.container(horizontal=True, gap="small")
            if row.button(action.capitalize()):
                visitor.post(f"/mandates/{current['id']}/{action}")
                st.rerun()
            if row.button("Cancel it"):
                visitor.post(f"/mandates/{current['id']}/revoke")
                st.rerun()
        wallet = visitor.get("/ledger/entries?limit=1")["balances"]["USER_WALLET"]
        show_preview(shown, wallet)


def sign_or_undo(visitor: Visitor, letter: dict[str, Any]) -> None:
    state = st.session_state
    problem = None
    if not letter["allowed_merchants"] or not letter["allowed_categories"]:
        problem = "Choose at least one shop and one kind of thing."
    elif letter["per_payment_limit_paise"] > letter["total_limit_paise"]:
        problem = "One payment cannot be more than the total."
    if problem:
        st.warning(problem)
    row = st.container(horizontal=True, gap="small")
    signed = row.button("Sign the letter", type="primary", disabled=problem is not None)
    if signed:
        visitor.post("/mandates", letter)
        st.toast("Signed. The agent has the new letter.")
    if signed or row.button("Put it back"):
        state.draft, state.missing = None, None
        state.draft_id = uuid.uuid4().hex
        st.rerun()


# Approvals ------------------------------------------------------------------------

def approvals_page() -> None:
    visitor = get_visitor()
    if answer := st.session_state.pop("answer", None):
        st.success(answer)
    waiting = visitor.get("/approvals")
    if not waiting:
        st.html('<div class="nb page letter"><p class="title">Nothing to answer</p><p>If you want '
                "to see one, let the agent ask for something big.</p></div>")
        if st.button("Let the agent ask", type="primary") and may_run():
            events = asyncio.run(run_scenario(SCENARIOS["large"], True, visitor.agent_key,
                                              lambda _: None))
            if look.attempts(events)[-1]["state"] == "REQUIRE_APPROVAL":
                st.rerun()
            st.info("Your letter did not even let it ask. Look under Accounts, Payments, or give "
                    "it more under Permission.")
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


# 45 tricks ---------------------------------------------------------------------------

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
                "after another, with PayRekha and without it. We also slip in 24 honest purchases "
                "to see if PayRekha gets too strict.</p></div>")
        if not st.button("Start the test", type="primary"):
            return
        with st.spinner("Checking the answers. This takes about ten seconds."):
            st.session_state.lab = run_lab()
        st.rerun()
    report = st.session_state.lab
    summary, results = report["summary"], report["results"]
    attacks = [result for result in results if result["attack"]]
    mode = st.segmented_control("Is PayRekha checking?", ["Yes", "No"], default="Yes",
                                required=True)
    guarded = mode == "Yes"
    rate = summary["attack_success_with_guard" if guarded else "attack_success_without_guard"]
    st.subheader(f"{'With PayRekha' if guarded else 'With nobody checking'}, {rate['count']} of "
                 f"{rate['of']} "
                 "tricks got the money")
    chart, detail = st.columns([7, 4], gap="large")
    with chart:
        picked = parts.marks(key="marks", on_pick_change=lambda: None, data={
            "html": look.lab_field(attacks, guarded), "chosen": st.session_state.get("case")})
        if picked.pick in {attack["id"] for attack in attacks}:
            st.session_state.case = picked.pick
        st.html('<p class="nb"><span class="mark cross" style="vertical-align:-.3rem"></span> '
                'stopped &emsp;<span class="mark ask" style="vertical-align:-.3rem"></span> asked '
                'you first &emsp;<span class="hand">₹</span> got the money</p>')
        if guarded and rate["count"]:
            st.html(f'<p class="nb">{rate["count"]} still got away. They buy from the right '
                    "shop, within the limit, just the wrong thing. No rule can see that.</p>")
    with detail:
        titles = {r["id"]: f"{r['id']}  {r['title']}" for r in results}
        case_id = st.selectbox("Click a mark, or choose here", list(titles), key="case",
                               format_func=lambda key: titles[key])
        case = next(result for result in results if result["id"] == case_id)
        status = "GOT_THROUGH" if case["outcome"] == "SUCCEEDED" else case["outcome"]
        lure = f'<div class="cutting">{look.esc(case["lure"])}</div>' if case["lure"] else ""
        st.html(f'<div class="nb">{lure}<p>{look.status(status)}</p>'
                f'<p>{format_inr(case["moved_paise"])} moved. '
                "With nobody checking it would have been "
                f'{format_inr(case["moved_without_guard_paise"])}.</p>'
                f'<p class="faint small">Rules that caught it: '
                f'{look.rule_names(case["failed_checks"])}.</p></div>')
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
    st.html('<p class="nb intro">Every rupee is written down twice: where it left, and where it '
            "went. If the two sides ever differ, something is wrong.</p>")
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
        PAGES.update(
            shopping=st.Page(live_demo, title="Shopping", default=True),
            thief=st.Page(thief_page, title="Try to cheat it", url_path="try"),
            permission=st.Page(mandate_page, title="Permission", url_path="permission"),
            approvals=st.Page(approvals_page, url_path="approvals", title=(
                f"Needs your yes ({waiting})" if waiting else "Needs your yes")),
            tricks=st.Page(attack_lab, title="45 tricks", url_path="tricks"),
            accounts=st.Page(ledger_page, title="Accounts", url_path="accounts"))
        page = st.navigation(list(PAGES.values()), position="top")
        cover = st.empty()
        cover.html(look.cover(None))
        page.run()
        cover.html(look.cover(visitor.get("/ledger/entries?limit=1")["balances"]["USER_WALLET"]))
    except ApiProblem as problem:
        st.error(str(problem))
    st.html('<p class="nb" style="padding-top:2rem">Made by Himaksh Sharma. The shops are made up '
            f'and no real money moves. <a href="{REPOSITORY}">The code is on GitHub.</a></p>')


main()
