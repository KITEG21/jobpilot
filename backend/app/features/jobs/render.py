"""Rendering a posting page that only exists after its JavaScript runs, in a throwaway headless browser.

Not the assisted-applying browser (applications/browser.py): that one is a visible window on the candidate's signed-in
profile, owned by its own thread. This launches the installed Chrome/Edge (settings.browser_channel, no download) with
a fresh profile in the calling run's thread, reads the HTML and closes it.
"""

import logging

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeout
from playwright.sync_api import sync_playwright

from app.core.config import settings
from app.features.jobs.extract import BROWSER_HEADERS

log = logging.getLogger(__name__)

GOTO_TIMEOUT_MS = 30_000
# Job widgets fetch the posting after the first paint; pages with analytics beacons never go idle, so it is capped
IDLE_TIMEOUT_MS = 10_000


def render_html(url: str) -> tuple[str | None, str | None]:
    """(html, error)."""
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, channel=settings.browser_channel or None)
            try:
                page = browser.new_page(user_agent=BROWSER_HEADERS["User-Agent"], locale="en-US")
                res = page.goto(url, wait_until="domcontentloaded", timeout=GOTO_TIMEOUT_MS)
                if res is not None and res.status >= 400:
                    return None, f"HTTP {res.status} in the browser too"
                try:
                    page.wait_for_load_state("networkidle", timeout=IDLE_TIMEOUT_MS)
                except PlaywrightTimeout:
                    pass
                return page.content(), None
            finally:
                browser.close()
    except PlaywrightError as e:
        log.info("render failed for %s: %s", url, e)
        return None, f"the browser could not open the page ({e.message.splitlines()[0]})"
