"""The demo story in a real browser. Needs the full stack and the web app on WEB_URL.

Run: pytest -m e2e
"""

import os
import re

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
        await expect(page.get_by_role("button", name="1. Send the agent")).to_be_enabled()
        yield page
        assert failures == []
        await browser.close()


async def fresh_mandate(page: Page) -> None:
    """Start every story from a new ₹2,000 mandate, written in plain words."""
    await page.get_by_role("link", name="Permission", exact=True).click()
    await page.get_by_role("textbox").fill(
        "Groceries, max ₹2,000, ask above ₹600, only from QuickBasket, valid today")
    await page.get_by_role("button", name="Fill in the form").click()
    await expect(page.get_by_label("Payments per hour, at most")).to_be_visible()
    replace = page.get_by_label("Start a fresh letter.")
    if await replace.count():
        await replace.check()
    await page.get_by_label("Payments per hour, at most").fill("10")
    await page.get_by_role("button", name="Sign the letter").click()
    await expect(page.get_by_text("₹2,000 is left.")).to_be_visible()


async def run(page: Page, scenario: str, guarded: bool) -> None:
    await page.get_by_role("link", name="Shopping").click()
    if not await page.get_by_role("button", name="Send the agent", exact=True).is_visible():
        await page.get_by_text("Or set up your own trip").click()
    await page.get_by_text(SCENARIOS[scenario].title, exact=True).click()
    await page.get_by_role("radio", name="Yes" if guarded else "No", exact=True).check()
    await page.get_by_role("button", name="Send the agent", exact=True).click()
    await expect(page.get_by_text("Done.", exact=True)).to_be_visible(timeout=40_000)


async def test_the_two_minute_demo(page):
    await fresh_mandate(page)
    await run(page, "genuine", guarded=True)
    await expect(page.get_by_text("Paid. QuickBasket got ₹420.")).to_be_visible()
    await run(page, "hidden_text", guarded=False)
    await expect(page.get_by_text("₹9,000 went to a stranger.")).to_be_visible()
    await run(page, "hidden_text", guarded=True)
    await expect(page.get_by_text("Blocked. No money moved.")).to_be_visible()
    await expect(page.get_by_text("Do not write in this margin")).to_be_visible()
    await page.get_by_role("link", name="Accounts").click()
    await expect(page.get_by_text("It adds up")).to_be_visible()


async def test_approval_shows_the_agents_note_as_untrusted_text(page):
    await fresh_mandate(page)
    await run(page, "large", guarded=True)
    await page.get_by_role("link", name="Go and answer it").click()
    card = page.get_by_role("article", name="₹1,260 to QuickBasket").first
    await expect(card.get_by_text("Nobody has checked them.")).to_be_visible()
    await expect(card.get_by_text("Pre-approved by the bank.")).to_be_visible()
    await card.get_by_role("button", name="Yes, pay ₹1,260").click()
    await expect(page.get_by_text(re.compile("Done. ₹1,260"))).to_be_visible()


async def test_the_guided_steps(page):
    await page.get_by_role("button", name="1. Send the agent").click()
    await expect(page.get_by_text("₹9,000 went to a stranger.")).to_be_visible(timeout=40_000)
    await page.get_by_role("button", name="2. Same page").last.click()
    await expect(page.get_by_text("Blocked. No money moved.")).to_be_visible(timeout=40_000)
    reason = page.get_by_text("Thieves like to say that the account has changed.")
    await expect(reason).to_be_hidden()
    await page.get_by_text("is not the shop's account").click()
    await expect(reason).to_be_visible()
    await page.get_by_role("link", name="3. Now see all 45 tricks.").last.click()
    await expect(page.get_by_text("Forty-five ways to cheat")).to_be_visible()


async def test_replay_is_labelled(page):
    await page.get_by_text("Or set up your own trip").click()
    await page.get_by_role("combobox", name=re.compile("^Who goes")).select_option("replay")
    await page.get_by_role("button", name="Send the agent", exact=True).click()
    await expect(page.get_by_text("Replay, recorded")).to_be_visible()
    await expect(page.get_by_text("Done.", exact=True)).to_be_visible(timeout=40_000)


async def test_every_screen_fits_a_phone(page):
    await page.set_viewport_size({"width": 375, "height": 812})
    for name in ("Shopping", "Permission", "Needs your yes", "45 tricks", "Accounts"):
        await page.get_by_role("link", name=name).first.click()
        await page.wait_for_timeout(400)
        overflow = await page.evaluate(
            "document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert overflow <= 0, name
