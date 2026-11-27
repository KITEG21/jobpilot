"""One visible browser, owned by one thread (Playwright's sync API is not thread-safe).

Everything that touches the browser is a callable sent to the worker with `call()`; AI calls and DB
work happen outside, so a slow model never freezes the window.
"""

import logging
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from collections.abc import Callable
from concurrent.futures import Future
from typing import Any, TypeVar

from playwright.sync_api import BrowserContext, Error as PlaywrightError, Page, sync_playwright

from app.core.config import settings
from app.core.errors import AppError

log = logging.getLogger(__name__)
T = TypeVar("T")


class BrowserWorker:
    def __init__(self) -> None:
        self._queue: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._context: BrowserContext | None = None
        self._playwright = None
        self.pages: dict[int, Page] = {}

    # --- worker thread ---

    def _loop(self) -> None:
        with sync_playwright() as p:
            self._playwright = p
            while True:
                fn, future = self._queue.get()
                if fn is None:
                    break
                try:
                    future.set_result(fn(self))
                except BaseException as e:  # noqa: BLE001 - the caller re-raises it
                    future.set_exception(e)
            if self._context:
                try:
                    self._context.close()
                except PlaywrightError:
                    pass

    def _ensure_thread(self) -> None:
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._loop, name="browser", daemon=True)
                self._thread.start()

    def call(self, fn: Callable[["BrowserWorker"], T], timeout: float = 180) -> T:
        self._ensure_thread()
        future: Future = Future()
        self._queue.put((fn, future))
        try:
            return future.result(timeout=timeout)
        except TimeoutError as e:
            raise AppError("El navegador no respondió a tiempo", 504) from e

    def shutdown(self) -> None:
        if self._thread and self._thread.is_alive():
            self._queue.put((None, None))

    # --- inside the worker thread only ---

    def context(self) -> BrowserContext:
        if self._context is not None:
            try:
                self._context.pages  # noqa: B018 - raises if the browser was closed by the user
                if self._context.browser is None or self._context.browser.is_connected():
                    return self._context
            except PlaywrightError:
                pass
        settings.browser_profile_dir.mkdir(parents=True, exist_ok=True)
        if profile_in_use():
            raise AppError(
                "El perfil del navegador de JobPilot está abierto en otra ventana de Chrome (la de iniciar sesión). "
                "Ciérrala y vuelve a intentarlo.",
                409,
            )
        try:
            self._context = self._playwright.chromium.launch_persistent_context(
                str(settings.browser_profile_dir),
                channel=settings.browser_channel or None,
                headless=settings.browser_headless,
                no_viewport=True,
                # The DevTools port lets Claude Code (Playwright MCP) attach to this same window and tab;
                # Chrome only binds it on localhost, and only with a non-default profile such as this one
                args=["--start-maximized", f"--remote-debugging-port={settings.browser_cdp_port}"],
                # Keep Chrome sync on, so the Google account signed in to this profile keeps its saved passwords
                ignore_default_args=["--disable-sync"],
            )
        except PlaywrightError as e:
            raise AppError(
                f"No se pudo abrir el navegador ({settings.browser_channel or 'chromium'}): {e.message.splitlines()[0]}. "
                "Ajusta BROWSER_CHANNEL en .env (chrome, msedge) o ejecuta `uv run playwright install chromium`.",
                503,
            ) from e
        self._context.on("close", lambda _: self._reset())
        return self._context

    def _reset(self) -> None:
        self._context = None
        self.pages.clear()

    def page_for(self, session_id: int, url: str | None = None) -> Page:
        page = self.pages.get(session_id)
        if page is None or page.is_closed():
            ctx = self.context()
            blank = [p for p in ctx.pages if p.url in ("about:blank", "chrome://newtab/")]
            page = blank[0] if blank and not self.pages else ctx.new_page()
            self.pages[session_id] = page
            if url:
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
        return page

    def cdp_url(self, session_id: int) -> tuple[str, str]:
        """(DevTools endpoint, URL of the session's tab): where the browser agent takes over."""
        return self.cdp_url_for(session_id)

    def cdp_url_for(self, key: int, url: str | None = None) -> tuple[str, str]:
        page = self.page_for(key, url)
        page.bring_to_front()
        return cdp_endpoint(), page.url

    def close_context(self) -> None:
        if self._context is not None:
            try:
                self._context.close()
            except PlaywrightError:
                pass
        self._reset()

    def close_page(self, session_id: int) -> None:
        page = self.pages.pop(session_id, None)
        if page and not page.is_closed():
            page.close()


worker = BrowserWorker()


def cdp_endpoint(profile: Path | None = None) -> str:
    """The DevTools endpoint of the running Chrome: Chrome writes the port it bound to DevToolsActivePort."""
    path = (profile or settings.browser_profile_dir) / "DevToolsActivePort"
    for _ in range(20):
        if path.is_file() and (port := path.read_text(encoding="utf-8").partition("\n")[0].strip()).isdigit():
            return f"http://127.0.0.1:{port}"
        time.sleep(0.25)
    if settings.browser_cdp_port:
        return f"http://127.0.0.1:{settings.browser_cdp_port}"
    raise AppError("El Chrome de JobPilot no expone su puerto de DevTools: ciérralo y vuelve a intentarlo", 503)


def run(fn: Callable[[BrowserWorker], Any], timeout: float = 180) -> Any:
    return worker.call(fn, timeout)


# --- sign-in window: the same profile in a plain, non-automated Chrome ---

_setup: subprocess.Popen | None = None


def profile_in_use() -> bool:
    """Chrome keeps `lockfile` open while a window uses the profile (Windows); elsewhere, SingletonLock."""
    folder = settings.browser_profile_dir
    if sys.platform == "win32":
        lock = folder / "lockfile"
        if not lock.exists():
            return False
        try:
            with open(lock, "a"):
                return False
        except OSError:
            return True
    return (folder / "SingletonLock").is_symlink() or (folder / "SingletonLock").exists()


def _browser_exe() -> str | None:
    channel = (settings.browser_channel or "chrome").lower()
    if sys.platform == "win32":
        roots = [os.environ.get(v) for v in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        rel = r"Microsoft\Edge\Application\msedge.exe" if channel == "msedge" else r"Google\Chrome\Application\chrome.exe"
        for root in filter(None, roots):
            if (exe := Path(root) / rel).is_file():
                return str(exe)
        return None
    if sys.platform == "darwin":
        app = "Microsoft Edge" if channel == "msedge" else "Google Chrome"
        exe = Path(f"/Applications/{app}.app/Contents/MacOS/{app}")
        return str(exe) if exe.is_file() else None
    names = ["microsoft-edge"] if channel == "msedge" else ["google-chrome", "google-chrome-stable", "chromium"]
    return next((found for n in names if (found := shutil.which(n))), None)


def setup_status() -> dict:
    automated = worker._context is not None and profile_in_use()
    return {
        # The sign-in window: the profile is locked, and not by JobPilot's own automated window
        "open": (_setup is not None and _setup.poll() is None) or (profile_in_use() and worker._context is None),
        "automated_open": automated,
        "profile_dir": str(settings.browser_profile_dir),
    }


def open_setup() -> dict:
    """Open JobPilot's browser profile in a normal Chrome window, for the candidate to sign in (Google
    account and sync, job sites). JobPilot's automated window is closed first: only one can use the profile."""
    global _setup
    if setup_status()["open"]:
        return setup_status()
    exe = _browser_exe()
    if not exe:
        raise AppError("No encontré Chrome instalado. Ajusta BROWSER_CHANNEL en .env (chrome o msedge).", 503)
    if worker._thread and worker._thread.is_alive():
        worker.call(lambda w: w.close_context(), timeout=30)
    for _ in range(20):  # Chrome releases the profile a moment after closing
        if not profile_in_use():
            break
        time.sleep(0.25)
    if profile_in_use():
        raise AppError("El perfil sigue en uso por otra ventana de Chrome. Ciérrala y vuelve a intentarlo.", 409)
    settings.browser_profile_dir.mkdir(parents=True, exist_ok=True)
    _setup = subprocess.Popen(
        [exe, f"--user-data-dir={settings.browser_profile_dir}", "--no-first-run", "--no-default-browser-check",
         "https://accounts.google.com/"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    return {"open": True, "profile_dir": str(settings.browser_profile_dir)}
