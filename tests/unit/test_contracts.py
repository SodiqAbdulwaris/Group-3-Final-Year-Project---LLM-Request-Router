from pathlib import Path

from pydantic import TypeAdapter

from app.contracts import Event
from app.routing.selector import select


def test_dashboard_contract():
    events = TypeAdapter(list[Event]).validate_json(Path("dashboard/events.json").read_bytes())
    assert len({row.request_id for row in events}) == len(events)


def test_selection():
    assert select(()) is None
    assert select(("b", "a")) == "a"
