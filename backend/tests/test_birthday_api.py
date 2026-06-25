from datetime import date, datetime, time

import pytest
from fastapi.testclient import TestClient

from backend.app.db.session import get_db
from backend.app.main import app
from backend.app.services.birthday import (
    BirthdayNotFoundError,
    BirthdaySourceNotFoundError,
    DuplicateBirthdayError,
    InvalidBirthdayDataError,
    InvalidBirthdayStatusError,
)


class FakeBirthday:
    def __init__(
        self,
        birthday_id: int = 1,
        name: str = "Rahul",
        status: str = "active",
    ) -> None:
        now = datetime(2026, 6, 24, 10, 0)

        self.id = birthday_id
        self.user_id = 1
        self.name = name
        self.normalized_name = name.casefold()
        self.birth_month = 7
        self.birth_day = 10
        self.birth_year = 1990
        self.relationship = "Friend"
        self.email = "rahul@example.com"
        self.phone = "+91 98765 43210"
        self.notes = None
        self.status = status
        self.timezone = "Asia/Kolkata"
        self.reminder_days_before = [7, 1, 0]
        self.reminder_time = time(9, 0)
        self.leap_day_policy = "february_28"
        self.source_message_id = None
        self.source_memory_id = None
        self.birthday_metadata = {}
        self.created_at = now
        self.updated_at = now
        self.archived_at = (
            now if status == "archived" else None
        )


def upcoming_payload() -> dict:
    birthday = FakeBirthday()

    return {
        "id": birthday.id,
        "user_id": birthday.user_id,
        "name": birthday.name,
        "birth_month": birthday.birth_month,
        "birth_day": birthday.birth_day,
        "birth_year": birthday.birth_year,
        "relationship": birthday.relationship,
        "email": birthday.email,
        "phone": birthday.phone,
        "notes": birthday.notes,
        "status": birthday.status,
        "timezone": birthday.timezone,
        "reminder_days_before": (
            birthday.reminder_days_before
        ),
        "reminder_time": birthday.reminder_time,
        "leap_day_policy": birthday.leap_day_policy,
        "source_message_id": birthday.source_message_id,
        "source_memory_id": birthday.source_memory_id,
        "birthday_metadata": birthday.birthday_metadata,
        "created_at": birthday.created_at,
        "updated_at": birthday.updated_at,
        "archived_at": birthday.archived_at,
        "as_of_date": date(2026, 6, 24),
        "next_occurrence": date(2026, 7, 10),
        "days_until": 16,
        "turning_age": 36,
    }


def override_get_db():
    yield None


@pytest.fixture(autouse=True)
def override_database_dependency():
    app.dependency_overrides[get_db] = override_get_db

    try:
        yield
    finally:
        app.dependency_overrides.clear()


def test_list_birthdays_passes_filters(
    monkeypatch,
) -> None:
    class FakeService:
        def __init__(self, db) -> None:
            pass

        def list_birthdays(self, **kwargs):
            assert kwargs["status"] == "active"
            assert kwargs["relationship"] == "Family"
            assert kwargs["include_archived"] is True
            assert kwargs["limit"] == 25
            assert kwargs["user_id"] == 1
            return [FakeBirthday()]

    monkeypatch.setattr(
        "backend.app.api.routes.birthdays.BirthdayService",
        FakeService,
    )

    response = TestClient(app).get(
        "/birthdays"
        "?status=active"
        "&relationship=Family"
        "&include_archived=true"
        "&limit=25"
    )

    assert response.status_code == 200
    assert response.json()[0]["name"] == "Rahul"


def test_list_birthdays_returns_400_for_invalid_status(
    monkeypatch,
) -> None:
    class FakeService:
        def __init__(self, db) -> None:
            pass

        def list_birthdays(self, **kwargs):
            raise InvalidBirthdayStatusError(
                "Invalid birthday status: deleted"
            )

    monkeypatch.setattr(
        "backend.app.api.routes.birthdays.BirthdayService",
        FakeService,
    )

    response = TestClient(app).get(
        "/birthdays?status=deleted"
    )

    assert response.status_code == 400


def test_create_birthday_returns_created_record(
    monkeypatch,
) -> None:
    class FakeService:
        def __init__(self, db) -> None:
            pass

        def create_birthday(self, **kwargs):
            assert kwargs["name"] == "Rahul"
            assert kwargs["birth_month"] == 7
            assert kwargs["birth_day"] == 10
            assert kwargs["birth_year"] == 1990
            assert kwargs["timezone"] == "Asia/Kolkata"
            assert kwargs["user_id"] == 1
            return FakeBirthday()

    monkeypatch.setattr(
        "backend.app.api.routes.birthdays.BirthdayService",
        FakeService,
    )

    response = TestClient(app).post(
        "/birthdays",
        json={
            "name": "Rahul",
            "birth_month": 7,
            "birth_day": 10,
            "birth_year": 1990,
            "timezone": "Asia/Kolkata",
        },
    )

    assert response.status_code == 201
    assert response.json()["id"] == 1
    assert response.json()["name"] == "Rahul"


def test_create_birthday_rejects_invalid_payload() -> None:
    response = TestClient(app).post(
        "/birthdays",
        json={
            "name": "",
            "birth_month": 4,
            "birth_day": 31,
        },
    )

    assert response.status_code == 422


def test_create_birthday_returns_409_for_duplicate(
    monkeypatch,
) -> None:
    class FakeService:
        def __init__(self, db) -> None:
            pass

        def create_birthday(self, **kwargs):
            raise DuplicateBirthdayError(
                "A birthday with the same name and date "
                "already exists."
            )

    monkeypatch.setattr(
        "backend.app.api.routes.birthdays.BirthdayService",
        FakeService,
    )

    response = TestClient(app).post(
        "/birthdays",
        json={
            "name": "Rahul",
            "birth_month": 7,
            "birth_day": 10,
        },
    )

    assert response.status_code == 409


def test_create_birthday_returns_404_for_missing_source(
    monkeypatch,
) -> None:
    class FakeService:
        def __init__(self, db) -> None:
            pass

        def create_birthday(self, **kwargs):
            raise BirthdaySourceNotFoundError(
                "Source message not found: 999"
            )

    monkeypatch.setattr(
        "backend.app.api.routes.birthdays.BirthdayService",
        FakeService,
    )

    response = TestClient(app).post(
        "/birthdays",
        json={
            "name": "Rahul",
            "birth_month": 7,
            "birth_day": 10,
            "source_message_id": 999,
        },
    )

    assert response.status_code == 404


def test_list_upcoming_birthdays_passes_filters(
    monkeypatch,
) -> None:
    class FakeService:
        def __init__(self, db) -> None:
            pass

        def list_upcoming_birthdays(self, **kwargs):
            assert kwargs["as_of_date"] == date(
                2026,
                6,
                24,
            )
            assert kwargs["upcoming_days"] == 30
            assert kwargs["relationship"] == "Family"
            assert kwargs["limit"] == 10
            assert kwargs["user_id"] == 1
            return [upcoming_payload()]

    monkeypatch.setattr(
        "backend.app.api.routes.birthdays.BirthdayService",
        FakeService,
    )

    response = TestClient(app).get(
        "/birthdays/upcoming"
        "?as_of_date=2026-06-24"
        "&upcoming_days=30"
        "&relationship=Family"
        "&limit=10"
    )

    assert response.status_code == 200
    assert response.json()[0]["days_until"] == 16
    assert response.json()[0]["turning_age"] == 36


def test_upcoming_birthdays_requires_as_of_date() -> None:
    response = TestClient(app).get(
        "/birthdays/upcoming"
    )

    assert response.status_code == 422


def test_upcoming_birthdays_rejects_invalid_window() -> None:
    response = TestClient(app).get(
        "/birthdays/upcoming"
        "?as_of_date=2026-06-24"
        "&upcoming_days=500"
    )

    assert response.status_code == 422


def test_upcoming_birthdays_returns_400_for_bad_data(
    monkeypatch,
) -> None:
    class FakeService:
        def __init__(self, db) -> None:
            pass

        def list_upcoming_birthdays(self, **kwargs):
            raise InvalidBirthdayDataError(
                "Invalid stored birthday"
            )

    monkeypatch.setattr(
        "backend.app.api.routes.birthdays.BirthdayService",
        FakeService,
    )

    response = TestClient(app).get(
        "/birthdays/upcoming"
        "?as_of_date=2026-06-24"
    )

    assert response.status_code == 400


def test_get_birthday_returns_record(
    monkeypatch,
) -> None:
    class FakeService:
        def __init__(self, db) -> None:
            pass

        def get_birthday(self, **kwargs):
            assert kwargs["birthday_id"] == 1
            assert kwargs["user_id"] == 1
            return FakeBirthday()

    monkeypatch.setattr(
        "backend.app.api.routes.birthdays.BirthdayService",
        FakeService,
    )

    response = TestClient(app).get("/birthdays/1")

    assert response.status_code == 200
    assert response.json()["id"] == 1


def test_get_birthday_returns_404_when_missing(
    monkeypatch,
) -> None:
    class FakeService:
        def __init__(self, db) -> None:
            pass

        def get_birthday(self, **kwargs):
            return None

    monkeypatch.setattr(
        "backend.app.api.routes.birthdays.BirthdayService",
        FakeService,
    )

    response = TestClient(app).get("/birthdays/999")

    assert response.status_code == 404


def test_edit_birthday_updates_record(
    monkeypatch,
) -> None:
    class FakeService:
        def __init__(self, db) -> None:
            pass

        def update_birthday(
            self,
            *,
            birthday_id,
            request,
            user_id,
        ):
            assert birthday_id == 1
            assert request.relationship == "Family"
            assert request.reminder_time == time(8, 30)
            assert user_id == 1

            birthday = FakeBirthday()
            birthday.relationship = "Family"
            birthday.reminder_time = time(8, 30)
            return birthday

    monkeypatch.setattr(
        "backend.app.api.routes.birthdays.BirthdayService",
        FakeService,
    )

    response = TestClient(app).patch(
        "/birthdays/1",
        json={
            "relationship": "Family",
            "reminder_time": "08:30:00",
        },
    )

    assert response.status_code == 200
    assert response.json()["relationship"] == "Family"
    assert response.json()["reminder_time"] == "08:30:00"


def test_edit_birthday_returns_409_for_duplicate(
    monkeypatch,
) -> None:
    class FakeService:
        def __init__(self, db) -> None:
            pass

        def update_birthday(self, **kwargs):
            raise DuplicateBirthdayError(
                "A birthday with the same name and date "
                "already exists."
            )

    monkeypatch.setattr(
        "backend.app.api.routes.birthdays.BirthdayService",
        FakeService,
    )

    response = TestClient(app).patch(
        "/birthdays/1",
        json={"name": "Duplicate"},
    )

    assert response.status_code == 409


def test_edit_birthday_returns_404_when_missing(
    monkeypatch,
) -> None:
    class FakeService:
        def __init__(self, db) -> None:
            pass

        def update_birthday(self, **kwargs):
            raise BirthdayNotFoundError(
                "Birthday not found: 999"
            )

    monkeypatch.setattr(
        "backend.app.api.routes.birthdays.BirthdayService",
        FakeService,
    )

    response = TestClient(app).patch(
        "/birthdays/999",
        json={"relationship": "Family"},
    )

    assert response.status_code == 404


def test_archive_birthday(
    monkeypatch,
) -> None:
    class FakeService:
        def __init__(self, db) -> None:
            pass

        def archive_birthday(self, **kwargs):
            return FakeBirthday(status="archived")

    monkeypatch.setattr(
        "backend.app.api.routes.birthdays.BirthdayService",
        FakeService,
    )

    response = TestClient(app).patch(
        "/birthdays/1/state",
        json={"action": "archive"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "archived"
    assert response.json()["archived_at"] is not None


def test_restore_birthday(
    monkeypatch,
) -> None:
    class FakeService:
        def __init__(self, db) -> None:
            pass

        def restore_birthday(self, **kwargs):
            return FakeBirthday(status="active")

    monkeypatch.setattr(
        "backend.app.api.routes.birthdays.BirthdayService",
        FakeService,
    )

    response = TestClient(app).patch(
        "/birthdays/1/state",
        json={"action": "restore"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "active"
    assert response.json()["archived_at"] is None


def test_state_update_rejects_invalid_action() -> None:
    response = TestClient(app).patch(
        "/birthdays/1/state",
        json={"action": "delete"},
    )

    assert response.status_code == 422


def test_state_update_returns_404_when_missing(
    monkeypatch,
) -> None:
    class FakeService:
        def __init__(self, db) -> None:
            pass

        def archive_birthday(self, **kwargs):
            raise BirthdayNotFoundError(
                "Birthday not found: 999"
            )

    monkeypatch.setattr(
        "backend.app.api.routes.birthdays.BirthdayService",
        FakeService,
    )

    response = TestClient(app).patch(
        "/birthdays/999/state",
        json={"action": "archive"},
    )

    assert response.status_code == 404
    
    