from app.features.search_profiles import service
from app.features.search_profiles.models import SearchProfile


def _profile(**kw) -> SearchProfile:
    base = dict(name=".NET", queries=[".NET", "C#"], title_keywords=[".NET"], exclude_keywords=["Lead"], active=True,
                description="", location=None, remote_only=True, portals=[], jobage_days=14)
    return SearchProfile(**{**base, **kw})


def test_fit_levels():
    p = _profile()
    assert service._fit({"title": "Senior .NET Developer"}, p).level == "high"
    # C# is the .NET stack
    assert service._fit({"title": "C# Engineer"}, p).level == "high"
    assert service._fit({"title": "QA Analyst"}, p).level == "low"
    # Whole words only: ".NET" must not match ".NETWORK"-like tokens mid-word
    assert not service._matches("Network Engineer", ["net"])


def test_search_queries_block_is_replaced_not_duplicated(workspace, monkeypatch):
    class FakeQuery:
        def __init__(self, items):
            self.items = items

        def order_by(self, *_):
            return self

        def all(self):
            return self.items

    class FakeDb:
        def __init__(self, items):
            self.items = items

        def query(self, model):
            return FakeQuery(self.items if model is SearchProfile else [])

    path = workspace / ".claude/skills/job-scraper/search-queries.md"
    service.sync_search_queries(FakeDb([_profile()]))
    service.sync_search_queries(FakeDb([_profile(name="Data", queries=["data engineer"])]))
    text = path.read_text()
    assert text.count(service.BEGIN) == 1
    assert "### Data" in text and "### .NET" not in text
    assert text.startswith("# Search Queries\n\nmanual text\n")


def test_search_queries_lists_enabled_sources():
    from app.features.sources.models import CustomSource

    on = CustomSource(slug="remotive", name="Remotive", kind="json", config={"url": "https://remotive.com/api"}, enabled=True)
    gh = CustomSource(slug="gh", name="GH", kind="greenhouse", config={"companies": [{"slug": "gitlab"}]}, enabled=True)
    off = CustomSource(slug="off", name="Off", kind="rss", config={"url": "https://off.test"}, enabled=False)
    block = service.render_queries_section([], [on, gh, off])
    assert "- **Remotive** (json): https://remotive.com/api" in block
    assert "- **GH** (greenhouse): gitlab" in block
    assert "Off" not in block
