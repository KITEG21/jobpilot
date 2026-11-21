from dataclasses import asdict

from fastapi import APIRouter
from pydantic import BaseModel

from app.workspace import portals

router = APIRouter(prefix="/api/portals", tags=["portals"])


def _out(p: portals.Portal) -> dict:
    return asdict(p)


@router.get("")
def list_portals():
    return [_out(p) for p in portals.list_portals()]


class EnabledIn(BaseModel):
    enabled: bool


@router.put("/{portal_id}/enabled")
def set_enabled(portal_id: str, body: EnabledIn):
    return _out(portals.set_enabled(portal_id, body.enabled))


class TestIn(BaseModel):
    query: str
    location: str | None = None
    remote: bool = False
    limit: int = 5


@router.post("/{portal_id}/test")
def test_portal(portal_id: str, body: TestIn):
    """A small live search, to check a portal works (like /scrape health)."""
    portal = portals.get_portal(portal_id)
    params = portals.SearchParams(body.query, body.location, 14, body.remote, body.limit)
    return {"args": portals.build_args(portal, params), "results": portals.search(portal, params)}
