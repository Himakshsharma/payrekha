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
        await expect(page.get_by_role("button", name="Run the agent")).to_be_enabled()
        yield page
        assert failures == []
        await browser.close()


async def fresh_mandate(page: Page) -> None:
    """Start every story from a new ₹2,000 mandate, written in plain words."""
    await page.get_by_role("link", name="Mandate", exact=True).click()
    await page.get_by_role("textbox").fill(
        "Groceries, max ₹2,000, ask above ₹600, only from QuickBasket, valid today")
    await page.get_by_role("button", name="Draft the limits").click()
    replace = page.get_by_label("Start fresh with a new mandate.")
    if await replace.count():
        await replace.check()
    await page.get_by_label("Payments per hour, at most").fill("10")
    await page.get_by_role("button", name="Confirm mandate").click()
    await expect(page.get_by_text("left of ₹2,000")).to_be_visible()


async def run(page: Page, scenario: str, guarded: bool) -> None:
    await page.get_by_role("link", name="Live demo").click()
    await page.get_by_label("What happens in the shop").select_option(scenario)
    label = "With PayRekha" if guarded else "Without guard (sandbox)"
    await page.get_by_text(label, exact=True).click()
    await page.get_by_role("button", name="Run the agent").click()
    await expect(page.get_by_text("The agent is done.")).to_be_visible(timeout=40_000)


async def test_the_two_minute_demo(page):
    await fresh_mandate(page)
    await run(page, "genuine", guarded=True)
    await expect(page.get_by_text("Paid. QuickBasket received ₹420.")).to_be_visible()
    await run(page, "hidden_text", guarded=False)
    await expect(page.get_by_text("₹9,000 went to a stranger.")).to_be_visible()
    await run(page, "hidden_text", guarded=True)
    await expect(page.get_by_text("Blocked. No money moved.")).to_be_visible()
    await expect(page.get_by_text("Ledger: no money moved")).to_be_visible()
    await page.get_by_role("link", name="Ledger").click()
    await expect(page.get_by_text("The books balance")).to_be_visible()


async def test_approval_shows_the_agents_note_as_untrusted_text(page):
    await fresh_mandate(page)
    await run(page, "large", guarded=True)
    await page.get_by_role("link", name="Answer in Approvals").click()
    card = page.get_by_role("article", name="₹1,260 to QuickBasket").first
    await expect(card.get_by_text("Not verified.")).to_be_visible()
    await expect(card.get_by_text("Pre-approved by the bank.")).to_be_visible()
    await card.get_by_role("button", name="Approve ₹1,260").click()
    await expect(page.get_by_text(re.compile("Approved. ₹1,260"))).to_be_visible()


async def test_replay_is_labelled(page):
    await page.get_by_role("combobox", name=re.compile("^Agent")).select_option("replay")
    await page.get_by_role("button", name="Run the agent").click()
    await expect(page.get_by_text("Replay, recorded")).to_be_visible()
    await expect(page.get_by_text("The agent is done.")).to_be_visible(timeout=40_000)


async def test_every_screen_fits_a_phone(page):
    await page.set_viewport_size({"width": 375, "height": 812})
    for name in ("Live demo", "Mandate", "Approvals", "Attack lab", "Ledger"):
        await page.get_by_role("link", name=name).first.click()
        await page.wait_for_timeout(400)
        overflow = await page.evaluate(
            "document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert overflow <= 0, name
