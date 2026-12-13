"""Getting from a posting to its application form in the visible browser.

JobPilot clicks only what leads to the form ("Apply", "Easy Apply", "Candidatar-se") and the *reject*
option of cookie banners. Human-verification pages (Cloudflare, CAPTCHAs) and sign-ins are detected and
left to the candidate: the flow brings the window to the front, waits until they are done, then carries
on. It never clicks a verification checkbox.
"""

import re
from dataclasses import dataclass

from playwright.sync_api import Frame, Page

from app.features.applications import forms

BLOCKER_MESSAGE = {
    "challenge": ("The site asks for a human check (Cloudflare or CAPTCHA). Solve it yourself in the browser "
                  "window: as soon as it passes, I continue on my own. If it will not let you through, click 'Continue in my browser'."),
    "login": ("The site asks you to sign in or create an account. Do it in the browser window: the session "
              "is saved for next time and I continue on my own when you are done."),
}

# Full-page interstitials: Cloudflare, DataDome, PerimeterX, Imperva and similar
CHALLENGE_TITLE = re.compile(
    r"just a moment|un momento|um momento|attention required|verify(ing)? (you are|that you are) (a )?human|"
    r"security check|checking your browser|are you a robot|access denied|ddos-guard|press (&|and) hold|"
    r"verificaci[oó]n de seguridad|verifica[cç][aã]o de seguran[cç]a",
    re.I,
)
CHALLENGE_BODY = re.compile(
    r"verify (you are|that you are) (a )?human|verif(ica|ique) que (eres|es|voc[eê] [eé]) (un )?(ser )?humano|"
    r"checking if the site connection is secure|needs to review the security of your connection|"
    r"press (&|and) hold|please complete the security check|enable javascript and cookies to continue|"
    r"comprobando (si la conexi[oó]n|tu navegador)|verificando (se a conex[aã]o|seu navegador)",
    re.I,
)
CHALLENGE_DOM = "#challenge-form, #challenge-running, #challenge-stage, #cf-challenge-running, #turnstile-wrapper, .main-wrapper #challenge-body-text"

INSPECT_JS = r"""
(selector) => {
  const visible = (el) => { const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && s.display !== "none"; };
  const body = document.body ? document.body.innerText || "" : "";
  return {
    title: document.title || "",
    body: body.slice(0, 4000),
    bodyLength: body.length,
    challengeDom: !!document.querySelector(selector),
    password: [...document.querySelectorAll("input[type=password]")].some(visible),
  };
}
"""

_NORMALIZE = r"""(el) => (el.innerText || el.value || el.getAttribute("aria-label") || el.title || "")
  .replace(/[^\p{L}\p{N}'&\- ]+/gu, " ").replace(/\s+/g, " ").trim()"""

APPLY_JS = r"""
() => {
  const text = """ + _NORMALIZE + r""";
  const GOOD = /^(easy apply|solicitud sencilla|candidatura simplificada|apply|apply now|apply here|apply today|apply online|i'?m interested|start (your |my )?application|apply (for|to) (this|the) (job|position|role|vacancy|opening)|apply on (the )?company('s)? (site|website|page)|aplicar|aplicar (ahora|ya|a esta (oferta|vacante))|aplicar a la (oferta|vacante)|aplicar para (a )?vaga|post[uú]la(r|rme|te)?( ahora| ya)?|postular a (esta|la) (oferta|vacante)|quiero postular(me)?|me interesa|enviar (mi )?(cv|curr[ií]culum|candidatura|hoja de vida)|candidat(ar|e)[- ]?(se|me)|candidatura|quero me candidatar|me candidatar|inscrever[- ]?se|inscreva[- ]?se|inscr[ií]b(ete|irme)|bewerben|jetzt bewerben|s[øo]g( stillingen| nu| jobbet)?|ans[øo]g( nu)?|postuler|je postule)$/i;
  const BAD = /\b(with|con|com|via) (linkedin|indeed|google|facebook|apple|seek|xing)\b/i;
  const visible = (el) => { const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && s.display !== "none"; };
  const fillable = (form) => [...form.querySelectorAll("input, textarea, select")].filter((i) =>
    !["hidden", "submit", "button", "image", "reset", "search", "checkbox", "radio"].includes((i.type || "").toLowerCase()) && visible(i)).length;
  const found = [];
  for (const el of document.querySelectorAll("a[href], button, [role=button], [role=link], input[type=button], input[type=submit]")) {
    if (!visible(el) || el.disabled || el.getAttribute("aria-disabled") === "true") continue;
    const t = text(el);
    if (!t || t.length > 60 || !GOOD.test(t) || BAD.test(t)) continue;
    // A submit button inside a filled-in form is the final "Apply": that one is the candidate's
    const form = el.closest("form");
    if (form && fillable(form) >= 2 && (el.type === "submit" || el.tagName === "BUTTON")) continue;
    const r = el.getBoundingClientRect();
    const chrome = el.closest("header, nav, footer, [role=navigation], [role=banner], [role=contentinfo]") ? 1 : 0;
    found.push({ el, t, chrome, area: r.width * r.height });
  }
  if (!found.length) return null;
  found.sort((a, b) => a.chrome - b.chrome || b.area - a.area);
  document.querySelectorAll("[data-jobpilot-apply]").forEach((e) => e.removeAttribute("data-jobpilot-apply"));
  found[0].el.setAttribute("data-jobpilot-apply", "1");
  return found[0].t;
}
"""

COOKIE_REJECT_JS = r"""
() => {
  const text = """ + _NORMALIZE + r""";
  const REJECT = /^(reject|reject all|reject cookies|reject all cookies|decline|decline all|deny|deny all|refuse|refuse all|only necessary|only essential|only required|necessary only|essential only|necessary cookies only|use necessary cookies only|use essential cookies only|strictly necessary only|continue without accepting|rechazar|rechazar todo|rechazar todas|rechazar cookies|rechazar todas las cookies|solo necesarias|solo las necesarias|solo esenciales|recusar|recusar todos|recusar tudo|recusar cookies|rejeitar|rejeitar todos|rejeitar tudo|rejeitar cookies|apenas necess[aá]rios|apenas os necess[aá]rios|apenas essenciais|alle ablehnen|ablehnen|afvis|afvis alle|kun n[øo]dvendige)$/i;
  const COOKIE = /cookie|consent|onetrust|didomi|cookiebot|usercentrics|cmp|gdpr|lgpd/i;
  const visible = (el) => { const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && s.display !== "none"; };
  for (const el of document.querySelectorAll("button, a, [role=button], input[type=button]")) {
    if (!visible(el) || !REJECT.test(text(el))) continue;
    let p = el.parentElement, cookie = false;
    for (let i = 0; i < 8 && p && !cookie; i++, p = p.parentElement) {
      cookie = COOKIE.test(p.id || "") || COOKIE.test(typeof p.className === "string" ? p.className : "") || /cookie/i.test((p.innerText || "").slice(0, 2000));
    }
    if (!cookie) continue;
    el.setAttribute("data-jobpilot-cookie", "1");
    return text(el);
  }
  return null;
}
"""


ATS_LINKS_JS = r"""
() => {
  const text = """ + _NORMALIZE + r""";
  const out = [];
  for (const f of document.querySelectorAll("iframe[src]")) out.push({ url: f.src, text: "", iframe: true });
  for (const a of document.querySelectorAll("a[href]")) out.push({ url: a.href, text: text(a), iframe: false });
  return out;
}
"""
APPLY_TEXT = re.compile(r"apply|aplicar|postul|candidat|inscrev|inscr[ií]b|bewerb|s[øo]g|ans[øo]g|postuler", re.I)


def pick_ats_link(links: list[dict], current_url: str) -> str | None:
    """The ATS posting this page sends applicants to: an embedded form first, then a link labelled «Apply»,
    then the only ATS posting linked from the page. None when ambiguous (a list of other openings)."""
    if forms.is_ats_job(current_url):
        return None
    ats = [link for link in links if forms.is_ats_job(link["url"])]
    for pick in (
        [link for link in ats if link["iframe"]],
        [link for link in ats if APPLY_TEXT.search(link["text"] or "")],
        ats,
    ):
        urls = list(dict.fromkeys(link["url"].split("#")[0] for link in pick))
        if len(urls) == 1:
            return urls[0]
        if urls and pick is not ats:
            return urls[0]
    return None


def find_ats_link(page: Page) -> str | None:
    links: list[dict] = []
    for frame in _frames(page):
        try:
            links += frame.evaluate(ATS_LINKS_JS)
        except Exception:  # noqa: BLE001
            continue
    return pick_ats_link(links, page.url)


@dataclass
class PageState:
    url: str
    blocker: str | None = None  # "challenge" | "login" | None
    has_form: bool = False
    captcha: bool = False  # a visible CAPTCHA widget inside the form, for the candidate before submitting
    fields: int = 0


def _frames(page: Page) -> list[Frame]:
    return [page.main_frame, *[f for f in page.frames if f is not page.main_frame and f.url.startswith("http")]]


def looks_like_form(fields: list[forms.Field]) -> bool:
    """An application form, not a job page with a search box or a newsletter field."""
    meaningful = [f for f in fields if f.kind not in ("checkbox", "radio")]
    return any(f.kind == "file" for f in fields) or len(meaningful) >= 3


def is_challenge(page: Page, info: dict, fields: list[forms.Field]) -> bool:
    if info["challengeDom"] or CHALLENGE_TITLE.search(info["title"]):
        return True
    # Short pages only: a long page that mentions "verify" is a normal page
    if info["bodyLength"] < 1500 and CHALLENGE_BODY.search(info["body"]):
        return True
    # A CAPTCHA covering a page with no form is a gate, not part of the form
    return forms.captcha_visible(page) and not looks_like_form(fields)


def inspect(page: Page) -> PageState:
    try:
        page.wait_for_load_state("domcontentloaded", timeout=15000)
    except Exception:  # noqa: BLE001 - a slow page is inspected as it is
        pass
    state = PageState(url=page.url)
    try:
        info = page.main_frame.evaluate(INSPECT_JS, CHALLENGE_DOM)
    except Exception:  # noqa: BLE001 - navigating right now: look again on the next round
        return state
    fields, captcha = forms.extract_fields(page)
    state.fields = len(fields)
    password = info["password"] or any(f.kind == "password" for f in fields)
    if is_challenge(page, info, fields):
        state.blocker = "challenge"
    elif password:
        state.blocker = "login"
    else:
        state.has_form = looks_like_form(fields)
        state.captcha = captcha
    return state


def reject_cookies(page: Page) -> str | None:
    """Click a cookie banner's reject / necessary-only button. Never accepts."""
    for frame in _frames(page):
        try:
            label = frame.evaluate(COOKIE_REJECT_JS)
            if label:
                frame.locator('[data-jobpilot-cookie="1"]').first.click(timeout=5000)
                page.wait_for_timeout(500)
                return label
        except Exception:  # noqa: BLE001 - a banner that will not close is the candidate's
            continue
    return None


def click_apply(page: Page) -> tuple[str, Page] | None:
    """Click the button that opens the application. Returns (label, page now showing it), or None."""
    for frame in _frames(page):
        try:
            label = frame.evaluate(APPLY_JS)
        except Exception:  # noqa: BLE001
            continue
        if not label:
            continue
        ctx = page.context
        before = list(ctx.pages)
        frame.locator('[data-jobpilot-apply="1"]').first.click(timeout=10000)
        page.wait_for_timeout(2500)
        opened = [p for p in ctx.pages if p not in before and not p.is_closed()]
        target = opened[-1] if opened else page
        try:
            target.wait_for_load_state("domcontentloaded", timeout=30000)
        except Exception:  # noqa: BLE001
            pass
        return label, target
    return None
