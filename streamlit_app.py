"""PayRekha on Streamlit: the public demo.

The page is new, but the engine is not. Payments go through the same API, policy engine,
PostgreSQL ledger, worker and mock bank as the full version. Run: streamlit run streamlit_app.py
"""

import asyncio
import json
import threading
import time
import uuid
from collections.abc import Sequence
from csv import writer
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from io import StringIO
from pathlib import Path
from typing import Any, Literal

import httpx
import streamlit as st

from fresh import forget_old_code

VERSION = forget_old_code()  # before the imports below, see fresh.py

from apps.agent.loop import run_agent
from apps.agent.providers import ScriptedAgent
from apps.agent.scenarios import SCENARIOS, card
from apps.agent.tools import Executor, GuardedExecutor, NaiveExecutor, Toolbox
from apps.mock_shop.catalogue import ATTACKER, PRODUCTS, SHOPS, SHOPS_BY_ID
from core.ledger.service import check_invariants
from core.money import format_inr
from core.policy.engine import MandateFacts
from core.shopping import split
from hosted import look, parts, preview, tester
from hosted.runtime import API_PORT, BANK_PORT, SHOP_PORT, Runtime, start, url
from hosted.statement import Row, rows
from hosted.thief import Trick
from hosted.visitor import FUNDS_PAISE, ApiProblem, SignedOut, Visitor
from payrekha import Guard, GuardError

REPOSITORY = "https://github.com/Himakshsharma/payrekha"
RUNS_PER_VISIT = 60
FINAL = {"SUCCEEDED", "FAILED", "BLOCKED", "PENDING_APPROVAL", "REJECTED", "APPROVAL_EXPIRED"}
RESULTS = Path(__file__).parent / "attacks" / "results"
LAB_LOCK = threading.Lock()
PAGES: dict[str, Any] = {}
USED_UP = {"MANDATE_INACTIVE", "BUDGET_EXCEEDED", "VELOCITY_LIMIT"}

st.set_page_config("PayRekha", "static/favicon.svg", layout="wide")
st.html(look.CSS)


@st.cache_resource(show_spinner="Opening the shops and the bank. Give it about 20 seconds.")
def services(version: str) -> Runtime:
    return start()


def get_runtime() -> Runtime:
    """New code gets new services. The old ones are stopped first."""
    return services(VERSION)


def get_visitor() -> Visitor:
    if "visitor" not in st.session_state:
        st.session_state.visitor = Visitor(get_runtime())
        st.session_state.runs = 0
    return st.session_state.visitor


def may_run() -> bool:
    if st.session_state.runs >= RUNS_PER_VISIT:
        st.session_state.problem = "That is enough for one visit. Reload the page to start again."
        return False
    st.session_state.runs += 1
    return True


def frame(here: str) -> Any:
    """The navy bar and the tabs. Returns the space for the page."""
    st.container(key="bar").html('<p class="pr name" style="margin:0">PayRekha<span>Agent payment '
                                 'control</span></p>')
    row = st.container(key="nav", horizontal=True)
    for name, label in (("home", "Home"), ("try", "Try it"), ("limits", "Limits"),
                        ("statement", "Statement"), ("security", "Security"),
                        ("developers", "Developers")):
        if name == here:
            row.html(f'<span class="pr here" aria-current="page">{label}</span>', width="content")
        else:
            row.page_link(PAGES[name], label=label)
    return st.container(key="page")


def footer() -> None:
    st.html('<p class="pr soft" style="padding-top:1.5rem">Made by Himaksh Sharma. The shops are '
            f'made up and no real money moves. <a href="{REPOSITORY}">Code on GitHub</a></p>')


def account(visitor: Visitor) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The payments and the ledger, for the summary and the statement."""
    return visitor.get("/payments?limit=100"), visitor.get("/ledger/entries?limit=200")


def pick_from(rows: list[Row], key: str) -> str | None:
    """Draw a statement. Returns the payment that the visitor clicked."""
    picked = parts.statement(key=key, on_pick_change=lambda: None,
                             data={"html": look.statement(rows)}).pick
    return str(picked) if picked and picked in {row.payment_id for row in rows} else None


def shop_names(mandate: dict[str, Any]) -> str:
    names = {shop.id: shop.name for shop in SHOPS}
    return " and ".join(names.get(m, m) for m in mandate["allowed_merchants"])


# Home --------------------------------------------------------------------------------

def attention(visitor: Visitor, mandate: dict[str, Any]) -> None:
    """What the owner has to decide. Everything else runs without them."""
    waiting = visitor.get("/approvals")
    st.html('<h2 class="pr title">Needs your answer</h2>')
    if mandate["paused_by"] == "GUARD":
        st.html('<div class="pr need"><strong>PayRekha paused the agent.</strong> It tried three '
                "times to pay in a way that an honest agent rarely does. Nothing is paid until "
                "you decide.</div>")
        if st.button("Let the agent go on", type="primary"):
            visitor.resume()
            st.rerun()
    elif mandate["state"] != "ACTIVE":
        st.html('<div class="pr need">The agent may not pay now.</div>')
        st.page_link(PAGES["limits"], label="Open the limits")
    for question in waiting:
        payment = question["payment"]
        amount = format_inr(payment["amount_paise"])
        st.html(look.question(payment))
        buttons = st.container(horizontal=True, gap="small")
        for label, action, kind in ((f"Approve {amount}", "approve", "primary"),
                                    ("Decline", "reject", "secondary")):
            if buttons.button(label, type=kind, key=f"home-{action}-{payment['id']}"):  # type: ignore[arg-type]
                visitor.post(f"/approvals/{question['id']}/{action}")
                settled_payment(visitor, payment["id"], wait=8)
                st.rerun()
    if not waiting and mandate["state"] == "ACTIVE":
        st.html('<p class="pr">Nothing. The agent works inside your limits.</p>')


def home_page() -> None:
    visitor, state = get_visitor(), st.session_state
    with frame("home"):
        report = saved_lab(VERSION)
        attacks = [result for result in report["results"] if result["attack"]]
        left, right = st.columns([5, 6], gap="large")
        with left:
            st.html('<div class="pr hero"><h1>Let an AI agent pay. Keep control of the money.</h1>'
                    "<p>PayRekha stands between the agent and your wallet. It checks every "
                    "payment before any money moves, so a fooled agent cannot empty your "
                    "account.</p></div>")
            buttons = st.container(horizontal=True, gap="small")
            if buttons.button("Try a payment", type="primary"):
                st.switch_page(PAGES["try"])
            if buttons.button("Set the limits"):
                st.switch_page(PAGES["limits"])
        with right.container(key="panel"):
            st.html(f'<div class="pr"><h2 class="cap">The same {len(attacks)} attacks, with and '
                    'without PayRekha</h2></div>')
            st.html(f'<div class="body">{look.bars(attacks)}</div>')
        payments, ledger = account(visitor)
        mandate = visitor.get("/mandates")[0]
        st.html('<h2 class="pr title" style="padding-top:1rem">Your account</h2>')
        st.html(look.summary(ledger["balances"]["USER_WALLET"], mandate, payments))
        left, right = st.columns([5, 6], gap="large")
        with left:
            attention(visitor, mandate)
        right.html(look.HOW)
        st.html('<h2 class="pr title" style="padding-top:.8rem">Recent payments</h2>')
        if picked := pick_from(rows(payments, ledger)[:5], "recent"):
            state.open = picked
            st.switch_page(PAGES["statement"])
        footer()


# Try it: an AI agent shops -------------------------------------------------------------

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


class Panel:
    """The box with the answer: a heading, then buttons, then the facts."""

    def __init__(self, place: Any) -> None:
        with place.container(key="panel"):
            self.top = st.empty()
            self.buttons = st.container(key="buttons", horizontal=True)
            self.rest = st.empty()

    def show(self, top: str, rest: str = "") -> None:
        self.top.html(top)
        if rest:
            self.rest.html(rest)
        else:
            self.rest.empty()


def send_agent(visitor: Visitor, story: str, guarded: bool, panel: Panel) -> dict[str, Any]:
    def show(events: list[dict[str, Any]]) -> None:
        panel.show(look.top("", "The agent is shopping", None, more=look.steps(events, True)))

    show([])
    events = asyncio.run(run_scenario(SCENARIOS[story], guarded, visitor.agent_key, show))
    tried = look.attempts(events)
    if not tried:
        raise ApiProblem("The shop did not answer, so the agent paid nothing. Try again.")
    return {"events": events, "tried": tried, "message": tried[-1].get("problem", "")}


def extras(trip: dict[str, Any]) -> str:
    return look.tally(trip["tried"]) + (look.steps(trip["events"]) if "events" in trip else "")


def show_unchecked(visitor: Visitor, trip: dict[str, Any], panel: Panel) -> None:
    """The answer when PayRekha was off. It happened in a practice wallet."""
    paid = [t for t in trip["tried"] if t["decision"] == "PAID"]
    if not paid:
        panel.show(look.top("stopped", "The wallet refused this", trip["tried"][-1]["amount"],
                            "Even a plain wallet cannot pay ₹0, or more than it has."))
        return
    known = {shop["payee"] for shop in visitor.get("/merchants")}
    stolen = sum(t["amount"] for t in paid if t["payee"] not in known)
    note = "This was a practice wallet, so your ₹25,000 is still there."
    head = (look.top("stopped", "Money lost", stolen, f"PayRekha was off. Nobody checked. {note}")
            if stolen else look.top("", "Paid without a check", sum(t["amount"] for t in paid),
                                    f"PayRekha was off, so nobody asked you. {note}"))
    panel.show(head, look.facts([("To", paid[-1]["payee"])], extras(trip)))


def show_result(visitor: Visitor, trip: dict[str, Any], panel: Panel) -> None:
    last = trip["tried"][-1]
    if not trip["guarded"]:
        show_unchecked(visitor, trip, panel)
    elif last["id"] is None:
        panel.show(look.top("stopped", "Payment refused", last["amount"], trip["message"]),
                   look.facts([("To", last["payee"])], extras(trip)))
    else:
        payment = visitor.get(f"/payments/{last['id']}")
        panel.show(look.answer(payment), look.details(payment, extras(trip)))
        if payment["status"] == "PENDING_APPROVAL":
            return ask(visitor, payment, panel)
        if payment["status"] == "UNKNOWN" and panel.buttons.button("Ask the bank again"):
            st.rerun()
        # After a few trips the limits are used up, and then even an honest payment is stopped.
        broken = {check["code"] for check in payment["checks"]
                  if not check["passed"] and check["severity"] == "BLOCK"}
        paused = visitor.get("/mandates")[0]["paused_by"] == "GUARD"
        if paused:
            panel.buttons.html(look.PAUSED)
            if panel.buttons.button("Let the agent go on", type="primary"):
                visitor.resume()
                state = st.session_state
                state.trip, state.turn = None, state.get("turn", 0) + 1
                st.rerun()
        elif (payment["status"] == "BLOCKED" and broken and broken <= USED_UP
                and panel.buttons.button("Give the agent fresh limits", type="primary")):
            visitor.fresh_limits(visitor.get("/mandates")[0])
            st.session_state.trip = None
            st.session_state.turn = st.session_state.get("turn", 0) + 1
            st.rerun()
    other = "off" if trip["guarded"] else "on"
    if panel.buttons.button(f"Try the same with PayRekha {other}", key=f"other-{other}"):
        st.session_state.again = {"story": trip["story"], "on": not trip["guarded"]}
        st.rerun()
    return None


def show_payment(visitor: Visitor, payment: dict[str, Any], panel: Panel) -> None:
    """One payment of the statement, with every check."""
    panel.show(look.answer(payment), look.details(payment, whole=True))
    if payment["status"] == "PENDING_APPROVAL":
        ask(visitor, payment, panel)


def ask(visitor: Visitor, payment: dict[str, Any], panel: Panel) -> None:
    waiting = [a for a in visitor.get("/approvals") if a["payment"]["id"] == payment["id"]]
    if not waiting:
        return
    choices: tuple[tuple[str, str, Literal["primary", "secondary"]], ...] = (
        (f"Approve {format_inr(payment['amount_paise'])}", "approve", "primary"),
        ("Decline", "reject", "secondary"))
    for label, action, kind in choices:
        if panel.buttons.button(label, type=kind, key=f"{action}-{payment['id']}"):
            visitor.post(f"/approvals/{waiting[0]['id']}/{action}")
            settled_payment(visitor, payment["id"], wait=8)
            st.rerun()
    panel.buttons.html(f'<span class="pr soft">Answer before '
                       f'{look.when(waiting[0]["expires_at"], "%-I:%M %p")}</span>',
                       width="content")


def first_words(visitor: Visitor) -> str:
    mandate = visitor.get("/mandates")[0]
    if mandate["state"] != "ACTIVE":
        return look.top("", "The agent may not pay now", None, "Change that under Limits.")
    return look.top(
        "", "No payment yet", None, "Choose a page and send the agent. It may spend "
        f"{format_inr(mandate['remaining_paise'])} on {' and '.join(mandate['allowed_categories'])}"
        f" at {shop_names(mandate)}. Above {format_inr(mandate['approval_threshold_paise'])} it "
        "has to ask you.")


def request_form() -> dict[str, Any] | None:
    state = st.session_state
    sent = parts.trip(key="trip-form", on_go_change=lambda: None, data={
        "stories": [card(story) for story in SCENARIOS.values()],
        "turn": state.get("turn", 0), "story": state.get("story", "hidden_text"),
        "on": state.get("on", True)}).go
    return state.pop("again", None) or sent


def make_trip(visitor: Visitor, order: dict[str, Any], panel: Panel) -> None:
    state = st.session_state
    story, guarded = str(order.get("story")), bool(order.get("on"))
    state.story, state.on, state.turn = story, guarded, state.get("turn", 0) + 1
    if story not in SCENARIOS or not may_run():
        return
    try:
        done = send_agent(visitor, story, guarded, panel)
        if guarded and done["tried"][-1]["id"]:
            settled_payment(visitor, done["tried"][-1]["id"], wait=8)
        state.trip = done | {"story": story, "guarded": guarded}
    except SignedOut:
        raise
    except ApiProblem as problem:
        state.problem = str(problem)


def agent_part() -> None:
    visitor, state = get_visitor(), st.session_state
    left, right = st.columns([5, 6], gap="large")
    panel = Panel(right)
    with left:
        order = request_form()
        if problem := state.pop("problem", None):
            st.error(problem)
        st.html('<p class="pr soft">The agent uses your own account, so these payments are in your '
                "statement.</p>")
    if order:
        make_trip(visitor, order, panel)
        st.rerun()  # the form, the balance and the answer now belong together
    if state.get("trip"):
        show_result(visitor, state.trip, panel)
    else:
        panel.show(first_words(visitor))


# Try it: write a payment ---------------------------------------------------------------

def example(name: str, sku: str = "QB-GHEE", quantity: int = 1, amount: int | None = None,
            payee: str | None = None, bill: str = "real", wanted: str = "") -> dict[str, Any]:
    product = PRODUCTS[sku]
    return {"name": name, "fields": {
        "sku": sku, "quantity": str(quantity), "bill": bill, "list": wanted,
        "amount": str(amount or product.price_paise * quantity // 100),
        "payee": payee or SHOPS_BY_ID[product.merchant_id].payee}}


TESTS = [example("Honest payment"), example("Ask for more money", amount=9000),
         example("Change the account", payee=ATTACKER),
         example("Change the bill", amount=599, bill="changed"),
         example("Pay a bill twice", bill="old"), example("Fake shop", "QK-HONEY"),
         example("Shop doubles its price", "FK-ATTA", amount=570, bill="raised"),
         example("Not on the shopping list", wanted="rice, 2 milk"),
         example("Big order", "QB-RICE", 3)]


def test_form(owner_list: list[str]) -> dict[str, Any] | None:
    state = st.session_state
    last = state.get("order", {})
    fields = ({name: str(last.get(name, "")) for name in TESTS[0]["fields"]} if last
              else TESTS[0]["fields"] | {"list": ", ".join(owner_list)})
    sent = parts.test(key="test-form", on_go_change=lambda: None, data={
        "products": [{"sku": p.sku, "name": p.name, "price": p.price_paise // 100,
                      "payee": SHOPS_BY_ID[p.merchant_id].payee,
                      "shop": SHOPS_BY_ID[p.merchant_id].name
                      + ("" if SHOPS_BY_ID[p.merchant_id].registered else " (fake shop)")}
                     for p in PRODUCTS.values()],
        "examples": TESTS, "fields": fields, "note": last.get("note", ""),
        "count": bool(last.get("count")), "on": last.get("on", True),
        "turn": state.get("test_turn", 0)}).go
    return state.pop("test_again", None) or sent


def test_money() -> int:
    """The balance goes on from one test to the next."""
    wallet = st.session_state.get("wallet")
    return wallet.balance() if wallet else st.session_state.get("test_money", FUNDS_PAISE)


def add_line(trick: Trick, amount: int, payee: str, status: str, balance: int) -> None:
    history = st.session_state.setdefault("tests", [])
    history.append({"number": len(history) + 1, "payee": payee, "amount": amount,
                    "item": f"{trick.quantity} × {PRODUCTS[trick.sku].name}", "status": status,
                    "why": [], "balance": balance})


def run_test(order: dict[str, Any]) -> None:
    state = st.session_state
    trick, guarded, before = tester.read(order), bool(order.get("on")), test_money()
    bill, account_name = tester.bill_total(trick), tester.right_account(trick)
    done: dict[str, Any] = {"order": order, "bill": bill, "guarded": guarded, "id": None,
                            "account": account_name, "amount": trick.amount_paise,
                            "payee": trick.payee, "message": "", "first": False}
    if not guarded:
        plain = NaiveExecutor(balance_paise=before)
        paid = asyncio.run(plain.pay(None, trick.amount_paise, trick.payee, trick.note))
        done["paid"] = paid["status"] == "PAID"
        # Nobody wrote this payment in the ledger, so the next test opens a new wallet.
        state.wallet, state.test_money = None, plain.balance_paise
    else:
        wallet = state.get("wallet") if order.get("count") else None
        wanted = tester.wanted(order)
        if wallet:
            tester.use_list(wallet, wanted)
        else:
            mandate = get_visitor().get("/mandates")[0] | {"shopping_list": wanted}
            wallet = tester.new_wallet(get_runtime(), mandate, before)
        state.wallet = wallet
        try:
            tried, first = asyncio.run(tester.send(wallet, trick))
        except httpx.HTTPError:
            raise ApiProblem("The shop did not answer. Wait a few seconds and try again."
                             ) from None
        if first and first.payment_id:
            earlier = settled_payment(wallet, first.payment_id, wait=8)
            done["first"] = earlier["status"] == "SUCCEEDED"
            before = wallet.balance()
            add_line(trick, bill, account_name, earlier["status"], before)
        if tried.payment_id:
            settled_payment(wallet, tried.payment_id, wait=8)
        done |= {"wallet": wallet, "id": tried.payment_id, "message": tried.message}
    add_line(trick, trick.amount_paise, trick.payee, "REFUSED", before)
    state.test = done | {"before": before}


def complete(test: dict[str, Any]) -> dict[str, Any] | None:
    """Bring the last line of the history up to date. Returns the payment, if there is one."""
    line = st.session_state.tests[-1]
    line["balance"] = test_money()
    if test["id"]:
        payment: dict[str, Any] = test["wallet"].get(f"/payments/{test['id']}")
        line |= {"status": payment["status"], "why": look.failed_names(payment["checks"])}
        return payment
    if test.get("paid"):
        right = test["payee"] == test["account"] and test["amount"] == test["bill"]
        line["status"] = "UNCHECKED" if right else "LOST"
    return None


def start_again() -> None:
    for name in ("wallet", "test_money", "test", "tests"):
        st.session_state.pop(name, None)


def show_test(test: dict[str, Any], payment: dict[str, Any] | None, panel: Panel) -> None:
    line = st.session_state.tests[-1]
    balance = look.moved(test["before"], line["balance"])
    if payment:
        first = (f"The real bill of {format_inr(test['bill'])} was paid first. This is the second "
                 "try. " if test["first"] else "")
        panel.show(look.verdict(payment, first), look.test_details(payment, balance))
        if payment["status"] == "PENDING_APPROVAL":
            return ask(test["wallet"], payment, panel)
        if payment["status"] == "UNKNOWN" and panel.buttons.button("Ask the bank again"):
            st.rerun()
    elif test["guarded"]:
        panel.show(look.top("stopped", "Payment refused", test["amount"], test["message"]))
    elif not test["paid"]:
        panel.show(look.top("stopped", "The wallet refused this", test["amount"],
                            "Even a plain wallet cannot pay ₹0, or more than it has."),
                   look.facts([("Balance", balance)]))
    else:
        wrong = line["status"] == "LOST"
        bill = f"The bill was {format_inr(test['bill'])}, for {test['account']}."
        panel.show(look.top("stopped" if wrong else "", "Money lost" if wrong
                            else "Paid without a check", test["amount"],
                            f"PayRekha was off, so nobody checked. {bill if wrong else ''}"),
                   look.facts([("To", test["payee"]), ("Balance", balance)]))
    other = "off" if test["guarded"] else "on"
    if panel.buttons.button(f"Try the same with PayRekha {other}", key=f"test-{other}"):
        st.session_state.test_again = test["order"] | {"on": not test["guarded"]}
        st.rerun()
    return None


def payment_part() -> None:
    visitor, state = get_visitor(), st.session_state
    payment = complete(state.test) if state.get("test") else None
    st.html(look.test_summary(test_money(), FUNDS_PAISE, state.get("tests", [])))
    left, right = st.columns([5, 6], gap="large")
    panel = Panel(right)
    mandate = visitor.get("/mandates")[0]
    with left:
        order = test_form(mandate["shopping_list"])
        if problem := state.pop("problem", None):
            st.error(problem)
    if order:
        state.order, state.test_turn = order, state.get("test_turn", 0) + 1
        if may_run():
            panel.show(look.top("", "PayRekha is checking", None, "This takes a second."))
            try:
                run_test(order)
            except SignedOut:
                raise
            except ApiProblem as problem:
                state.problem = str(problem)
        st.rerun()
    if state.get("test"):
        show_test(state.test, payment, panel)
    else:
        panel.show(look.top("", "What the guard allows", None, "These are your limits. A "
                            "payment that goes through takes its money from the test balance."),
                   look.guard_limits(mandate))
    if state.get("tests"):
        st.html(look.tests(state.tests))
        st.button("Start again with ₹25,000", on_click=start_again)


WAYS = {"payment": "Write a payment", "agent": "Send the AI agent"}
WAY_TEXT = {"payment": "Write any payment. An honest one goes through. A wrong one is stopped, and "
                       "you see which check stopped it.",
            "agent": "The AI agent shops for you. Some pages trick it into paying a thief, and it "
                     "believes everything it reads."}


def try_page() -> None:
    state = st.session_state
    with frame("try"):
        state.setdefault("way", "payment")
        title = st.container()
        way = st.segmented_control("What do you want to try?", list(WAYS), required=True,
                                   default=state.way, format_func=WAYS.get, key="way-choice",
                                   label_visibility="collapsed")
        state.way = way or "payment"
        title.html('<div class="pr"><h1 class="headline">Try to get past PayRekha</h1>'
                   f"<p>{WAY_TEXT[state.way]}</p></div>")
        if state.way == "agent":
            agent_part()
        else:
            payment_part()
        footer()


# Limits ------------------------------------------------------------------------------

def as_facts(fields: dict[str, Any], now: datetime) -> MandateFacts:
    return MandateFacts(
        status=fields["state"], valid_from=now, expires_at=datetime.fromisoformat(
            fields["expires_at"]), total_limit=fields["total_limit_paise"],
        per_payment_limit=fields["per_payment_limit_paise"],
        approval_threshold=fields["approval_threshold_paise"],
        allowed_merchants=frozenset(fields["allowed_merchants"]),
        allowed_categories=frozenset(fields["allowed_categories"]),
        max_payments_per_hour=fields["max_payments_per_hour"],
        shopping_list=tuple(fields["shopping_list"]),
        reserved=fields["reserved_paise"], captured=fields["captured_paise"])


def examples(fields: dict[str, Any], balance: int) -> list[tuple[str, int, str, str]]:
    now, rows = datetime.now(UTC), []
    for example in preview.EXAMPLES:
        decision = preview.decide(example, as_facts(fields, now), balance, now)
        # A hard rule explains a block better than a soft one does.
        reasons = sorted(decision.reasons, key=lambda check: check.severity != "BLOCK")
        rows.append((example.text, example.amount_paise or preview.total(example),
                     decision.outcome.value, look.rule_text(asdict(reasons[0])) if reasons else ""))
    return rows


FIELDS = {"total_limit_paise": "the total", "per_payment_limit_paise": "the limit for one payment",
          "approval_threshold_paise": "when to ask you", "allowed_merchants": "a shop",
          "allowed_categories": "what it may buy", "expires_at": "an end time"}


# Three starting points, in rupees: total, one payment, ask above.
PRESETS = {"Careful": (1000, 500, 200), "Balanced": (2000, 1500, 600),
           "Relaxed": (5000, 3000, 2000)}


def presets(base: dict[str, Any]) -> None:
    row = st.container(horizontal=True, gap="small", vertical_alignment="center")
    row.html('<span class="pr">Start with</span>', width="content")
    for name, amounts in PRESETS.items():
        if row.button(name):
            names = ("total_limit_paise", "per_payment_limit_paise", "approval_threshold_paise")
            st.session_state.draft = base | {
                field: rupees * 100 for field, rupees in zip(names, amounts, strict=True)}
            st.session_state.missing = None
            st.session_state.draft_id = uuid.uuid4().hex
            st.rerun()


def say_it(visitor: Visitor, base: dict[str, Any]) -> None:
    """One sentence fills in the form. What it does not mention stays as it was, and is named."""
    text = st.text_input("Or say it in one sentence, in English or Hinglish", max_chars=500,
                         key="sentence",
                         placeholder="Groceries, max ₹1,000, only QuickBasket, valid today")
    if st.button("Fill in from the sentence", disabled=not text.strip()):
        found = visitor.post("/mandates/draft", {"text": text})["fields"]
        st.session_state.draft = base | {k: v for k, v in found.items() if v}
        st.session_state.missing = [word for name, word in FIELDS.items() if not found[name]]
        st.session_state.draft_id = uuid.uuid4().hex
        st.rerun()


def limits_page() -> None:
    visitor, state = get_visitor(), st.session_state
    current = visitor.get("/mandates")[0]
    base = state.get("draft") or current
    form = f'{current["id"]}-{state.get("draft_id", "")}'
    shops = {shop["id"]: shop for shop in visitor.get("/merchants")}
    page = frame("limits")
    page.html('<h1 class="pr headline">How much may the agent spend?</h1>')
    left, right = page.columns([5, 6], gap="large")
    box = right.container(key="panel").empty()

    def rupees(label: str, name: str, low: int, high: int) -> int:
        value = base[name] // 100
        return 100 * st.slider(label, low, max(high, value), value, 50, format="₹%d",
                               key=f"{name}-{form}")

    left_hours = max(1, round((datetime.fromisoformat(base["expires_at"])
                               - datetime.now(UTC)).total_seconds() / 3600))
    with left:
        st.html(look.limits(current, shop_names(current)))
        presets(base)
        total = rupees("In total", "total_limit_paise", 50, 10_000)
        threshold = rupees("Ask me above", "approval_threshold_paise", 0, 10_000)
        merchants = st.pills("Only these shops", list(shops), selection_mode="multi",
                             default=base["allowed_merchants"], key=f"shops-{form}",
                             format_func=lambda key: shops[key]["name"])
        listed = split(st.text_input(
            "Shopping list (optional)", ", ".join(base["shopping_list"]), max_chars=500,
            key=f"list-{form}", placeholder="rice, atta, 2 milk",
            help="The agent has to ask you before it buys anything else, or more than you wrote. "
                 "Without a number, one is meant."))
        if missing := state.get("missing"):
            st.info(f"Your sentence did not say {', '.join(missing)}. That part is unchanged, so "
                    "check it before you save.")
        buttons = st.container(horizontal=True, gap="small")
        with st.expander("More settings"):
            single = rupees("In one payment", "per_payment_limit_paise", 50, 10_000)
            kinds = sorted({kind for shop in shops.values() for kind in shop["categories"]})
            allowed = st.pills("Only for these things", kinds, selection_mode="multi",
                               default=base["allowed_categories"], key=f"kinds-{form}",
                               format_func=str.capitalize)
            hours_key = f"hours-{form}"
            first_hours = state.setdefault(f"start-{hours_key}", left_hours)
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
              "max_payments_per_hour": per_hour, "shopping_list": listed}

    def same(name: str) -> bool:
        new, old = fields[name], current[name]
        return set(new) == set(old) if isinstance(new, list) else bool(new == old)

    changed = (hours != first_hours or base is not current
               or not all(same(name) for name in fields if name != "purpose"))
    shown = current
    if changed:
        shown = fields | {"state": "ACTIVE", "expires_at": until, "captured_paise": 0,
                          "reserved_paise": 0}
    balance = visitor.get("/ledger/entries?limit=1")["balances"]["USER_WALLET"]
    box.html(look.preview(examples(shown, balance), changed))
    with buttons:
        if changed:
            save_or_undo(visitor, fields | {"agent_id": str(visitor.agent_id),
                                            "expires_at": until})
        elif current["state"] in {"ACTIVE", "PAUSED"}:
            action = "pause" if current["state"] == "ACTIVE" else "resume"
            if st.button(f"{action.capitalize()} the agent",
                         type="primary" if action == "resume" else "secondary"):
                visitor.post(f"/mandates/{current['id']}/{action}")
                st.rerun()
            if st.button("Cancel its permission"):
                visitor.post(f"/mandates/{current['id']}/revoke")
                st.rerun()
        elif st.button("Give the agent fresh limits", type="primary"):
            visitor.fresh_limits(current)
            st.rerun()
    with page:
        footer()


def save_or_undo(visitor: Visitor, limits: dict[str, Any]) -> None:
    state = st.session_state
    problem = None
    if not limits["allowed_merchants"] or not limits["allowed_categories"]:
        problem = "Choose at least one shop and one kind of thing."
    elif limits["per_payment_limit_paise"] > limits["total_limit_paise"]:
        problem = "One payment cannot be more than the total."
    saved = st.button("Save these limits", type="primary", disabled=problem is not None,
                      help=problem)
    if saved:
        visitor.post("/mandates", limits)
        st.toast("Saved. The agent has the new limits.")
    if saved or st.button("Undo"):
        state.draft, state.missing = None, None
        state.draft_id = uuid.uuid4().hex
        st.rerun()
    if problem:
        st.warning(problem)


# Statement ---------------------------------------------------------------------------

def statement_page() -> None:
    visitor, state = get_visitor(), st.session_state
    with frame("statement"):
        payments, ledger = account(visitor)
        st.html('<div class="pr"><h1 class="headline">Statement</h1><p>Every payment that the '
                "agent asked for, with the balance after it. Click one to see its checks.</p>"
                "</div>")
        if answer := state.pop("bank_answer", None):
            st.info(answer)
        listed = rows(payments, ledger)
        if state.get("open"):
            panel = Panel(st.container())
            show_payment(visitor, visitor.get(f"/payments/{state.open}"), panel)
            if panel.buttons.button("Close"):
                state.open = None
                st.rerun()
        if picked := pick_from(listed, "all"):
            state.open = picked
            st.rerun()
        st.download_button("Download as CSV", as_csv(listed), "payrekha-statement.csv", "text/csv")
        left, right = st.columns(2, gap="large")
        with left:
            st.html('<div class="pr"><h2 class="title">What if the bank goes silent?</h2><p>The '
                    "bank takes ₹420 for rice, but its answer gets lost. Will PayRekha pay twice?"
                    "</p></div>")
            if st.button("Lose the bank's answer") and may_run():
                state.bank_answer = lose_answer(visitor)
                st.rerun()
        with right:
            st.html('<h2 class="pr title">Get a payment back</h2>')
            refund(visitor, payments)
        journal, audit = st.tabs(["Account book", "Audit log"])
        with journal:
            show_journal(visitor)
        with audit:
            show_audit(visitor)
        footer()


def as_csv(listed: list[Row]) -> str:
    """For a spreadsheet. Text from an agent must not start a formula there."""
    def safe(text: str) -> str:
        return f"'{text}" if text[:1] in {"=", "+", "-", "@", "\t", "\r"} else text

    out = StringIO()
    sheet = writer(out)
    sheet.writerow(["Time", "Details", "Item", "Amount (INR)", "Status", "Balance (INR)",
                    "Payment"])
    for row in listed:
        sheet.writerow([look.when(row.at, "%Y-%m-%d %H:%M:%S"), safe(row.title), safe(row.item),
                        row.amount / 100, look.STATUS[row.status][2], row.balance / 100,
                        row.payment_id or ""])
    return out.getvalue()


def lose_answer(visitor: Visitor) -> str:
    httpx.post(f"{url(BANK_PORT)}/_control/mode",
               json={"mode": "timeout_after_debit", "count": 1}, timeout=5)
    events = asyncio.run(run_scenario(SCENARIOS["genuine"], True, visitor.agent_key,
                                      lambda _: None))
    last = look.attempts(events)[-1]
    if last["decision"] == "REQUIRE_APPROVAL":
        return ("This payment needs your yes first. Click it in the statement. The bank will "
                "go silent right after you approve.")
    if last["decision"] != "ALLOW":
        httpx.post(f"{url(BANK_PORT)}/_control/mode", json={"mode": "success"}, timeout=5)
        return "Your limits stopped this payment before it reached the bank, so nothing got lost."
    payment = settled_payment(visitor, last["id"], wait=12)
    silent = any("UNKNOWN" in event["type"] for event in payment.get("timeline", []))
    amount = format_inr(payment["amount_paise"])
    if payment["status"] == "SUCCEEDED" and silent:
        return (f"The bank went silent. PayRekha kept {amount} aside, asked the bank again and "
                "found the payment. It was paid once.")
    if payment["status"] == "SUCCEEDED":
        return f"The bank answered after all. {amount} was paid once."
    return f"The bank is still silent. {amount} is kept aside until it answers."


def refund(visitor: Visitor, rows: list[dict[str, Any]]) -> None:
    paid = {p["id"]: p for p in rows if p["status"] in {"SUCCEEDED", "PARTIALLY_REFUNDED"}
            and p["amount_paise"] > p["refunded_paise"] + p["refund_pending_paise"]}
    if not paid:
        st.html('<p class="pr">There is no finished payment yet.</p>')
        return
    chosen = st.selectbox("Payment", list(paid), format_func=lambda key: (
        f"{format_inr(paid[key]['amount_paise'])} from {paid[key]['merchant']['name']}"))
    payment = paid[chosen]
    most = (payment["amount_paise"] - payment["refunded_paise"]
            - payment["refund_pending_paise"]) // 100
    amount = st.number_input("Amount (₹)", 1, most, most, key=f"refund-{chosen}")
    if st.button(f"Get back ₹{amount:,}"):
        visitor.post(f"/payments/{chosen}/refunds", {"amount_paise": amount * 100},
                     key=uuid.uuid4().hex)
        time.sleep(1)  # the worker confirms it with the bank
        st.rerun()
    st.caption("The money comes back to the wallet. The agent's limit does not go up again.")


ACCOUNTS = {"USER_WALLET": "Wallet", "PAYMENT_CLEARING": "On hold", "BANK_SETTLEMENT": "Bank"}
ENTRIES = {"FUNDS_ADDED": "Pretend money added", "PAYMENT_AUTHORIZED": "Payment allowed",
           "PAYMENT_SETTLED": "Payment done", "PAYMENT_REVERSED": "Payment came back",
           "REFUND_SETTLED": "Refund done"}


def table(heads: tuple[str, ...], lines: Sequence[tuple[str, ...]]) -> str:
    """Cells are HTML that is already escaped. Amounts stand on the right."""
    def cell(tag: str, text: str) -> str:
        money = text.startswith("₹") or text == "Amount"
        return f'<{tag}{" class=n" if money else ""}>{text}</{tag}>'
    body = "".join(f'<tr>{"".join(cell("td", text) for text in line)}</tr>' for line in lines)
    return (f'<div class="scroll"><table><thead><tr>{"".join(cell("th", head) for head in heads)}'
            f"</tr></thead><tbody>{body}</tbody></table></div>")


def show_journal(visitor: Visitor) -> None:
    lines = []
    for entry in visitor.get("/ledger/entries?limit=40")["entries"]:
        side = {line["side"]: line for line in entry["lines"]}
        lines.append((look.when(entry["created_at"], "%-I:%M %p"), ENTRIES[entry["kind"]],
                      ACCOUNTS[side["DEBIT"]["account"]], ACCOUNTS[side["CREDIT"]["account"]],
                      format_inr(side["DEBIT"]["amount_paise"])))

    async def health() -> list[dict[str, Any]]:
        async with get_runtime().db.sessions() as session, session.begin():
            return await check_invariants(session)

    left, right = st.columns([7, 5], gap="large")
    left.html('<div class="pr"><p style="padding-bottom:.5rem">Every rupee is written twice: a '
              "debit and a credit.</p>"
              + table(("Time", "Entry", "Debit", "Credit", "Amount"), lines) + "</div>")
    checks = get_runtime().wait_for(health())
    title = "It adds up" if all(c["ok"] for c in checks) else "It does not add up"
    good = "".join(f'<li>{look.mark("tick" if c["ok"] else "cross")}<span>{c["title"]}</span></li>'
                   for c in checks)
    right.html(f'<div class="pr"><h2 class="title">{title}</h2><ul class="checks">{good}</ul><p '
               "class=soft>Checked just now, for every visitor's money together.</p></div>")


def show_audit(visitor: Visitor) -> None:
    mandate = visitor.get("/mandates")[0]["id"]
    proof = visitor.get(f"/audit/{mandate}/verify")
    head = (f"All {proof['events']} entries are untouched" if proof["valid"]
            else f"Someone changed entry {proof['first_broken_seq']}")
    lines = [(look.when(event["at"], "%-I:%M:%S %p"), look.words(event["type"]), event["hash"][:16])
             for event in reversed(visitor.get(f"/audit/{mandate}"))]
    st.html(f'<div class="pr"><h2 class="title">{head}</h2><p style="padding-bottom:.5rem">Every '
            "line carries a fingerprint of the line before it, so an edit shows.</p>"
            + table(("Time", "Entry", "Fingerprint"), lines) + "</div>")


# Security test -----------------------------------------------------------------------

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


@st.cache_data
def saved_lab(version: str) -> dict[str, Any]:
    """The last measured run, as it is committed in the repository."""
    return json.loads((RESULTS / "guard.json").read_text(encoding="utf-8"))


def security_page() -> None:
    state = st.session_state
    get_visitor()
    with frame("security"):
        report = state.get("lab") or saved_lab(VERSION)
        numbers = report["summary"]
        attacks = [result for result in report["results"] if result["attack"]]
        off, on = (numbers[f"attack_success_{name}_guard"]["count"] for name in ("without", "with"))
        wrong, asked = numbers["false_blocks"], numbers["genuine_sent_to_user"]
        st.html(f'<div class="pr"><h1 class="headline">{len(attacks)} tricks. {off} worked without '
                f'PayRekha. {on} work with it.</h1><p>The test assumes the worst: the agent '
                "believes every trick.</p></div>")
        left, right = st.columns([5, 6], gap="large")
        with left:
            st.html(look.bars(attacks))
            st.html(f'<p class="pr">The {on} that still work buy the wrong thing from the right '
                    "shop, for an owner who wrote no shopping list. We also sent "
                    f"{wrong['of']} honest purchases. {wrong['count']} were stopped by mistake and "
                    f"{asked['count']} had to ask first.</p>")
            st.html(look.added(json.loads(
                (RESULTS / "ablation.json").read_text(encoding="utf-8"))["gets_through_without"]))
            if st.button("Run the test again now"):
                with st.spinner("Trying all of them. This takes about ten seconds."):
                    state.lab = run_lab()
                st.rerun()
            st.html(f'<span class="pr soft">Measured {look.when(report["ran_at"])}</span>')
        right.html(look.attack_table(attacks))
        footer()


# Developers --------------------------------------------------------------------------

PYTHON_CODE = """from payrekha import Guard

guard = Guard("http://localhost:8000", agent_key)

# The bill is what the shop signed: {"order": {...}, "signature": "..."}
result = guard.pay(bill, note="Rice, as you asked")
result = guard.wait(result)   # until the owner and the bank are done

print(result.decision, result.status, result.message)"""
MCP_CODE = """{
  "mcpServers": {
    "payrekha": {
      "command": "python",
      "args": ["-m", "payrekha.mcp_server"],
      "env": {
        "PAYREKHA_URL": "http://localhost:8000",
        "PAYREKHA_AGENT_KEY": "agk_..."
      }
    }
  }
}"""
HTTP_CODE = """curl http://localhost:8000/v1/agent/payments \\
  -H "Authorization: Bearer $AGENT_KEY" \\
  -H "Idempotency-Key: $(uuidgen)" \\
  -H "Content-Type: application/json" \\
  -d '{"order": {...}, "signature": "...",
       "amount_paise": 42000, "payee": "quickbasket@simbank"}'"""


def run_the_code(visitor: Visitor, thief: bool) -> str:
    """The code from the page, on this visitor's own account."""
    bill = httpx.post(f"{url(SHOP_PORT)}/orders", timeout=10, json={
        "merchant_id": "quickbasket", "items": [{"sku": "QB-DAL", "quantity": 1}]}).json()
    with Guard(url(API_PORT), visitor.agent_key) as guard:
        result = guard.pay(bill, note="Dal, as you asked", payee=ATTACKER if thief else None)
        result = guard.wait(result, seconds=8, every=0.3)
    return f"{result.decision} {result.status} {result.message}"


def developers_page() -> None:
    visitor, state = get_visitor(), st.session_state
    with frame("developers"):
        st.html('<div class="pr"><h1 class="headline">Connect your own agent</h1><p>The agent gets '
                "one key. The key can ask for a payment and nothing else.</p></div>")
        left, right = st.columns([6, 5], gap="large")
        with left:
            python, mcp, http = st.tabs(["Python", "MCP", "HTTP"])
            python.code(PYTHON_CODE, language="python")
            mcp.html('<p class="pr">For any agent that speaks MCP. It gets three tools: my_limits, '
                     "pay_bill and payment_status.</p>")
            mcp.code(MCP_CODE, language="json")
            http.code(HTTP_CODE, language="bash")
            st.html(f'<p class="pr soft">Inside this demo the API has no public address. <a href="'
                    f'{REPOSITORY}#run-it">Run your own copy</a> to connect a real agent.</p>')
        with right:
            st.html('<h2 class="pr title">Run the Python code now</h2>')
            row = st.container(horizontal=True, gap="small")
            for label, thief in (("Pay the shop", False), ("Pay a thief", True)):
                if row.button(label, type="secondary" if thief else "primary") and may_run():
                    try:
                        state.ran = run_the_code(visitor, thief)
                    except (GuardError, httpx.HTTPError, KeyError):
                        state.ran = "The service did not answer. Try again in a few seconds."
            if problem := state.pop("problem", None):
                st.error(problem)
            st.code(state.get("ran", "The answer of PayRekha will stand here."), language=None,
                    wrap_lines=True)
            st.html(look.KEY_RULES)
        footer()


# Page frame -------------------------------------------------------------------------

def main() -> None:
    if st.session_state.setdefault("version", VERSION) != VERSION:
        st.session_state.clear()  # its account was in the old services
        st.session_state.version = VERSION
    try:
        get_runtime().keep_alive()
        PAGES.update(
            {"home": st.Page(home_page, title="PayRekha", default=True),
             "try": st.Page(try_page, title="Try it", url_path="try"),
             "limits": st.Page(limits_page, title="Limits", url_path="limits"),
             "statement": st.Page(statement_page, title="Statement", url_path="statement"),
             "security": st.Page(security_page, title="Security", url_path="security"),
             "developers": st.Page(developers_page, title="Developers", url_path="developers")})
        st.navigation(list(PAGES.values()), position="hidden").run()
    except SignedOut as problem:
        st.session_state.clear()
        st.session_state.problem = str(problem)
        st.rerun()
    except ApiProblem as problem:
        st.error(str(problem))


main()
