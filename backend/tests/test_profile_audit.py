from pathlib import Path

import pytest

from app.core.database import Base
from app.features.profile_audit import importers, service
from app.features.profile_audit.models import ProfileAudit
from app.features.profile_audit.schemas import NewFact

PROFILE = """# Candidate Profile

## Identity
- Name: Test

## Independent Projects
- **Old Project**: something *(GitHub — old)*

## Technical Skills
### Programming
- C#
"""


@pytest.fixture
def db(tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as session:
        yield session


@pytest.fixture
def profile_file(workspace) -> Path:
    path = workspace / service.PROFILE_FILE
    path.write_text(PROFILE, encoding="utf-8")
    (workspace / "CLAUDE.md").write_text(
        "- **Contact:** me@mail.com · linkedin.com/in/test-user/ · github.com/octo-cat · testuser.me\n", encoding="utf-8"
    )
    return path


def test_append_facts_is_additive_and_idempotent(db, profile_file):
    audit = ProfileAudit(model="m", overall_score=50, inputs={}, report={}, applied_facts=[])
    db.add(audit)
    db.commit()
    facts = [
        NewFact(section="Independent Projects", line="- **JobPilot**: web cockpit *(GitHub — jobpilot)*", evidence="repo"),
        NewFact(section="Independent Projects", line="**Old Project**: something *(GitHub — old)*", evidence="dup"),
    ]
    out = service.append_facts(db, audit.id, facts)
    assert out["added"] == ["- **JobPilot**: web cockpit *(GitHub — jobpilot)*"]
    assert len(out["skipped_existing"]) == 1

    text = profile_file.read_text(encoding="utf-8")
    # Appended at the end of its section, before the next heading; nothing else changed
    assert "- **Old Project**: something *(GitHub — old)*\n- **JobPilot**: web cockpit *(GitHub — jobpilot)*\n\n## Technical Skills" in text
    assert text.replace("- **JobPilot**: web cockpit *(GitHub — jobpilot)*\n", "") == PROFILE

    again = service.append_facts(db, audit.id, facts[:1])
    assert again["added"] == []
    assert len(db.get(ProfileAudit, audit.id).applied_facts) == 1


def test_detect_links(profile_file):
    links = importers.detect_links()
    assert links == {
        "github": "octo-cat",
        "linkedin_url": "https://www.linkedin.com/in/test-user",
        "portfolio": "https://testuser.me",
    }


def test_tex_to_text():
    text = importers._tex_text(r"\section{Experience}\textbf{Senior Dev} at Acme % comment" "\n" r"\item Built \emph{APIs}")
    assert "Senior Dev" in text and "APIs" in text and "comment" not in text and "\\" not in text


def test_linkedin_upload_rejects_non_pdf(workspace):
    from app.core.errors import AppError

    with pytest.raises(AppError):
        importers.save_linkedin_pdf("x.pdf", b"not a pdf")
    path = importers.save_linkedin_pdf("../../evil name.pdf", b"%PDF-1.4 test")
    assert path == "documents/linkedin/evil_name.pdf"
    assert (workspace / path).is_file()
