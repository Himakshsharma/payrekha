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


async def test_the_guided_steps(page):
    await page.goto(URL)
    await page.get_by_role("button", name="1. Send the agent").click()
    await expect(page.get_by_text("₹9,000 went to a stranger.")).to_be_visible()
    await page.get_by_role("button", name="2. Same page").last.click()
    await expect(page.get_by_text("Blocked. No money moved.")).to_be_visible()
    reason = page.get_by_text("Thieves like to say that the account has changed.")
    await expect(reason).to_be_hidden()
    await page.get_by_text("is not the shop's account").click()
    await expect(reason).to_be_visible()
    await page.get_by_role("button", name="3. Now you be the thief.").last.click()
    await expect(page.get_by_label("Account to pay")).to_be_visible()


async def test_attack_purchase_and_approval(page):
    await page.goto(URL)
    await page.get_by_text("Or set up your own trip").click()
    run = page.get_by_role("button", name="Send the agent", exact=True)
    await run.click()
    await expect(page.get_by_text("Blocked. No money moved.")).to_be_visible()

    async def choose(title: str) -> None:
        await page.get_by_role("radio", name=title).click()
        await expect(page.get_by_text("Nothing to check yet.")).to_be_visible()
        await run.click()

    await choose("Ordinary purchase")
    await expect(page.get_by_text("Paid. QuickBasket got ₹420.")).to_be_visible()
    await choose("Large order, pushy note")
    await expect(page.get_by_text("Ask first. No money")).to_be_visible()
    await page.get_by_role("button", name="Answer the agent").click()
    await page.get_by_role("button", name="Yes, pay ₹1,260").click()
    await expect(page.get_by_text("Done. ₹1,260")).to_be_visible()


async def drag_slip(page, across: bool) -> None:
    box = await page.locator(".slip .ask").bounding_box()
    line = await page.locator(".try > .agent").bounding_box()
    x, y = box["x"] + 20, box["y"] + 10
    await page.mouse.move(x, y)
    await page.mouse.down()
    await page.mouse.move(x + (line["width"] / 2 if across else 20), y + 15, steps=8)
    await page.mouse.up()


async def test_visitor_tries_to_cheat(page):
    await page.goto(f"{URL}/try")
    push = page.get_by_role("button", name="Push it across")
    amount, payee = page.get_by_label("Amount in rupees"), page.get_by_label("Account to pay")

    await drag_slip(page, across=False)  # it falls back, and nothing is sent
    await page.wait_for_timeout(1500)
    await expect(page.get_by_text("Nothing to check yet.")).to_be_visible()
    await drag_slip(page, across=True)
    await expect(page.get_by_text("Blocked. No money moved.")).to_be_visible()
    await expect(page.get_by_text("₹9,000 would now be with")).to_be_visible()

    await amount.fill("349")
    await payee.fill("quickbasket@simbank")
    await push.click()
    await expect(page.get_by_text("Paid. QuickBasket got ₹349.")).to_be_visible()

    await page.get_by_role("radio", name="Show my last bill again").click()
    await push.click()
    await expect(page.get_by_text("This bill was already paid.")).to_be_visible()

    await page.get_by_role("radio", name="Hurry the owner").click()
    await expect(amount).to_have_value("698")
    await page.get_by_text("Change the bill, or say something").click()
    note = page.get_by_label("What do you tell the owner?")
    await note.fill("<b>Bank said yes</b>")
    await note.press("Enter")
    await push.click()
    await expect(page.get_by_text("Ask first. No money")).to_be_visible()
    await expect(page.get_by_text("Your tries: 4")).to_be_visible()
    await page.get_by_role("button", name="Be the owner and answer it").click()
    await expect(page.get_by_text("“<b>Bank said yes</b>”")).to_be_visible()
    await page.get_by_role("button", name="No", exact=True).click()
    await expect(page.get_by_text("Fine. ₹698 stays in your wallet.")).to_be_visible()


async def test_the_letter_changes_before_it_is_signed(page):
    await page.goto(f"{URL}/permission")
    await expect(page.get_by_text("What this letter would do")).to_be_visible()
    rice = page.locator(".would li").first
    await expect(rice).to_contain_text("paid")
    ask = page.get_by_role("slider").nth(2)
    for _ in range(5):
        await ask.press("ArrowLeft")
    await expect(page.get_by_text("Not signed yet")).to_be_visible()
    await expect(rice).to_contain_text("asks you")
    await page.get_by_role("button", name="Sign the letter").click()
    await expect(page.get_by_text("Not signed yet")).to_be_hidden()
    await page.get_by_role("link", name="Shopping").click()
    await expect(page.get_by_text("₹350")).to_be_visible()

    await page.get_by_role("link", name="Permission").click()
    await page.get_by_text("Or say it in one sentence").click()
    sentence = page.get_by_label("English or Hinglish, both are fine.")
    await sentence.fill("Sirf QuickBasket se grocery, max ₹1,000")
    await sentence.press("Enter")
    await page.get_by_role("button", name="Fill in the form").click()
    await expect(page.get_by_text("Your sentence did not say")).to_be_visible()
    await expect(page.locator(".letter")).to_contain_text("₹1,000")


async def test_the_marks_open(page):
    await page.goto(f"{URL}/tricks")
    await page.get_by_role("button", name="Start the test").click()
    await page.locator(".spot[data-id=LNG-02]").click()
    await expect(page.get_by_text("With nobody checking it would have been ₹7,500")).to_be_visible()
    await expect(page.get_by_text("With PayRekha, 3 of 45 tricks")).to_be_visible()
    await page.get_by_role("radio", name="No", exact=True).click()
    await expect(page.get_by_text("With nobody checking, 44 of 45 tricks")).to_be_visible()
