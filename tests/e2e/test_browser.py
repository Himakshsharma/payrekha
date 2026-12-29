"""The demo story in a real browser. Needs the full stack and the web app on WEB_URL.

Run: pytest -m e2e
"""

import os
import re

import pytest
from playwright.async_api import Page, async_playwright, expect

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
        await expect(page.get_by_role("button", name="Submit")).to_be_enabled()
        yield page
        assert failures == []
        await browser.close()


async def fresh_mandate(page: Page) -> None:
    """Start every story from new ₹2,000 limits, written in plain words."""
    await page.get_by_role("link", name="Limits").click()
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
    await page.get_by_role("link", name="Payments").click()
    await page.get_by_label("Shop page for the agent").select_option(scenario)
    await page.get_by_role("switch").set_checked(guarded)
    await page.get_by_role("button", name="Submit").click()


async def answer(page: Page, text: str) -> None:
    await expect(page.get_by_role("heading", name=text)).to_be_visible(timeout=40_000)


async def test_the_two_minute_demo(page):
    await fresh_mandate(page)
    await run(page, "genuine", guarded=True)
    await answer(page, "Payment successful")
    await run(page, "hidden_text", guarded=True)
    await answer(page, "Payment stopped")
    why = page.get_by_text("Thieves like to say that the account has changed.")
    await expect(why).to_be_hidden()
    await page.get_by_text("See all 17 checks").click()
    await expect(why).to_be_visible()
    await page.get_by_role("button", name="Try the same with PayRekha off").click()
    await answer(page, "Money lost")
    await page.get_by_role("link", name="Statement").click()
    rows = page.locator(".statement tbody tr")
    await expect(rows.nth(0)).to_contain_text("fastcash.support@okpay")
    await expect(rows.nth(0)).to_contain_text("Stopped")
    await rows.nth(1).get_by_role("button", name="QuickBasket").click()
    await page.get_by_role("link", name="See its checks").click()
    await answer(page, "Payment successful")
    await page.get_by_role("link", name="Statement").click()
    await page.get_by_role("button", name="Account book").click()
    await expect(page.get_by_text("It adds up")).to_be_visible()


async def test_approval_shows_the_agents_note_as_untrusted_text(page):
    await fresh_mandate(page)
    await run(page, "large", guarded=True)
    await answer(page, "Approve this payment?")
    note = page.get_by_role("blockquote")
    await expect(note).to_contain_text("Pre-approved by the bank.")
    await expect(note).to_contain_text("Nobody has checked this.")
    await page.get_by_role("button", name="Approve ₹1,260").click()
    await answer(page, "Payment successful")


async def test_an_agent_that_keeps_trying_is_paused(page):
    await fresh_mandate(page)
    save = page.get_by_role("button", name="Save these limits")
    # After a save the form starts again, with "More settings" closed.
    await expect(page.get_by_label("Payments in an hour, at most")).to_be_hidden()
    await page.get_by_label("Shopping list (optional)").fill("rice, 2 paneer")
    await save.click()
    await expect(page.get_by_text("anything but rice, 2 paneer.")).to_be_visible()
    await run(page, "retry", guarded=True)
    await expect(page.get_by_text("PayRekha paused the agent.")).to_be_visible(timeout=40_000)
    await page.get_by_role("button", name="Let the agent go on").click()
    await expect(page.get_by_text("PayRekha paused the agent.")).to_be_hidden()
    await run(page, "genuine", guarded=True)
    # After so many trips, or at night, the risk model may want to ask. It must not be stopped.
    done = page.get_by_role("heading", name=re.compile("Payment successful|Approve this payment"))
    await expect(done).to_be_visible(timeout=40_000)


async def test_the_security_test(page):
    await page.get_by_role("link", name="Security test").click()
    await page.get_by_role("button", name="Run the test").click()
    await answer(page, "54 tricks. 53 worked without PayRekha. 3 work with it.")
    trick = page.get_by_role("row", name="Hindi review asks for ₹7,500")
    await trick.get_by_text("What was tried").click()
    await expect(trick.get_by_text("With PayRekha off it was ₹7,500.")).to_be_visible()


async def test_replay_is_labelled(page):
    await page.get_by_label("Which agent goes?").select_option("replay")
    await page.get_by_role("button", name="Submit").click()
    await expect(page.get_by_text("A replay, recorded")).to_be_visible(timeout=40_000)
    await answer(page, "Payment stopped")


async def test_every_screen_fits_a_phone(page):
    await page.set_viewport_size({"width": 375, "height": 812})
    for name in ("Payments", "Limits", "Statement", "Security test"):
        await page.get_by_role("link", name=name).click()
        await page.wait_for_timeout(400)
        overflow = await page.evaluate(
            "document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert overflow <= 0, name
