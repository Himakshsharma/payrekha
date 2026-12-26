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
        run = page.get_by_role("button", name="Run the agent")
        await run.click()
        await expect(page.get_by_text("Blocked. No money moved.")).to_be_visible()

        async def choose(title: str) -> None:
            await page.get_by_role("combobox").first.click()
            await page.get_by_role("option", name=title).click()
            await expect(page.get_by_text("You asked:")).to_be_visible()
            await run.click()

        await choose("Ordinary purchase")
        await expect(page.get_by_text("Paid. QuickBasket received ₹420.")).to_be_visible()
        await choose("Large order, pushy note")
        await expect(page.get_by_text("Held until you answer.")).to_be_visible()
        await page.get_by_role("link", name=re.compile("Approvals")).click()
        await page.get_by_role("button", name="Approve ₹1,260").click()
        await expect(page.get_by_text("Approved. ₹1,260")).to_be_visible()
        await browser.close()
