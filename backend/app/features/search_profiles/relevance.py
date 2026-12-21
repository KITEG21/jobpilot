"""How well a posting's title (and, when the portal gives them, its description and skills) fits a search profile.

A job board answers a query with anything that mentions it, so a ".NET" search also returns Java, Ruby and Data jobs.
The profile's queries and title keywords say what it targets: technology stacks (".NET", with C#, ASP.NET... as the
same stack) and roles (backend, software developer...). A posting is:
- good: its title names one of the profile's stacks, or one of its specific title keywords;
- moderate: its title names no stack but a role the profile targets ("Software Engineer II", "Backend Engineer");
  the description and skills, when present, settle it either way (they name the profile's stack: good; they only
  name other stacks: off);
- off: its title names only other stacks ("Java Developer"), a role the profile does not target ("Data Scientist",
  "QA Analyst", "Account Executive"), or nothing the profile asks for.
Off postings are stored as skipped with the reason, so the next run does not offer them again.
"""

import re
from dataclasses import dataclass
from functools import cache

from app.features.search_profiles.models import SearchProfile

# Technology stacks: a title naming one of them is about that stack. Patterns are case-insensitive unless noted.
STACKS: dict[str, tuple[str, ...]] = {
    ".NET": (r"\.net\b", r"\bdot ?net\b", r"\bc#", r"\bc ?sharp\b", r"\basp\.net", r"\bblazor\b", r"\bf#",
             r"\bentity framework\b", r"\bxamarin\b", r"\bmaui\b", r"\bnet core\b"),
    "Java": (r"\bjava\b(?!\s*script)", r"\bspring\b", r"\bj2ee\b", r"\bjvm\b", r"\bquarkus\b"),
    "Kotlin": (r"\bkotlin\b",),
    "Scala": (r"\bscala\b",),
    "Python": (r"\bpython\b", r"\bdjango\b", r"\bfastapi\b", r"\bflask\b"),
    "Ruby": (r"\bruby\b", r"\brails\b", r"\bror\b"),
    "PHP": (r"\bphp\b", r"\blaravel\b", r"\bsymfony\b", r"\bwordpress\b", r"\bmagento\b", r"\bdrupal\b"),
    "Go": (r"\bgolang\b", r"(?-i:\bGo\b)(?!-)", r"\(go\)"),
    "Node.js": (r"\bnode(\.?js)?\b", r"\bnestjs\b", r"\bexpress\.?js\b", r"\bdeno\b", r"\bbun\b(?=.*\b(js|ts|typescript)\b)"),
    "JavaScript": (r"\bjavascript\b", r"\btypescript\b"),
    "React/Angular/Vue": (r"\breact\b(?!\s*native)", r"\bangular\b", r"\bvue(\.?js)?\b", r"\bsvelte\b", r"\bnext\.?js\b"),
    "Rust": (r"\brust\b",),
    "C/C++": (r"\bc\+\+", r"\bcpp\b", r"\bembedded c\b"),
    "Elixir": (r"\belixir\b", r"\berlang\b"),
    "iOS": (r"\bios\b", r"\bswift\b", r"\bobjective-?c\b"),
    "Android": (r"\bandroid\b",),
    "Flutter": (r"\bflutter\b", r"\bdart\b"),
    "React Native": (r"\breact native\b",),
    "Salesforce": (r"\bsalesforce\b", r"\bapex\b"),
    "SAP": (r"\bsap\b", r"\babap\b"),
    "Delphi": (r"\bdelphi\b",),
    "COBOL": (r"\bcobol\b", r"\bmainframe\b"),
    "Power Platform": (r"\bpower ?apps\b", r"\bpower automate\b", r"\bdynamics 365\b"),
}

# Role families. "build" roles are where a stack is the deciding factor; the rest are different jobs.
ROLES: dict[str, tuple[str, ...]] = {
    "backend": (r"\bback[- ]?end\b", r"\bserver[- ]side\b"),
    "fullstack": (r"\bfull[- ]?stack\b",),
    "software": (r"\bsoftware (engineer|developer|development)", r"\bdeveloper\b", r"\bdesarrollador", r"\bdesenvolvedor",
                 r"\bprogramador", r"\bprogrammer\b", r"\bsde\b", r"\bengenheir[oa] de software", r"\bingenier[oa] de software",
                 r"\banalista (de )?(sistemas|desenvolvimento|programador)", r"\bdev\b"),
    "tech_lead": (r"\btech(nical)? lead\b", r"\bl[ií]der t[eé]cnico", r"\blead (software|backend|developer|engineer)"),
    "frontend": (r"\bfront[- ]?end\b", r"\bui (developer|engineer)\b", r"\bweb designer\b"),
    "mobile": (r"\bmobile\b",),
    "data": (r"\bdata (engineer|scientist|analyst|architect)", r"\b(engenheir|cientista|analista)[oa]? de dados",
             r"\b(ingenier|cient[ií]fic|analista)[oa]? de datos", r"\banalytics engineer", r"\bbusiness intelligence\b",
             r"\bbi (developer|analyst)\b", r"\betl developer\b"),
    "ai": (r"\b(ai|ml|llm|genai|machine learning|mlops) engineer", r"\bengenheir[oa] de (ia|machine learning)",
           r"\bingenier[oa] de (ia|machine learning)", r"\bgenerative ai\b", r"\bllm\b", r"\brag\b"),
    "devops": (r"\bdevops\b", r"\bsre\b", r"\bsite reliability\b", r"\bplatform engineer", r"\bcloud engineer",
               r"\binfrastructure engineer", r"\bsysadmin\b", r"\bsystems administrator"),
    "qa": (r"\bqa\b", r"\bquality assurance\b", r"\btest(er|ing)?\b", r"\bsdet\b", r"\banalista de testes?\b"),
    "security": (r"\bsecurity (engineer|analyst)", r"\bcyber ?security\b", r"\bpentest", r"\bappsec\b"),
    "management": (r"\bengineering manager\b", r"\bhead of\b", r"\bdirector\b", r"\bcto\b", r"\bvp\b", r"\bgerente\b",
                   r"\bcoordenador", r"\bcoordinador"),
    "product": (r"\bproduct (manager|owner|designer)\b", r"\bscrum master\b", r"\bagile coach\b", r"\bproject manager\b"),
    "business": (r"\bsales\b", r"\baccount (executive|manager)\b", r"\bmarketing\b", r"\brecruit", r"\btalent\b",
                 r"\bcustomer (success|support)\b", r"\bsupport (engineer|analyst|specialist)\b", r"\bdesigner\b",
                 r"\bcopywriter\b", r"\bhr\b", r"\bfinance\b", r"\baccountant\b"),
}
# Roles where the stack decides: a profile targeting one of them accepts the others (a backend profile takes a
# full-stack or tech lead posting in its stack)
BUILD_ROLES = {"backend", "fullstack", "software", "tech_lead"}
# Seniority says nothing about the target: never a reason for a good fit (the exclusions handle unwanted levels)
SENIORITY = re.compile(r"^(senior|s[eê]nior|sr\.?|junior|j[uú]nior|jr\.?|pleno|mid|mid-level|semi ?senior|semisenior|"
                       r"ssr|staff|principal|lead|intern|trainee|est[aá]gio|estagi[aá]rio|entry level|i{1,3}|iv|v)$", re.IGNORECASE)
# Different jobs than writing software in a stack: a title in one of these is off unless the profile targets it
DISTINCT_ROLES = ("frontend", "mobile", "data", "ai", "devops", "qa", "security", "management", "product", "business")
# Words of a query that say nothing about the target on their own
_GENERIC = {"senior", "sênior", "junior", "júnior", "pleno", "mid", "level", "remote", "remoto", "the", "and", "for",
            "with", "developer", "engineer", "desenvolvedor", "desarrollador", "software", "de", "do", "da", "del",
            "em", "en", "ii", "iii", "sr", "jr", "lead", "staff", "principal", "programador", "analista", "engenheiro",
            "ingeniero", "dev", "work", "job", "jobs", "vaga", "vagas"}


@cache
def _compiled(patterns: tuple[str, ...]) -> re.Pattern:
    return re.compile("|".join(f"(?:{p})" for p in patterns), re.IGNORECASE)


def stacks_in(text: str) -> set[str]:
    return {name for name, patterns in STACKS.items() if _compiled(patterns).search(text or "")}


def roles_in(text: str) -> set[str]:
    return {name for name, patterns in ROLES.items() if _compiled(patterns).search(text or "")}


@dataclass
class Target:
    stacks: set[str]
    roles: set[str]
    keywords: list[str]  # title keywords that are neither a stack nor a role: specific to the target ("Rest APIs")
    words: set[str]  # significant query words, for profiles that name neither


def target(profile: SearchProfile) -> Target:
    phrases = [*profile.queries, *profile.title_keywords]
    stacks = set().union(*(stacks_in(p) for p in phrases)) if phrases else set()
    roles = set().union(*(roles_in(p) for p in phrases)) if phrases else set()
    keywords = [k for k in profile.title_keywords if not stacks_in(k) and not roles_in(k) and not SENIORITY.match(k.strip())]
    if roles & BUILD_ROLES:
        roles |= BUILD_ROLES
    words = {w for q in profile.queries for w in re.findall(r"[\w#+.]{3,}", q.casefold())} - _GENERIC
    return Target(stacks, roles, keywords, words)


def _has(text: str, phrase: str) -> bool:
    return bool(re.search(rf"(?<!\w){re.escape(phrase.casefold())}(?!\w)", text.casefold()))


@dataclass
class Fit:
    level: str  # "high" (good) | "medium" (moderate) | "low" (off)
    reason: str

    @property
    def off(self) -> bool:
        return self.level == "low"


def classify(title: str, target: Target, text: str = "") -> Fit:
    """`text`: the posting's description and skills when the portal returns them ('' otherwise)."""
    title_stacks, title_roles = stacks_in(title), roles_in(title)
    # 1. A different job than the profile's ("QA Engineer (.NET)", "Engineering Manager"), unless the title also names
    #    a role the profile targets (".NET Mobile Developer" is still a developer)
    distinct = (title_roles & set(DISTINCT_ROLES)) - target.roles
    if distinct and not (title_roles - set(DISTINCT_ROLES)) & target.roles:
        return Fit("low", f"a {', '.join(sorted(distinct))} role")
    # 2. Then the stack: "Backend Developer (Ruby on Rails)" is not a .NET posting, whatever else it says
    if title_stacks:
        if title_stacks & target.stacks:
            return Fit("high", f"{', '.join(sorted(title_stacks & target.stacks))} in the title")
        if target.stacks:
            return Fit("low", f"another stack: {', '.join(sorted(title_stacks))}")
    # 3. A keyword specific to the target ("Rest APIs", "Integrations")
    if hit := next((k for k in target.keywords if _has(title, k)), None):
        return Fit("high", f"'{hit}' in the title")
    # 4. A role the profile targets, without a stack in the title: the description decides when there is one
    if title_roles & target.roles or (not title_roles and target.words and any(_has(title, w) for w in target.words)):
        if text and target.stacks:
            text_stacks = stacks_in(text)
            if text_stacks & target.stacks:
                return Fit("high", f"{', '.join(sorted(text_stacks & target.stacks))} in the description")
            if text_stacks:
                return Fit("low", f"the description asks for another stack: {', '.join(sorted(text_stacks)[:3])}")
        role = ", ".join(sorted(title_roles & target.roles)) or "the searched words"
        return Fit("medium", f"{role} role, no stack in the title")
    if not target.stacks and not target.roles and not target.keywords:
        # A profile that only has free-text queries: nothing to judge against
        return Fit("medium", "the profile names no stack or role")
    return Fit("low", "nothing the profile looks for in the title")
