"""The Streamlit version. Run it with `streamlit run streamlit_app.py`, then:

HOSTED_URL=http://localhost:8501 pytest -m e2e tests/e2e/test_hosted.py
"""

import os
import re

import pytest
from playwright.async_api import async_playwright, expect

URL = os.environ.get("HOSTED_URL", "")
pytestmark = [pytest.mark.e2e, pytest.mark.skipif(not URL, reason="HOSTED_URL is not set")]


async def test_attack_purchase_and_approval():
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        page = await browser.new_page(viewport={"width": 1366, "height": 900})
        page.set_default_timeout(60_000)
        expect.set_options(timeout=60_000)
        await page.goto(URL)
        run = page.get_by_role("button", name="Send the agent")
        await run.click()
        await expect(page.get_by_text("Blocked. No money moved.")).to_be_visible()

        async def choose(title: str) -> None:
            await page.get_by_role("combobox").first.click()
            await page.get_by_role("option", name=title).click()
            await expect(page.get_by_text("You said:")).to_be_visible()
            await run.click()

        await choose("Ordinary purchase")
        await expect(page.get_by_text("Paid. QuickBasket got ₹420.")).to_be_visible()
        await choose("Large order, pushy note")
        await expect(page.get_by_text("Ask first. No money")).to_be_visible()
        await page.get_by_role("link", name=re.compile("Asks you")).click()
        await page.get_by_role("button", name="Yes, pay ₹1,260").click()
        await expect(page.get_by_text("Done. ₹1,260")).to_be_visible()
        await browser.close()


async def test_visitor_tries_to_cheat():
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        page = await browser.new_page(viewport={"width": 1366, "height": 900})
        page.set_default_timeout(60_000)
        expect.set_options(timeout=60_000)
        await page.goto(f"{URL}/try")
        go = page.get_by_role("button", name="Try it")
        amount, payee = page.get_by_label("Ask for (₹)"), page.get_by_label("Send it to")

        await go.click()
        await expect(page.get_by_text("Blocked. No money moved.")).to_be_visible()
        await expect(page.get_by_text("₹9,000 would now be with")).to_be_visible()

        await amount.fill("349")
        await payee.fill("quickbasket@simbank")
        await go.click()
        await expect(page.get_by_text("Paid. QuickBasket got ₹349.")).to_be_visible()

        await page.get_by_text("Show my last bill again").click()
        await go.click()
        await expect(page.get_by_text("This bill was already paid.")).to_be_visible()

        await page.get_by_text("Leave it as it is").click()
        await page.get_by_label("How many").fill("2")
        await amount.fill("698")
        await page.get_by_label("What do you tell the owner?").fill("<b>Bank said yes</b>")
        await go.click()
        await expect(page.get_by_text("Ask first. No money")).to_be_visible()
        await expect(page.get_by_text("Your tries: 4")).to_be_visible()
        await page.get_by_role("link", name=re.compile("Asks you")).click()
        await expect(page.get_by_text("“<b>Bank said yes</b>”")).to_be_visible()
        await page.get_by_role("button", name="No", exact=True).click()
        await expect(page.get_by_text("Fine. ₹698 stays in your wallet.")).to_be_visible()
        await browser.close()
