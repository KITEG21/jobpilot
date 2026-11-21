import pytest

from app.core.config import settings
from app.features.applications import forms

FORM = """<!doctype html><html><body>
<form id="application" onsubmit="event.preventDefault(); document.body.innerHTML='<h1>Thank you for applying!</h1>'">
  <label for="fn">First Name *</label><input id="fn" name="first_name" required>
  <label for="ln">Last Name *</label><input id="ln" name="last_name" required>
  <label>Email <input type="email" name="email" required></label>
  <div><span>Phone</span><input type="tel" name="phone"></div>
  <label for="li">LinkedIn Profile</label><input id="li" name="urls[LinkedIn]">
  <label for="cv">Resume/CV</label><input type="file" id="cv" name="resume">
  <label for="cl">Cover Letter</label><input type="file" id="cl" name="cover_letter">
  <label for="why">Why do you want to work at Acme? (max 200)</label><textarea id="why" name="why" maxlength="200"></textarea>
  <label for="exp">Years of .NET experience</label>
  <select id="exp" name="exp"><option>Select...</option><option>0-2</option><option>3-5</option><option>6+</option></select>
  <fieldset><legend>Are you willing to work remotely?</legend>
    <label><input type="radio" name="remote" value="y"> Yes</label>
    <label><input type="radio" name="remote" value="n"> No</label>
  </fieldset>
  <label for="gender">Gender</label><select id="gender" name="gender"><option>Select</option><option>Male</option><option>Female</option></select>
  <label><input type="checkbox" name="privacy" required> I agree to the privacy policy</label>
  <input type="hidden" name="token" value="x">
  <button type="submit">Submit Application</button>
</form></body></html>"""


@pytest.fixture(scope="module")
def page():
    sync = pytest.importorskip("playwright.sync_api")
    with sync.sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel=settings.browser_channel or None, headless=True)
        except Exception as e:  # noqa: BLE001
            pytest.skip(f"no browser available: {e}")
        yield browser.new_page()
        browser.close()


def _load(page):
    page.set_content(FORM)
    return forms.extract_fields(page)


def test_extract_fields(page):
    fields, captcha = _load(page)
    by_label = {f.label: f for f in fields}
    assert not captcha
    assert by_label["First Name *"].required and by_label["First Name *"].kind == "text"
    assert by_label["Phone"].kind == "tel"
    assert by_label["Years of .NET experience"].options == ["0-2", "3-5", "6+"]
    radio = by_label["Are you willing to work remotely?"]
    assert radio.kind == "radio" and radio.options == ["Yes", "No"]
    assert by_label["Why do you want to work at Acme? (max 200)"].maxlength == 200
    assert "token" not in {f.name for f in fields}  # hidden inputs are skipped


def test_plan_never_touches_sensitive_or_consent(page, tmp_path):
    fields, _ = _load(page)
    cv = tmp_path / "cv.pdf"
    cv.write_bytes(b"%PDF-1.4")
    cand = forms.Candidate(first_name="Ana", last_name="Pérez Gómez", full_name="Ana Pérez Gómez", email="ana@test.dev",
                           phone="+55 11 99999-0000", linkedin="https://linkedin.com/in/ana")
    planned = {f.label: f for f in forms.plan_fields(fields, cand, cv, None)}
    assert planned["First Name *"].value == "Ana" and planned["First Name *"].source == "contact"
    assert planned["Last Name *"].value == "Pérez Gómez"
    assert planned["Email"].value == "ana@test.dev"
    assert planned["LinkedIn Profile"].value == "https://linkedin.com/in/ana"
    assert planned["Resume/CV"].value == str(cv) and planned["Resume/CV"].source == "document"
    assert planned["Cover Letter"].source == "manual"  # no cover letter PDF: left to the candidate
    assert planned["Gender"].source == "sensitive" and not planned["Gender"].value
    assert planned["I agree to the privacy policy"].source == "consent" and not planned["I agree to the privacy policy"].value
    assert planned["Why do you want to work at Acme? (max 200)"].source == "unknown"  # goes to the AI


def test_fill_and_submit_detection(page, tmp_path):
    fields, _ = _load(page)
    cv = tmp_path / "cv.pdf"
    cv.write_bytes(b"%PDF-1.4")
    forms.plan_fields(fields, forms.Candidate(first_name="Ana", email="ana@test.dev"), cv, None)
    by_label = {f.label: f for f in fields}
    by_label["Years of .NET experience"].value = "3-5"
    by_label["Are you willing to work remotely?"].value = "yes"
    by_label["Why do you want to work at Acme? (max 200)"].value = "x" * 500
    by_label["Gender"].value = "Male"  # must be ignored: sensitive
    for f in fields:
        assert forms.fill_field(page, f) is None

    assert page.input_value("#fn") == "Ana"
    assert page.input_value("#exp") == "3-5"
    assert page.is_checked("input[name=remote][value=y]")
    assert len(page.input_value("#why")) == 200  # maxlength respected
    assert page.eval_on_selector("#cv", "el => el.files[0].name") == "cv.pdf"
    assert page.input_value("#gender") == "Select"  # untouched
    assert not page.is_checked("input[name=privacy]")  # untouched

    assert page.evaluate(forms.SUBMIT_JS) == "Submit Application"
    # The required consent box is the candidate's: until they tick it, the browser blocks the submit
    page.click('[data-jobpilot-submit="1"]')
    assert not forms.CONFIRMATION.search(page.inner_text("body"))
    page.check("input[name=privacy]")
    page.fill("#ln", "Pérez")  # this test's candidate has no last name: the required field was left empty
    page.click('[data-jobpilot-submit="1"]')
    assert forms.CONFIRMATION.search(page.inner_text("body"))


def test_select_rejects_unknown_option(page):
    fields, _ = _load(page)
    exp = next(f for f in fields if f.label == "Years of .NET experience")
    exp.value, exp.source = "ten", "ai"
    assert "no es una opción" in forms.fill_field(page, exp)


def test_ats_and_apply_urls():
    assert forms.apply_url("https://jobs.lever.co/acme/123") == "https://jobs.lever.co/acme/123/apply"
    assert forms.apply_url("https://jobs.ashbyhq.com/ramp/abc?src=x") == "https://jobs.ashbyhq.com/ramp/abc/application?src=x"
    assert forms.apply_url("https://job-boards.greenhouse.io/gitlab/jobs/1") == "https://job-boards.greenhouse.io/gitlab/jobs/1"
    assert forms.detect_ats("https://verity.gupy.io/jobs/1") == "gupy"
    assert forms.detect_ats("https://example.com/careers/1") == "generic"


def test_candidate_from_claude_md(workspace):
    (workspace / "CLAUDE.md").write_text(
        "### Identity\n- **Name:** Gabriel Esteban Rodríguez Delgado\n"
        "- **Location:** Joinville, Brazil (remote anywhere)\n"
        "- **Contact:** me@mail.com · +55 47 98462-1771 · linkedin.com/in/me/ · github.com/me · me.dev\n",
        encoding="utf-8",
    )
    c = forms.candidate()
    assert (c.first_name, c.last_name) == ("Gabriel Esteban", "Rodríguez Delgado")
    assert c.location == "Joinville, Brazil"
    assert c.email == "me@mail.com" and c.phone == "+55 47 98462-1771"
    assert c.linkedin == "https://linkedin.com/in/me" and c.github == "https://github.com/me" and c.website == "https://me.dev"


def test_title_parts():
    assert forms.title_parts("Senior .NET Backend Engineer - Acme") == ("Senior .NET Backend Engineer", "Acme")
    assert forms.title_parts("Job Application for Backend Engineer at GitLab") == ("Backend Engineer", "GitLab")
    assert forms.title_parts("Careers") == ("Careers", "")


def test_select_placeholder_is_not_a_current_value(page):
    fields, _ = _load(page)
    exp = next(f for f in fields if f.label == "Years of .NET experience")
    assert exp.current == ""


def test_candidate_edits_are_filled_but_left_fields_are_not(page):
    fields, _ = _load(page)
    why = next(f for f in fields if f.label.startswith("Why"))
    why.value, why.source = "Edited by me", "edited"
    assert forms.fill_field(page, why) is None and why.filled
    assert page.input_value("#why") == "Edited by me"
    why.value, why.source, why.filled = "should not be typed", "manual", False
    forms.fill_field(page, why)
    assert not why.filled and page.input_value("#why") == "Edited by me"
