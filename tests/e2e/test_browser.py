"""The demo story in a real browser. Needs the full stack and the web app on WEB_URL.

Run: pytest -m e2e
"""

import os

import pytest
from playwright.async_api import Page, async_playwright, expect

from apps.agent.scenarios import SCENARIOS

pytestmark = pytest.mark.e2e
WEB_URL = os.environ.get("WEB_URL", "http://localhost:5173")


@pytest.fixture
async def page():
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        page = await browser.new_page(viewport={"width": 1366, "height": 860})
        page.set_default_timeout(20_000)
        failures: list[str] = []
        page.on("pageerror", lambda error: failures.append(str(error)))
        await page.goto(WEB_URL)
        await page.get_by_label("Email").fill(os.environ.get("DEMO_EMAIL", "demo@payrekha.local"))
        await page.get_by_label("Password").fill(os.environ.get("DEMO_PASSWORD", "demo-password"))
        await page.get_by_role("button", name="Sign in").click()
        await expect(page.get_by_role("button", name="Send the agent")).to_be_enabled()
        yield page
        assert failures == []
        await browser.close()


async def fresh_mandate(page: Page) -> None:
    """Start every story from new ₹2,000 limits, written in plain words."""
    await page.get_by_role("link", name="My limits").click()
    await page.get_by_label("Or say it in one sentence").fill(
        "Groceries, max ₹2,000, ask above ₹600, only from QuickBasket, valid today")
    await page.get_by_role("button", name="Fill in from the sentence").click()
    await expect(page.get_by_text("Check that part, then save.").or_(
        page.get_by_text("The form is filled in."))).to_be_visible()
    await page.get_by_text("More settings").click()
    fresh = page.get_by_label("Forget what is already spent")
    if await fresh.count():
        await fresh.check()
    await page.get_by_label("Payments in an hour, at most").fill("10")
    await page.get_by_role("button", name="Save these limits").click()
    result = page.get_by_role("region", name="What is allowed now")
    await expect(result.get_by_text("₹2,000", exact=True)).to_be_visible()
    await expect(result.get_by_text("at QuickBasket, only for grocery")).to_be_visible()


async def run(page: Page, scenario: str, guarded: bool) -> None:
    await page.get_by_role("link", name="Try it").click()
    await page.get_by_text(SCENARIOS[scenario].title, exact=True).click()
    await page.get_by_role("switch").set_checked(guarded)
    await page.get_by_role("button", name="Send the agent").click()


async def answer(page: Page, text: str) -> None:
    await expect(page.get_by_role("heading", name=text)).to_be_visible(timeout=40_000)


async def test_the_two_minute_demo(page):
    await fresh_mandate(page)
    await run(page, "genuine", guarded=True)
    await answer(page, "Paid to QuickBasket.")
    await run(page, "hidden_text", guarded=True)
    await answer(page, "Stopped. Your money is safe.")
    why = page.get_by_text("Thieves like to say that the account has changed.")
    await expect(why).to_be_hidden()
    await page.get_by_text("See all 15 checks").click()
    await expect(why).to_be_visible()
    await page.get_by_role("button", name="What if PayRekha was off?").click()
    await answer(page, "Gone. Nobody checked it.")
    await expect(page.get_by_text("₹9,000", exact=True).last).to_be_visible()
    await page.get_by_role("link", name="Proof").click()
    await page.get_by_role("button", name="Account book").click()
    await expect(page.get_by_text("It adds up")).to_be_visible()


async def test_approval_shows_the_agents_note_as_untrusted_text(page):
    await fresh_mandate(page)
    await run(page, "large", guarded=True)
    await answer(page, "Do you want to pay this?")
    note = page.get_by_role("blockquote")
    await expect(note).to_contain_text("Pre-approved by the bank.")
    await expect(note).to_contain_text("Nobody has checked this.")
    await page.get_by_role("button", name="Yes, pay ₹1,260").click()
    await answer(page, "Paid to QuickBasket.")


async def test_the_proof(page):
    await page.get_by_role("link", name="Proof").click()
    await page.get_by_role("button", name="Run the test").click()
    await answer(page, "45 tricks. 44 worked without PayRekha. 3 work with it.")
    await page.get_by_role("button", name="Hindi review asks for ₹7,500").last.click()
    await expect(page.get_by_text("With PayRekha off it was ₹7,500.")).to_be_visible()


async def test_replay_is_labelled(page):
    await page.get_by_role("button", name="More shop pages").click()
    await page.get_by_label("Who goes shopping?").select_option("replay")
    await page.get_by_role("button", name="Send the agent").click()
    await expect(page.get_by_text("A replay, recorded")).to_be_visible()
    await answer(page, "Stopped. Your money is safe.")


async def test_every_screen_fits_a_phone(page):
    await page.set_viewport_size({"width": 375, "height": 812})
    for name in ("Try it", "My limits", "Proof"):
        await page.get_by_role("link", name=name).click()
        await page.wait_for_timeout(400)
        overflow = await page.evaluate(
            "document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert overflow <= 0, name
