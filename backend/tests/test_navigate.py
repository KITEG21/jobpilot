"""Navigation from a posting to its form, against local pages served through Playwright routes."""

import pytest

from app.core.config import settings
from app.features.applications import forms, navigate

FORM = """<form><label>First name<input name="first_name"></label><label>Last name<input name="last_name"></label>
<label>Email<input type="email" name="email"></label><label>Resume<input type="file" name="resume"></label>
<button type="submit">Apply</button></form>"""

PAGES = {
    "https://jobs.test/posting": """<title>Backend Dev - Acme</title><header><nav><a href="/login">Sign in</a></nav></header>
        <main><h1>Backend Dev</h1><p>We are hiring.</p><input type="search" placeholder="Search jobs">
        <button>Apply with LinkedIn</button><a href="/apply" class="btn">Apply now →</a></main>""",
    "https://jobs.test/posting-newtab": """<main><h1>Backend Dev</h1><a href="/apply" target="_blank">Candidatar-se</a></main>""",
    "https://jobs.test/apply": f"<title>Apply</title>{FORM}",
    "https://jobs.test/login": """<form><label>Email<input type="email" name="email"></label>
        <label>Password<input type="password" name="password"></label><button>Sign in</button></form>""",
    "https://jobs.test/cloudflare": """<title>Just a moment...</title><div class="main-wrapper"><h1>jobs.test</h1>
        <p>Verify you are human by completing the action below.</p><div id="turnstile-wrapper"></div></div>""",
    # Turnstile inside a closed shadow root: invisible to querySelectorAll, visible to page.frames
    "https://jobs.test/turnstile-gate": """<h1>One more step</h1><div id="host"></div><script>
        const root = document.getElementById("host").attachShadow({mode: "closed"});
        const f = document.createElement("iframe"); f.src = "https://challenges.cloudflare.com/turnstile/w";
        f.width = 300; f.height = 65; root.appendChild(f);</script>""",
    "https://challenges.cloudflare.com/turnstile/w": "<input type=checkbox> Verify you are human",
    # Greenhouse-style form protected by an invisible reCAPTCHA v3 badge: not a CAPTCHA to solve
    "https://jobs.test/form-recaptcha-v3": f"""{FORM}<iframe src="https://www.google.com/recaptcha/api2/anchor?k=x&size=invisible"
        width="256" height="60"></iframe>""",
    "https://www.google.com/recaptcha/api2/anchor?k=x&size=invisible": "<div>badge</div>",
    "https://jobs.test/cookies": """<div id="onetrust-banner"><p>We use cookies to improve your experience.</p>
        <button onclick="this.parentElement.remove()">Accept all</button>
        <button onclick="this.parentElement.remove(); document.title='rejected'">Reject all</button></div>
        <main><a href="/apply">Apply</a></main>""",
    # A company careers page (often behind Cloudflare) whose «Apply» goes to the ATS, next to other openings
    "https://acme.test/careers/backend": """<h1>Backend Dev</h1><p>Join us.</p>
        <a href="https://boards.greenhouse.io/acme/jobs/4012345?gh_src=site">Apply for this job</a>
        <h2>Other openings</h2><a href="https://boards.greenhouse.io/acme/jobs/999">Data Engineer</a>""",
    "https://jobs.test/cookies-accept-only": """<div class="cookie-banner"><p>This site uses cookies.</p>
        <button>Accept</button></div><main>Hi</main>""",
}


@pytest.fixture(scope="module")
def context():
    sync = pytest.importorskip("playwright.sync_api")
    with sync.sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel=settings.browser_channel or None, headless=True)
        except Exception as e:  # noqa: BLE001
            pytest.skip(f"no browser available: {e}")
        ctx = browser.new_context()

        def serve(route):
            body = PAGES.get(route.request.url)
            if body is None:
                return route.fulfill(status=404, body="not found")
            route.fulfill(status=200, content_type="text/html; charset=utf-8", body=f"<!doctype html><html><head><meta charset=utf-8></head><body>{body}</body></html>")

        ctx.route("**/*", serve)
        yield ctx
        browser.close()


@pytest.fixture
def page(context):
    page = context.new_page()
    yield page
    for p in context.pages:
        p.close()


def _open(page, path):
    page.goto(f"https://jobs.test/{path}")
    return navigate.inspect(page)


def test_posting_page_is_not_a_form_and_apply_opens_it(page):
    state = _open(page, "posting")
    assert not state.blocker and not state.has_form
    label, target = navigate.click_apply(page)
    assert label == "Apply now"  # not «Apply with LinkedIn», not «Sign in»
    assert target.url == "https://jobs.test/apply"
    assert navigate.inspect(target).has_form


def test_apply_in_new_tab_is_followed(page):
    _open(page, "posting-newtab")
    label, target = navigate.click_apply(page)
    assert label == "Candidatar-se"
    assert target is not page and target.url == "https://jobs.test/apply"


def test_final_submit_is_never_the_apply_button(page):
    state = _open(page, "apply")
    assert state.has_form
    assert navigate.click_apply(page) is None  # the form's own «Apply» submits: that one is the candidate's


def test_cloudflare_interstitial_waits_for_the_candidate(page):
    assert _open(page, "cloudflare").blocker == "challenge"


def test_turnstile_in_closed_shadow_root_is_seen(page):
    state = _open(page, "turnstile-gate")
    assert forms.captcha_visible(page)
    assert state.blocker == "challenge"


def test_invisible_recaptcha_is_not_a_captcha(page):
    state = _open(page, "form-recaptcha-v3")
    assert state.has_form and not state.blocker and not state.captcha


def test_login_page_waits_for_the_candidate(page):
    assert _open(page, "login").blocker == "login"


def test_cookie_banner_is_rejected_never_accepted(page):
    _open(page, "cookies")
    assert navigate.reject_cookies(page) == "Reject all"
    assert page.title() == "rejected"
    _open(page, "cookies-accept-only")
    assert navigate.reject_cookies(page) is None


def test_password_fields_are_never_filled():
    f = forms.Field(id="x", frame=0, kind="password", label="Password")
    forms.plan_fields([f], forms.Candidate(), None, None)
    assert f.source == "manual" and not f.value


def test_company_page_goes_straight_to_the_ats_posting(page):
    page.goto("https://acme.test/careers/backend")
    assert navigate.find_ats_link(page) == "https://boards.greenhouse.io/acme/jobs/4012345?gh_src=site"


def test_ats_link_choice():
    gh1, gh2 = "https://boards.greenhouse.io/acme/jobs/1", "https://boards.greenhouse.io/acme/jobs/2"
    link = lambda url, text="", iframe=False: {"url": url, "text": text, "iframe": iframe}  # noqa: E731
    assert navigate.pick_ats_link([link(gh1, "Backend"), link(gh2, "Data")], "https://acme.com/jobs") is None  # a list
    assert navigate.pick_ats_link([link(gh1, "Backend")], "https://acme.com/jobs/backend") == gh1
    assert navigate.pick_ats_link([link(gh1)], gh2) is None  # already on the ATS
    assert navigate.pick_ats_link([link("https://boards.greenhouse.io/acme")], "https://acme.com") is None  # a board
    assert forms.is_ats_job("https://jobs.lever.co/acme/1b2c3d4e-0000-1111-2222-333344445555")


def test_handoff_url_drops_cloudflare_tokens():
    from app.features.applications.service import _without_challenge_tokens as clean

    assert clean("https://x.com/job?__cf_chl_tk=abc&ref=1") == "https://x.com/job?ref=1"
    assert clean("https://x.com/job?__cf_chl_rt_tk=z") == "https://x.com/job"


def test_new_nullable_columns_are_added(tmp_path, monkeypatch):
    from sqlalchemy import create_engine, inspect, text

    from app.core import database

    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with engine.begin() as conn:  # the table as an older version created it, without `kit`
        conn.execute(text("CREATE TABLE apply_sessions (id INTEGER PRIMARY KEY, company VARCHAR(200))"))
    monkeypatch.setattr(database, "engine", engine)
    database.init_db()
    assert "kit" in {c["name"] for c in inspect(engine).get_columns("apply_sessions")}
