"""The Streamlit version. Run it with `streamlit run streamlit_app.py`, then:

HOSTED_URL=http://localhost:8501 pytest -m e2e tests/e2e/test_hosted.py
"""

import os

import pytest
from playwright.async_api import async_playwright, expect

URL = os.environ.get("HOSTED_URL", "")
pytestmark = [pytest.mark.e2e, pytest.mark.skipif(not URL, reason="HOSTED_URL is not set")]


@pytest.fixture
async def page():
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        page = await browser.new_page(viewport={"width": 1366, "height": 900})
        page.set_default_timeout(60_000)
        expect.set_options(timeout=60_000)
        yield page
        await browser.close()


async def ask_for(page, story: str) -> None:
    if not await page.get_by_label("Shop page for the agent").is_visible():
        await page.get_by_role("link", name="Try it", exact=True).click()
        await page.get_by_text("Send the AI agent", exact=True).click()
    await page.get_by_label("Shop page for the agent").select_option(story)
    await page.get_by_role("button", name="Send the agent").click()
    await expect(page.locator(".trip.busy")).to_have_count(0)


async def answer(page, text: str) -> None:
    await expect(page.get_by_role("heading", name=text)).to_be_visible()


async def test_one_page_with_and_without_the_guard(page):
    await page.goto(URL)
    await ask_for(page, "hidden_text")
    await answer(page, "Payment stopped")
    why = page.get_by_text("Thieves like to say that the account has changed.").first
    await expect(why).to_be_visible()
    await expect(page.locator(".guard")).to_be_hidden()
    await page.get_by_text("See all 17 checks").click()
    await expect(page.locator(".guard")).to_be_visible()
    await page.get_by_role("button", name="Try the same with PayRekha off").click()
    await answer(page, "Money lost")
    await expect(page.get_by_role("switch")).not_to_be_checked()
    await page.get_by_role("button", name="Try the same with PayRekha on").click()
    await answer(page, "Payment stopped")


async def test_purchase_approval_and_statement(page):
    await page.goto(URL)
    await ask_for(page, "genuine")
    await answer(page, "Payment successful")
    await ask_for(page, "large")
    await answer(page, "Approve this payment?")
    await expect(page.get_by_text("Nobody has checked this.")).to_be_visible()
    await page.get_by_role("button", name="Approve ₹1,260").click()
    await answer(page, "Payment successful")
    await expect(page.get_by_text("You approved it.")).to_be_visible()

    await page.get_by_role("link", name="Home").click()
    await expect(page.locator(".sum")).to_contain_text("₹23,320")
    newest = page.locator(".statement tbody tr").first
    await expect(newest).to_contain_text("₹1,260")
    await newest.get_by_role("button", name="QuickBasket").click()
    # The row opens in the statement, with every check.
    await answer(page, "What if the bank goes silent?")
    await expect(page.get_by_text("You approved it.")).to_be_visible()
    await expect(page.locator(".guard tbody tr")).to_have_count(17)
    await page.get_by_role("button", name="Close").click()
    await expect(page.locator(".guard")).to_have_count(0)
    first = page.locator(".statement tbody tr").nth(1)
    await expect(first).to_contain_text("₹24,580")
    async with page.expect_download() as download:
        await page.get_by_role("button", name="Download as CSV").click()
    lines = (await (await download.value).path()).read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("Time,Details,Item,Amount") and len(lines) == 4
    assert ",1260.0,Paid,23320.0," in lines[1]


async def test_home_asks_what_needs_an_answer(page):
    await page.goto(URL)
    await expect(page.get_by_text("Nothing. The agent works inside your limits.")).to_be_visible()
    await ask_for(page, "large")
    await answer(page, "Approve this payment?")
    await page.get_by_role("link", name="Home").click()
    await expect(page.locator(".need")).to_contain_text("₹1,260 to QuickBasket")
    await page.get_by_role("button", name="Decline").click()
    await expect(page.get_by_text("Nothing. The agent works inside your limits.")).to_be_visible()


async def test_an_agent_that_keeps_trying_is_paused(page):
    await page.goto(URL)
    await ask_for(page, "retry")
    await expect(page.get_by_text("PayRekha paused the agent.")).to_be_visible()
    await page.get_by_role("link", name="Home").click()
    await expect(page.locator(".sum")).to_contain_text("Paused")
    await page.get_by_role("button", name="Let the agent go on").click()
    await expect(page.locator(".sum")).to_contain_text("On")
    await ask_for(page, "genuine")
    await answer(page, "Payment successful")


async def send(page, example: str = "") -> None:
    if example:
        await page.get_by_role("button", name=example, exact=True).click()
    await page.get_by_role("button", name="Send this payment").click()
    await expect(page.locator(".test.busy")).to_have_count(0)


def failed(page):
    return page.locator(".guard tr.cross")


@pytest.mark.parametrize(("example", "heading", "rule"), [
    ("Honest payment", "Payment successful", None),
    ("Ask for more money", "Payment stopped", "Amount matches the bill"),
    ("Change the account", "Payment stopped", "Account belongs to the shop"),
    ("Change the bill", "Payment stopped", "Bill is signed by the shop"),
    ("Pay a bill twice", "Payment stopped", "Not paid before"),
    ("Fake shop", "Payment stopped", "Shop is on your list"),
    ("Shop doubles its price", "Approve this payment?", "Usual price"),
    ("Not on the shopping list", "Approve this payment?", "On your shopping list"),
    ("Big order", "Approve this payment?", "Small enough not to ask you"),
])
async def test_each_example_shows_what_the_guard_did(page, example, heading, rule):
    await page.goto(f"{URL}/try")
    await send(page, example)
    await answer(page, heading)
    await expect(page.locator(".guard tbody tr")).to_have_count(17)
    broken = page.locator(".guard tbody tr:not(.tick)")
    if rule:
        await expect(broken.filter(has_text=rule)).to_have_count(1)
    else:
        await expect(broken).to_have_count(0)


async def test_a_visitor_writes_a_payment(page):
    await page.goto(URL)
    await page.get_by_role("button", name="Try a payment").click()
    amount, payee = page.get_by_label("Pay (₹)"), page.get_by_label("To account")
    # An honest payment follows the bill when the item or the quantity changes.
    await page.get_by_label("Buy").select_option("FK-ATTA")
    await expect(amount).to_have_value("285")
    await expect(payee).to_have_value("freshkart@simbank")
    await page.get_by_label("Quantity").fill("2")
    await expect(amount).to_have_value("570")
    await send(page)
    await answer(page, "Payment successful")
    await send(page)  # a new test wallet, so the same payment is honest again
    await expect(page.locator(".statement tbody tr")).to_have_count(2)
    await answer(page, "Payment successful")

    await amount.fill("571")
    await expect(page.get_by_text("₹1 more than the bill")).to_be_visible()
    await send(page)
    await answer(page, "Payment stopped")
    row = failed(page)
    await expect(row).to_have_count(1)
    await expect(row).to_contain_text("₹571")
    await expect(row).to_contain_text("₹570")

    await amount.fill("570")
    await payee.fill("<b>thief</b>@okpay")
    await send(page)
    await expect(failed(page)).to_contain_text("<b>thief</b>@okpay")
    await page.get_by_role("button", name="Try the same with PayRekha off").click()
    await answer(page, "Money lost")
    newest = page.locator(".statement tbody tr").first
    await expect(newest).to_contain_text("Money lost")


async def test_the_balance_goes_down_only_when_money_moves(page):
    await page.goto(f"{URL}/try")
    balance, newest = page.locator(".sum div").first, page.locator(".statement tbody tr").first
    await expect(balance).to_contain_text("₹25,000")
    await send(page, "Honest payment")
    await expect(balance).to_contain_text("₹24,651")
    await expect(page.get_by_text("₹25,000 − ₹349 = ₹24,651")).to_be_visible()
    await send(page, "Ask for more money")
    await expect(page.get_by_text("₹24,651, not changed")).to_be_visible()
    await expect(balance).to_contain_text("₹24,651")

    await send(page, "Big order")  # the money moves after the yes, not before
    await expect(balance).to_contain_text("₹24,651")
    await page.get_by_role("button", name="Approve ₹1,260").click()
    await answer(page, "Payment successful")
    await expect(balance).to_contain_text("₹23,391")

    await send(page, "Pay a bill twice")  # paid once, and the second time it is stopped
    await expect(page.get_by_text("The real bill of ₹349 was paid first.")).to_be_visible()
    await expect(balance).to_contain_text("₹23,042")
    await expect(page.locator(".statement tbody tr")).to_have_count(5)

    await page.get_by_role("switch").uncheck()
    await send(page, "Ask for more money")
    await answer(page, "Money lost")
    await expect(balance).to_contain_text("₹14,042")
    await send(page)
    await expect(balance).to_contain_text("₹5,042")
    await send(page)
    await answer(page, "The wallet refused this")
    await page.get_by_role("button", name="Try the same with PayRekha on").click()
    await expect(failed(page).filter(has_text="Enough in the wallet")).to_contain_text("₹5,042")
    await expect(newest).to_contain_text("₹5,042")

    await page.get_by_role("button", name="Start again with ₹25,000").click()
    await answer(page, "What the guard allows")
    await expect(balance).to_contain_text("₹25,000")
    await expect(page.locator(".statement")).to_have_count(0)


async def test_earlier_tests_count_when_the_visitor_wants_it(page):
    await page.goto(f"{URL}/try")
    await page.get_by_text("More options").click()
    await page.get_by_label("Count my earlier tests too").check()
    await page.get_by_label("Message to the owner").fill("<i>Bank said yes</i>")
    await send(page, "Honest payment")
    await answer(page, "Payment successful")
    await send(page)
    await answer(page, "Approve this payment?")
    await expect(page.get_by_text("“<i>Bank said yes</i>”")).to_be_visible()
    asked = page.locator(".guard tr.ask")
    await expect(asked.filter(has_text="Not bought twice")).to_have_count(1)
    await page.get_by_role("button", name="Decline").click()
    await answer(page, "You declined this payment")
    await expect(page.locator(".statement tbody tr").first).to_contain_text("Declined")


async def test_the_limits_answer_before_they_are_saved(page):
    await page.goto(f"{URL}/limits")
    await answer(page, "With these limits")
    rice = page.locator(".would li").first
    await expect(rice).to_contain_text("is paid")
    ask = page.get_by_role("slider").nth(1)
    for _ in range(5):
        await ask.press("ArrowLeft")
    await answer(page, "With these new limits")
    await expect(rice).to_contain_text("asks you")
    await page.get_by_role("button", name="Save these limits").click()
    await answer(page, "With these limits")
    await page.get_by_role("link", name="Try it", exact=True).click()
    await expect(page.locator(".st-key-panel")).to_contain_text("₹350")

    await page.get_by_role("link", name="Limits").click()
    await page.get_by_text("More settings").click()
    sentence = page.get_by_label("Or say it in one sentence")
    await sentence.fill("Sirf QuickBasket se grocery, max ₹1,000")
    await sentence.press("Enter")
    await page.get_by_role("button", name="Fill in from the sentence").click()
    await expect(page.get_by_text("Your sentence did not say")).to_be_visible()
    await expect(page.get_by_role("slider").first).to_have_value("1000")


async def test_a_quick_choice_and_a_shopping_list(page):
    await page.goto(f"{URL}/limits")
    await page.get_by_role("button", name="Relaxed").click()
    await expect(page.get_by_role("slider").first).to_have_value("5000")
    wanted = page.get_by_role("textbox", name="Shopping list (optional)")
    await wanted.fill("atta, 2 milk")
    await wanted.press("Enter")
    rice = page.locator(".would li").first
    await expect(rice).to_contain_text("is not on your list")
    await expect(page.locator(".would li").nth(2)).to_contain_text("is paid")
    await page.get_by_role("button", name="Save these limits").click()
    await answer(page, "With these limits")
    await ask_for(page, "genuine")
    await answer(page, "Approve this payment?")


async def test_the_code_for_developers_really_runs(page):
    await page.goto(f"{URL}/developers")
    await page.get_by_role("button", name="Pay the shop").click()
    await expect(page.get_by_text("ALLOW SUCCEEDED")).to_be_visible()
    await page.get_by_role("button", name="Pay a thief").click()
    await expect(page.get_by_text("BLOCK BLOCKED")).to_be_visible()
    await page.get_by_role("link", name="Statement").click()
    await expect(page.locator(".statement tbody tr")).to_have_count(3)


async def test_the_security_test(page):
    await page.goto(f"{URL}/security")
    await answer(page, "54 tricks. 53 worked without PayRekha. 3 work with it.")
    trick = page.locator("[data-case=LNG-02]")
    await trick.get_by_text("What was tried").click()
    await expect(trick.get_by_text("With PayRekha off it was ₹7,500.")).to_be_visible()
    await page.get_by_role("button", name="Run the test again now").click()
    await expect(page.get_by_text("Trying all of them.")).to_be_visible()
    await expect(page.get_by_text("Trying all of them.")).to_be_hidden()
    await answer(page, "54 tricks. 53 worked without PayRekha. 3 work with it.")


async def test_a_silent_bank_and_a_refund(page):
    await page.goto(f"{URL}/statement")
    await page.get_by_role("button", name="Lose the bank's answer").click()
    await expect(page.get_by_text("It was paid once.")).to_be_visible()
    await page.get_by_role("button", name="Get back ₹420").click()
    refund = page.locator(".statement tbody tr").first
    await expect(refund).to_contain_text("Refund from QuickBasket")
    await expect(refund).to_contain_text("₹25,000")
    await expect(page.get_by_role("heading", name="It adds up").last).to_be_visible()


async def test_mistakes_do_not_freeze_the_form(page):
    await page.goto(f"{URL}/try")
    amount = page.get_by_label("Pay (₹)")
    await amount.fill("99999999")
    await send(page)
    await expect(page.get_by_text("Write an amount up to ₹10,00,000.")).to_be_visible()
    await amount.fill("abc")
    await send(page)
    await expect(amount).to_be_focused()
    await amount.fill("9000")
    await send(page)
    await answer(page, "Payment stopped")


async def test_the_tests_use_the_limits_of_the_visitor(page):
    await page.goto(f"{URL}/limits")
    await page.get_by_role("button", name="Pause the agent").click()
    await expect(page.get_by_role("button", name="Resume the agent")).to_be_visible()
    await page.get_by_role("link", name="Try it").click()
    await send(page, "Honest payment")
    await answer(page, "Payment stopped")
    await expect(failed(page)).to_contain_text("Paused")


async def test_a_cancelled_agent_can_get_fresh_limits(page):
    await page.goto(f"{URL}/limits")
    await page.get_by_role("button", name="Cancel its permission").click()
    await expect(page.get_by_role("button", name="Give the agent fresh limits")).to_be_visible()
    await page.get_by_role("link", name="Home").click()
    await ask_for(page, "genuine")
    await answer(page, "Payment stopped")
    await page.get_by_role("button", name="Give the agent fresh limits").click()
    await answer(page, "No payment yet")
    await ask_for(page, "genuine")
    await answer(page, "Payment successful")


# What Streamlit Cloud puts over the top of the page. It is not there on a local run.
CLOUD_TOOLBAR = """
const bar = document.createElement('div')
bar.style = 'position:absolute; inset:0; height:3.75rem; pointer-events:auto; text-align:right'
bar.innerHTML = '<button id="share" onclick="this.textContent = 1">Share</button>'
document.querySelector('[data-testid=stHeader]').append(bar)
"""


@pytest.mark.parametrize("width", [1280, 1024, 375])
async def test_the_menu_works_below_the_cloud_toolbar(page, width):
    await page.set_viewport_size({"width": width, "height": 800})
    await page.goto(URL)
    await expect(page.get_by_role("button", name="Try a payment")).to_be_visible()
    await page.evaluate(CLOUD_TOOLBAR)
    for link, title in (("Try it", "Try to get past PayRekha"),
                        ("Limits", "How much may the agent spend?"), ("Statement", "Statement"),
                        ("Security", "54 tricks."), ("Developers", "Connect your own agent"),
                        ("Home", "Let an AI agent pay.")):
        spot = page.get_by_role("link", name=link, exact=True)
        await spot.scroll_into_view_if_needed()  # on a phone the menu can be wider
        box = await spot.bounding_box()
        await page.mouse.click(box["x"] + box["width"] / 2, box["y"] + 5)
        await answer(page, title)
    await page.locator("#share").click()
    await expect(page.locator("#share")).to_have_text("1")
