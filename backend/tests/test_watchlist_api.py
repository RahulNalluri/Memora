from datetime import datetime

from fastapi.testclient import TestClient

from backend.app.db.session import get_db
from backend.app.main import app


class FakeWatchlistItem:
    def __init__(
        self,
        item_id: int,
        title: str,
        item_type: str = "movie",
        status: str = "pending",
    ) -> None:
        now = datetime(2026, 6, 15, 10, 0, 0)

        self.id = item_id
        self.user_id = 1
        self.title = title
        self.item_type = item_type
        self.status = status
        self.planned_for = None
        self.source_message_id = None
        self.source_memory_id = None
        self.created_at = now
        self.updated_at = now
        self.completed_at = None
        self.archived_at = None
        self.watchlist_metadata = {}


def override_get_db():
    yield None


def test_list_watchlist_items_returns_items(monkeypatch) -> None:
    class FakeWatchlistService:
        def __init__(self, db) -> None:
            pass

        def list_items(
            self,
            status=None,
            item_type=None,
            include_archived=False,
            user_id=1,
        ):
            assert status is None
            assert item_type is None
            assert include_archived is False
            assert user_id == 1

            return [
                FakeWatchlistItem(item_id=1, title="Fight Club"),
                FakeWatchlistItem(item_id=2, title="Atomic Habits", item_type="book"),
            ]

    monkeypatch.setattr(
        "backend.app.api.routes.watchlist.WatchlistService",
        FakeWatchlistService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get("/watchlist")

        assert response.status_code == 200
        payload = response.json()

        assert len(payload) == 2
        assert payload[0]["title"] == "Fight Club"
        assert payload[1]["title"] == "Atomic Habits"
        assert payload[1]["item_type"] == "book"
    finally:
        app.dependency_overrides.clear()


def test_list_watchlist_items_passes_filters(monkeypatch) -> None:
    class FakeWatchlistService:
        def __init__(self, db) -> None:
            pass

        def list_items(
            self,
            status=None,
            item_type=None,
            include_archived=False,
            user_id=1,
        ):
            assert status == "completed"
            assert item_type == "movie"
            assert include_archived is True
            assert user_id == 1

            return [
                FakeWatchlistItem(
                    item_id=1,
                    title="Fight Club",
                    item_type="movie",
                    status="completed",
                )
            ]

    monkeypatch.setattr(
        "backend.app.api.routes.watchlist.WatchlistService",
        FakeWatchlistService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get(
            "/watchlist?status=completed&item_type=movie&include_archived=true"
        )

        assert response.status_code == 200
        assert response.json()[0]["status"] == "completed"
        assert response.json()[0]["item_type"] == "movie"
    finally:
        app.dependency_overrides.clear()


def test_update_watchlist_item_complete(monkeypatch) -> None:
    class FakeWatchlistService:
        def __init__(self, db) -> None:
            pass

        def mark_completed(self, item_id, user_id=1):
            assert item_id == 1
            assert user_id == 1
            return FakeWatchlistItem(
                item_id=1,
                title="Fight Club",
                status="completed",
            )

    monkeypatch.setattr(
        "backend.app.api.routes.watchlist.WatchlistService",
        FakeWatchlistService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.patch(
            "/watchlist/1",
            json={"action": "complete"},
        )

        assert response.status_code == 200
        assert response.json()["status"] == "completed"
    finally:
        app.dependency_overrides.clear()


def test_update_watchlist_item_mark_pending(monkeypatch) -> None:
    class FakeWatchlistService:
        def __init__(self, db) -> None:
            pass

        def mark_pending(self, item_id, user_id=1):
            assert item_id == 1
            assert user_id == 1
            return FakeWatchlistItem(
                item_id=1,
                title="Fight Club",
                status="pending",
            )

    monkeypatch.setattr(
        "backend.app.api.routes.watchlist.WatchlistService",
        FakeWatchlistService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.patch(
            "/watchlist/1",
            json={"action": "mark_pending"},
        )

        assert response.status_code == 200
        assert response.json()["status"] == "pending"
    finally:
        app.dependency_overrides.clear()


def test_update_watchlist_item_archive(monkeypatch) -> None:
    class FakeWatchlistService:
        def __init__(self, db) -> None:
            pass

        def archive_item(self, item_id, user_id=1):
            assert item_id == 1
            assert user_id == 1
            return FakeWatchlistItem(
                item_id=1,
                title="Fight Club",
                status="archived",
            )

    monkeypatch.setattr(
        "backend.app.api.routes.watchlist.WatchlistService",
        FakeWatchlistService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.patch(
            "/watchlist/1",
            json={"action": "archive"},
        )

        assert response.status_code == 200
        assert response.json()["status"] == "archived"
    finally:
        app.dependency_overrides.clear()


def test_update_watchlist_item_rejects_invalid_action() -> None:
    client = TestClient(app)

    response = client.patch(
        "/watchlist/1",
        json={"action": "delete"},
    )

    assert response.status_code == 422


def test_update_watchlist_item_returns_404_for_missing_item(monkeypatch) -> None:
    from backend.app.services.watchlist import WatchlistItemNotFoundError

    class FakeWatchlistService:
        def __init__(self, db) -> None:
            pass

        def mark_completed(self, item_id, user_id=1):
            raise WatchlistItemNotFoundError("Watchlist item not found: 999")

    monkeypatch.setattr(
        "backend.app.api.routes.watchlist.WatchlistService",
        FakeWatchlistService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.patch(
            "/watchlist/999",
            json={"action": "complete"},
        )

        assert response.status_code == 404
        assert response.json()["detail"] == "Watchlist item not found: 999"
    finally:
        app.dependency_overrides.clear()