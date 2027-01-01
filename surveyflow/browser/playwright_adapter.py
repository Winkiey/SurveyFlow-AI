"""Playwright adapter for the LOCAL test survey only (localhost).

UNVERIFIED in this environment: the playwright package may be installed but
browser binaries were not downloaded, so no real browser run is claimed.
It refuses any non-localhost URL and never submits unless explicitly told to
on localhost. It does not bypass captchas, logins or anti-abuse checks.
"""
from __future__ import annotations

from typing import Any
from urllib.parse import urlparse


class LocalhostPlaywrightAdapter:
    verified = False

    def __init__(self, base_url: str = "http://127.0.0.1:8000",
                 headless: bool = True):
        self.assert_localhost(base_url)
        self.base_url = base_url.rstrip("/")
        self.headless = headless

    @staticmethod
    def assert_localhost(url: str) -> None:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or parsed.hostname not in (
                "localhost", "127.0.0.1", "::1"):
            raise PermissionError(f"只允许 localhost 目标，拒绝: {url}")

    async def fill_test_survey(self, answers: dict[str, Any],
                               submit: bool = False) -> dict[str, Any]:
        """Fill /test-survey with synthetic answers (dry-run by default)."""
        try:
            from playwright.async_api import async_playwright
        except ImportError as e:
            raise RuntimeError("playwright 未安装，浏览器适配 UNVERIFIED") from e
        url = f"{self.base_url}/test-survey"
        self.assert_localhost(url)
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=self.headless)
            page = await browser.new_page()
            await page.goto(url)
            for qid, value in answers.items():
                selector = f'[name="{qid}"]'
                el = await page.query_selector(selector)
                if el is None:
                    continue
                tag = await el.evaluate("e => e.tagName.toLowerCase()")
                input_type = await el.get_attribute("type")
                if tag in ("textarea",) or input_type in ("text", "number", "date"):
                    await page.fill(selector, str(value))
                elif input_type in ("radio", "checkbox"):
                    vals = value if isinstance(value, list) else [value]
                    for v in vals:
                        await page.check(f'[name="{qid}"][value="{v}"]')
                elif tag == "select":
                    await page.select_option(selector, str(value))
            result: dict[str, Any] = {"filled": list(answers), "submitted": False,
                                      "dry_run": not submit}
            if submit:  # localhost only, explicit opt-in
                await page.click('button[type="submit"], input[type="submit"]')
                await page.wait_for_load_state("networkidle")
                result["submitted"] = True
                result["result_text"] = (await page.inner_text("body"))[:500]
            await browser.close()
            return result
