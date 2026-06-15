from datetime import datetime

import pytest
from pydantic import ValidationError

from backend.app.schemas.watchlist import WatchlistItemRead, WatchlistUpdateRequest


def test_watchlist_update_request_normalizes_action() -> None:
    request = WatchlistUpdateRequest(action=" COMPLETE ")

    assert request.action == "complete"


def test_watchlist_update_request_rejects_invalid_action() -> None:
    with pytest.raises(ValidationError):
        WatchlistUpdateRequest(action="delete")


def test_watchlist_item_read_accepts_watchlist_data() -> None:
    created_at = datetime(2026, 6, 15, 10, 0, 0)
    updated_at = datetime(2026, 6, 15, 10, 5, 0)

    item = WatchlistItemRead(
        id=1,
        user_id=1,
        title="Fight Club",
        item_type="movie",
        status="pending",
        planned_for=None,
        source_message_id=10,
        source_memory_id=20,
        created_at=created_at,
        updated_at=updated_at,
        completed_at=None,
        archived_at=None,
        watchlist_metadata={"planned_for_text": "this weekend"},
    )

    assert item.id == 1
    assert item.title == "Fight Club"
    assert item.item_type == "movie"
    assert item.status == "pending"
    assert item.watchlist_metadata == {"planned_for_text": "this weekend"}


def test_watchlist_item_read_rejects_invalid_status() -> None:
    with pytest.raises(ValidationError):
        WatchlistItemRead(
            id=1,
            user_id=1,
            title="Fight Club",
            item_type="movie",
            status="bad_status",
            created_at=datetime(2026, 6, 15, 10, 0, 0),
            updated_at=datetime(2026, 6, 15, 10, 5, 0),
        )


def test_watchlist_item_read_rejects_invalid_item_type() -> None:
    with pytest.raises(ValidationError):
        WatchlistItemRead(
            id=1,
            user_id=1,
            title="Fight Club",
            item_type="podcast",
            status="pending",
            created_at=datetime(2026, 6, 15, 10, 0, 0),
            updated_at=datetime(2026, 6, 15, 10, 5, 0),
        )