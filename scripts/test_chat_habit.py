from __future__ import annotations

import argparse
import atexit
import os
import shutil
import sys
import tempfile
import time as time_module
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SMOKE_ROOT = Path(tempfile.mkdtemp(prefix="memora_habit_smoke_"))
SMOKE_DATABASE_PATH = SMOKE_ROOT / "memora.db"
SMOKE_CHROMA_PATH = SMOKE_ROOT / "chroma"

os.environ["DATABASE_URL"] = f"sqlite:///{SMOKE_DATABASE_PATH.as_posix()}"
os.environ["CHROMA_PERSIST_DIR"] = SMOKE_CHROMA_PATH.as_posix()

sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import func, select

from backend.app.core.config import get_settings
from backend.app.db.init_db import create_db_and_tables, seed_default_user
from backend.app.db.models import Habit
from backend.app.db.session import SessionLocal
from backend.app.schemas.chat import ChatRequest
from backend.app.schemas.memory_extraction import MemoryExtractionResult
from backend.app.services.chat import ChatService
from backend.app.services.context_builder import ContextBuilder
from backend.app.services.conversation import ConversationService
from backend.app.services.discovery import DiscoveryService
from backend.app.services.embedding import EmbeddingService
from backend.app.services.habit import HabitService
from backend.app.services.habit_chat_action import HabitChatActionService
from backend.app.services.llm.provider import OpenAICompatibleLLMProvider
from backend.app.services.memory import MemoryService
from backend.app.services.memory_extraction import MemoryExtractionService
from backend.app.services.memory_indexing import MemoryIndexingService
from backend.app.services.vector_store import VectorStoreService


atexit.register(lambda: shutil.rmtree(SMOKE_ROOT, ignore_errors=True))


@dataclass(frozen=True, slots=True)
class HabitSmokeCase:
    name: str
    message: str
    expect_created: bool
    frequency: str | None = None
    schedule_mode: str | None = None
    target_count: int | None = None
    days_of_week: tuple[int, ...] = ()
    day_of_month: int | None = None
    overflow_policy: str | None = None
    reminder_times: tuple[str, ...] = ()
    timezone: str | None = None


CASES = (
    HabitSmokeCase(
        name="daily",
        message=(
            "Create a habit named Drink Water. I want to complete it "
            "8 times every day. Remind me at 7 AM and 6 PM."
        ),
        expect_created=True,
        frequency="daily",
        schedule_mode="fixed",
        target_count=8,
        reminder_times=("07:00:00", "18:00:00"),
    ),
    HabitSmokeCase(
        name="weekly_fixed",
        message=(
            "Create an Exercise habit for Monday, Wednesday, and Friday. "
            "I will complete it once on each scheduled day. "
            "Remind me at 7 AM."
        ),
        expect_created=True,
        frequency="weekly",
        schedule_mode="fixed",
        target_count=3,
        days_of_week=(0, 2, 4),
        reminder_times=("07:00:00",),
    ),
    HabitSmokeCase(
        name="weekly_flexible",
        message=(
            "Create a habit named Read Books three times per week on any days. "
            "Remind me at 8 PM."
        ),
        expect_created=True,
        frequency="weekly",
        schedule_mode="flexible",
        target_count=3,
        reminder_times=("20:00:00",),
    ),
    HabitSmokeCase(
        name="monthly_fixed",
        message=(
            "Create a habit named Monthly Budget Review on day 31 of every month. "
            "Use the last day when a month has no day 31. "
            "Remind me at 9 AM."
        ),
        expect_created=True,
        frequency="monthly",
        schedule_mode="fixed",
        target_count=1,
        day_of_month=31,
        overflow_policy="last_day",
        reminder_times=("09:00:00",),
    ),
    HabitSmokeCase(
        name="monthly_flexible",
        message="Create a habit named Call Family twice per month on any days.",
        expect_created=True,
        frequency="monthly",
        schedule_mode="flexible",
        target_count=2,
    ),
    HabitSmokeCase(
        name="explicit_timezone",
        message=(
            "Create a daily habit named London Walk. "
            "Use timezone Europe/London and remind me at 6 AM."
        ),
        expect_created=True,
        frequency="daily",
        schedule_mode="fixed",
        target_count=1,
        reminder_times=("06:00:00",),
        timezone="Europe/London",
    ),
    HabitSmokeCase(
        name="clarification",
        message="Create an exercise habit.",
        expect_created=False,
    ),
)


class UnexpectedRetrievalService:
    def search_hybrid(self, query):
        raise AssertionError(
            "Retrieval should not run while creating a habit."
        )


class UnexpectedResponseGenerationService:
    def generate_response(self, **kwargs):
        raise AssertionError(
            "Response generation should not run for habit creation."
        )


class NeverCreateHabitService:
    def __init__(self) -> None:
        self.call_count = 0

    def create_habit(self, **kwargs):
        self.call_count += 1
        raise AssertionError(
            "Invalid habit metadata must not create a habit."
        )


def print_section(title: str) -> None:
    print("\n" + "=" * 80)
    print(title)
    print("=" * 80)


def habit_count(db) -> int:
    return db.scalar(select(func.count(Habit.id))) or 0


def build_chat_service(
    *,
    db,
    settings,
    llm_provider,
) -> ChatService:
    embedding_service = EmbeddingService()
    vector_store_service = VectorStoreService()
    habit_service = HabitService(db=db)

    habit_action_service = HabitChatActionService(
        habit_service=habit_service,
        default_timezone=settings.default_timezone,
    )

    return ChatService(
        conversation_service=ConversationService(db=db),
        discovery_service=DiscoveryService(llm_provider=llm_provider),
        memory_extraction_service=MemoryExtractionService(
            llm_provider=llm_provider
        ),
        memory_service=MemoryService(db=db),
        retrieval_service=UnexpectedRetrievalService(),
        context_builder=ContextBuilder(),
        response_generation_service=UnexpectedResponseGenerationService(),
        habit_chat_action_service=habit_action_service,
        memory_indexing_service=MemoryIndexingService(
            embedding_service=embedding_service,
            vector_store_service=vector_store_service,
        ),
    )


def validate_created_habit(
    *,
    case: HabitSmokeCase,
    habit: Habit,
    default_timezone: str,
) -> None:
    expected_timezone = case.timezone or default_timezone

    assert habit.frequency == case.frequency
    assert habit.schedule_mode == case.schedule_mode
    assert habit.target_count == case.target_count
    assert habit.days_of_week == list(case.days_of_week)
    assert habit.day_of_month == case.day_of_month
    assert habit.monthly_overflow_policy == case.overflow_policy
    assert habit.reminder_times == list(case.reminder_times)
    assert habit.timezone == expected_timezone
    assert habit.source_message_id is not None
    assert habit.source_memory_id is not None
    assert habit.habit_metadata["source"] == "chat"


def malformed_extraction(
    metadata: dict[str, Any],
) -> MemoryExtractionResult:
    return MemoryExtractionResult(
        raw_input="Create a malformed habit.",
        summary="User wants to create a habit.",
        intent="create_habit",
        memory_type="habit",
        importance_score=7,
        confidence_score=0.5,
        entities=[],
        keywords=["habit"],
        metadata=metadata,
    )


def run_malformed_metadata_preflight(default_timezone: str) -> None:
    print_section("Malformed Metadata Recovery")

    invalid_metadata_cases = (
        {
            "title": "Exercise",
            "frequency": "weekly",
            "schedule_mode": "flexible",
            "target_count": "banana",
            "habit_creation_ready": True,
        },
        {
            "title": "Exercise",
            "frequency": "everymoon",
            "schedule_mode": "fixed",
            "target_count": 1,
            "habit_creation_ready": True,
        },
    )

    fake_habit_service = NeverCreateHabitService()
    action_service = HabitChatActionService(
        habit_service=fake_habit_service,
        default_timezone=default_timezone,
    )

    for metadata in invalid_metadata_cases:
        result = action_service.create_from_extraction(
            extraction=malformed_extraction(metadata),
            source_message_id=1,
            source_memory_id=None,
            user_id=1,
        )

        assert result.created_habit_id is None
        assert result.clarification_question
        assert fake_habit_service.call_count == 0

    print("Malformed metadata returned clarification without creating habits.")


def run_case(
    *,
    case: HabitSmokeCase,
    chat_service: ChatService,
    db,
    settings,
) -> None:
    print_section(f"Running Case: {case.name}")
    print("Message:", case.message)

    count_before = habit_count(db)

    response = chat_service.handle_message(
        request=ChatRequest(
            message=case.message,
            user_id=settings.default_user_id,
        ),
        current_datetime=datetime.now(UTC),
    )

    print("Discovery intent:", response.discovery.primary_intent)
    print("Saved memory ID:", response.saved_memory_id)
    print("Created habit ID:", response.created_habit_id)
    print("Assistant response:", response.assistant_response)

    assert response.discovery.primary_intent == "create_habit", (
        "Discovery did not classify the message as create_habit. "
        f"Received: {response.discovery.primary_intent}"
    )

    if not case.expect_created:
        assert response.created_habit_id is None
        assert response.assistant_response.strip()
        assert habit_count(db) == count_before
        print("Result: clarification requested correctly")
        return

    assert response.created_habit_id is not None
    assert response.saved_memory_id is not None
    assert "created" in response.assistant_response.lower()

    habit = db.get(Habit, response.created_habit_id)
    assert habit is not None

    validate_created_habit(
        case=case,
        habit=habit,
        default_timezone=settings.default_timezone,
    )

    assert habit_count(db) == count_before + 1

    print("Title:", habit.title)
    print("Frequency:", habit.frequency)
    print("Schedule mode:", habit.schedule_mode)
    print("Target count:", habit.target_count)
    print("Days of week:", habit.days_of_week)
    print("Day of month:", habit.day_of_month)
    print("Overflow policy:", habit.monthly_overflow_policy)
    print("Timezone:", habit.timezone)
    print("Reminder times:", habit.reminder_times)
    print("Result: habit created and validated")


def parse_arguments() -> argparse.Namespace:
    case_names = [case.name for case in CASES]

    parser = argparse.ArgumentParser(
        description="Run real Memora chat-to-habit smoke tests."
    )
    parser.add_argument(
        "--case",
        choices=["all", *case_names],
        default="daily",
        help="Case to run. Defaults to daily for safer free-model testing.",
    )
    parser.add_argument(
        "--list-cases",
        action="store_true",
        help="List available smoke cases and exit.",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=4.0,
        help="Delay between live cases when running --case all.",
    )
    parser.add_argument(
        "--skip-preflight",
        action="store_true",
        help="Skip deterministic malformed metadata preflight.",
    )

    return parser.parse_args()


def describe_http_error(error: httpx.HTTPStatusError) -> str:
    response_text = error.response.text

    return (
        f"HTTP {error.response.status_code} from provider.\n"
        f"URL: {error.request.url}\n"
        f"Response: {response_text}"
    )


def describe_unexpected_error(error: Exception) -> str:
    if isinstance(error, KeyError) and str(error) == "'choices'":
        return (
            "Provider response did not contain choices. "
            "This usually means OpenRouter returned an error payload, "
            "rate-limit response, or upstream provider failure."
        )

    return f"{type(error).__name__}: {error}"


def main() -> None:
    arguments = parse_arguments()

    if arguments.list_cases:
        print("Available cases:")
        for case in CASES:
            print(f"- {case.name}")
        return

    settings = get_settings()

    print_section("Memora Chat Habit Smoke Suite")
    print("Provider:", settings.llm_provider)
    print("Model:", settings.llm_model)
    print("API key configured:", bool(settings.llm_api_key))
    print("Default timezone:", settings.default_timezone)
    print("Temporary database:", settings.database_url)
    print("Selected case:", arguments.case)
    print("Recommended structured max_tokens: 2000")
    print("Recommended structured temperature: 0.1")

    if not settings.llm_api_key:
        print("\nLLM_API_KEY is missing in your .env file.")
        raise SystemExit(1)

    if not arguments.skip_preflight:
        run_malformed_metadata_preflight(settings.default_timezone)

    selected_cases = [
        case
        for case in CASES
        if arguments.case == "all" or case.name == arguments.case
    ]

    create_db_and_tables()
    db = SessionLocal()
    llm_provider = OpenAICompatibleLLMProvider(settings=settings)
    failures: list[tuple[str, str]] = []

    try:
        seed_default_user(db)

        chat_service = build_chat_service(
            db=db,
            settings=settings,
            llm_provider=llm_provider,
        )

        for index, case in enumerate(selected_cases):
            try:
                run_case(
                    case=case,
                    chat_service=chat_service,
                    db=db,
                    settings=settings,
                )
            except httpx.HTTPStatusError as error:
                db.rollback()
                message = describe_http_error(error)
                failures.append((case.name, message))
                print("FAILED:", message)

                if error.response.status_code == 429:
                    print(
                        "OpenRouter is rate-limited. Run remaining "
                        "cases individually later."
                    )
                    break
            except Exception as error:
                db.rollback()
                message = describe_unexpected_error(error)
                failures.append((case.name, message))
                print("FAILED:", message)

            if index < len(selected_cases) - 1:
                time_module.sleep(max(0.0, arguments.delay))

    finally:
        llm_provider.close()
        db.close()

    print_section("Smoke Suite Summary")
    print("Selected live cases:", len(selected_cases))
    print("Failures:", len(failures))

    for case_name, message in failures:
        print(f"- {case_name}: {message}")

    if failures:
        raise SystemExit(1)

    print("All selected chat-to-habit cases passed.")


if __name__ == "__main__":
    main()