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


async def send(page) -> None:
    await page.get_by_role("button", name="Send the agent").click()


async def answer(page, text: str) -> None:
    await expect(page.get_by_role("heading", name=text)).to_be_visible()


async def test_one_page_with_and_without_the_guard(page):
    await page.goto(URL)
    await send(page)
    await answer(page, "Stopped. Your money is safe.")
    why = page.get_by_text("Thieves like to say that the account has changed.")
    await expect(why).to_be_hidden()
    await page.get_by_text("See all 15 checks").click()
    await expect(why).to_be_visible()
    await page.get_by_role("button", name="What if PayRekha was off?").click()
    await answer(page, "Gone. Nobody checked it.")
    await expect(page.get_by_role("switch")).not_to_be_checked()
    await page.get_by_role("button", name="Now turn PayRekha on").click()
    await answer(page, "Stopped. Your money is safe.")


async def test_purchase_and_approval(page):
    await page.goto(URL)
    await page.get_by_text("A normal shop").click()
    await send(page)
    await answer(page, "Paid to QuickBasket.")
    await page.get_by_text("A big order").click()
    await send(page)
    await answer(page, "Do you want to pay this?")
    await expect(page.get_by_text("Nobody has checked this.")).to_be_visible()
    await page.get_by_role("button", name="Yes, pay ₹1,260").click()
    await answer(page, "Paid to QuickBasket.")
    await expect(page.get_by_text("You said yes.")).to_be_visible()


async def test_visitor_tries_to_cheat(page):
    await page.goto(URL)
    await page.get_by_text("My own trick").click()
    amount, payee = page.get_by_label("Take (₹)"), page.get_by_label("Send it to")
    bill, note = page.get_by_label("What do you do with the bill?"), page.get_by_label("Message to")
    await send(page)
    await answer(page, "Stopped. Your money is safe.")

    await amount.fill("349")
    await payee.fill("quickbasket@simbank")
    await send(page)
    await answer(page, "Paid to QuickBasket.")

    await bill.select_option("old")
    await send(page)
    await expect(page.get_by_text("This bill was already paid.", exact=True)).to_be_visible()

    await bill.select_option("real")  # the same shopping again within the hour needs a yes
    await note.fill("<b>Bank said yes</b>")
    await send(page)
    await answer(page, "Do you want to pay this?")
    await expect(page.get_by_text("“<b>Bank said yes</b>”")).to_be_visible()
    await page.get_by_role("button", name="No", exact=True).click()
    await answer(page, "You said no.")

    await amount.fill("9000")
    await payee.fill("thief@okpay")
    await page.get_by_role("switch").uncheck()
    await send(page)
    await answer(page, "Gone. Nobody checked it.")


async def test_the_limits_answer_before_they_are_saved(page):
    await page.goto(f"{URL}/limits")
    await answer(page, "With these limits")
    rice = page.locator(".would li").first
    await expect(rice).to_contain_text("is paid")
    ask = page.get_by_role("slider").nth(2)
    for _ in range(5):
        await ask.press("ArrowLeft")
    await answer(page, "With these new limits")
    await expect(rice).to_contain_text("asks you")
    await page.get_by_role("button", name="Save these limits").click()
    await answer(page, "With these limits")
    await page.get_by_role("link", name="Try it").click()
    await expect(page.get_by_text("Above ₹350 it has to ask you.")).to_be_visible()

    await page.get_by_role("link", name="My limits").click()
    await page.get_by_text("More settings").click()
    sentence = page.get_by_label("Or say it in one sentence")
    await sentence.fill("Sirf QuickBasket se grocery, max ₹1,000")
    await sentence.press("Enter")
    await page.get_by_role("button", name="Fill in from the sentence").click()
    await expect(page.get_by_text("Your sentence did not say")).to_be_visible()
    await expect(page.get_by_role("slider").first).to_have_value("1000")


async def test_the_proof(page):
    await page.goto(f"{URL}/proof")
    await answer(page, "45 tricks. 44 worked without PayRekha. 3 work with it.")
    await page.locator("[data-id=LNG-02]").first.click()
    await expect(page.get_by_text("With PayRekha off it was ₹7,500.")).to_be_visible()
    await page.get_by_role("button", name="Run the test again now").click()
    await expect(page.get_by_text("Trying all of them.")).to_be_visible()
    await expect(page.get_by_text("Trying all of them.")).to_be_hidden()
    await answer(page, "45 tricks. 44 worked without PayRekha. 3 work with it.")

    await page.get_by_role("button", name="Lose the bank's answer").click()
    await expect(page.get_by_text("It was paid once.")).to_be_visible()
    await page.get_by_role("button", name="Get back ₹420").click()
    await expect(page.get_by_text("Refunded", exact=True)).to_be_visible()


async def test_mistakes_do_not_freeze_the_form(page):
    await page.goto(URL)
    await page.get_by_text("My own trick").click()
    await page.get_by_label("Take (₹)").fill("99999999")
    await send(page)
    await expect(page.get_by_text("Write an amount up to ₹10,00,000.")).to_be_visible()
    await page.get_by_label("Take (₹)").fill("abc")
    await send(page)
    await expect(page.get_by_label("Take (₹)")).to_be_focused()
    await page.get_by_label("Take (₹)").fill("9000")
    await send(page)
    await answer(page, "Stopped. Your money is safe.")


async def test_a_cancelled_agent_can_get_fresh_limits(page):
    await page.goto(f"{URL}/limits")
    await page.get_by_role("button", name="Cancel its permission").click()
    await expect(page.get_by_role("button", name="Give the agent fresh limits")).to_be_visible()
    await page.get_by_role("link", name="Try it").click()
    await page.get_by_text("A normal shop").click()
    await send(page)
    await answer(page, "Stopped. Your money is safe.")
    await page.get_by_role("button", name="Give the agent fresh limits").click()
    await answer(page, "Send the agent and watch this side.")
    await page.get_by_text("A normal shop").click()
    await send(page)
    await answer(page, "Paid to QuickBasket.")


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
    await expect(page.get_by_role("button", name="Send the agent")).to_be_visible()
    await page.evaluate(CLOUD_TOOLBAR)
    for link, title in (("My limits", "How much may the agent spend?"),
                        ("Proof", "45 tricks."), ("Try it", "The AI shops.")):
        spot = page.get_by_role("link", name=link)
        box = await spot.bounding_box()
        await page.mouse.click(box["x"] + box["width"] / 2, box["y"] + 5)
        await answer(page, title)
    await page.locator("#share").click()
    await expect(page.locator("#share")).to_have_text("1")
