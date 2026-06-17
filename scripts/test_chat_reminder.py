import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SMOKE_DATABASE_PATH = PROJECT_ROOT / "data" / "smoke_test_memora.db"
SMOKE_CHROMA_PATH = PROJECT_ROOT / "chroma_smoke_test"

os.environ["DATABASE_URL"] = f"sqlite:///{SMOKE_DATABASE_PATH.as_posix()}"
os.environ["CHROMA_PERSIST_DIR"] = SMOKE_CHROMA_PATH.as_posix()

sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.core.config import get_settings
from backend.app.db.init_db import create_db_and_tables, seed_default_user
from backend.app.db.models import Reminder
from backend.app.db.session import SessionLocal
from backend.app.schemas.chat import ChatRequest
from backend.app.services.chat import ChatService
from backend.app.services.context_builder import ContextBuilder
from backend.app.services.conversation import ConversationService
from backend.app.services.discovery import DiscoveryService
from backend.app.services.embedding import EmbeddingService
from backend.app.services.llm.provider import OpenAICompatibleLLMProvider
from backend.app.services.memory import MemoryService
from backend.app.services.memory_extraction import MemoryExtractionService
from backend.app.services.memory_indexing import MemoryIndexingService
from backend.app.services.reminder import ReminderService
from backend.app.services.response_generation import ResponseGenerationService
from backend.app.services.retrieval import RetrievalService
from backend.app.services.task import TaskService
from backend.app.services.vector_store import VectorStoreService
from backend.app.services.watchlist import WatchlistService


TEST_MESSAGE = "Remind me to watch Fight Club tomorrow evening."


def print_section(title: str) -> None:
    print("\n" + "=" * 80)
    print(title)
    print("=" * 80)


def print_json(title: str, value) -> None:
    print_section(title)
    print(json.dumps(value, indent=2, default=str))


def main() -> None:
    settings = get_settings()

    print_section("Memora Isolated Chat Reminder Smoke Test")
    print("Provider:", settings.llm_provider)
    print("Base URL:", settings.llm_base_url)
    print("Model:", settings.llm_model)
    print("API key configured:", bool(settings.llm_api_key))
    print("Smoke database:", settings.database_url)
    print("Smoke Chroma directory:", settings.chroma_persist_dir)
    print("Test message:", TEST_MESSAGE)

    if not settings.llm_api_key:
        print("\nLLM_API_KEY is missing in your .env file.")
        return

    create_db_and_tables()

    db = SessionLocal()
    llm_provider = OpenAICompatibleLLMProvider(settings=settings)

    try:
        seed_default_user(db)

        embedding_service = EmbeddingService()
        vector_store_service = VectorStoreService()

        chat_service = ChatService(
            conversation_service=ConversationService(db=db),
            discovery_service=DiscoveryService(llm_provider=llm_provider),
            memory_extraction_service=MemoryExtractionService(
                llm_provider=llm_provider
            ),
            memory_service=MemoryService(db=db),
            retrieval_service=RetrievalService(
                db=db,
                embedding_service=embedding_service,
                vector_store_service=vector_store_service,
            ),
            context_builder=ContextBuilder(),
            response_generation_service=ResponseGenerationService(
                llm_provider=llm_provider
            ),
            task_service=TaskService(db=db),
            watchlist_service=WatchlistService(db=db),
            reminder_service=ReminderService(db=db),
            memory_indexing_service=MemoryIndexingService(
                embedding_service=embedding_service,
                vector_store_service=vector_store_service,
            ),
        )

        response = chat_service.handle_message(
            request=ChatRequest(
                message=TEST_MESSAGE,
                user_id=settings.default_user_id,
            ),
            current_datetime=datetime.now(UTC),
        )

        print_json("Discovery Result", response.discovery.model_dump())

        print_section("Assistant Response")
        print(response.assistant_response)

        print_section("Created IDs")
        print("Conversation ID:", response.conversation_id)
        print("User message ID:", response.user_message_id)
        print("Assistant message ID:", response.assistant_message_id)
        print("Saved memory ID:", response.saved_memory_id)
        print("Created task ID:", response.created_task_id)
        print("Created watchlist item ID:", response.created_watchlist_item_id)
        print("Created reminder ID:", response.created_reminder_id)

        if response.created_reminder_id is None:
            print_section("Reminder Result")
            print("No reminder was created.")
            print(
                "Check whether Discovery returned primary_intent=create_reminder "
                "and whether Memory Extraction returned metadata.due_at."
            )
            return

        reminder = db.get(Reminder, response.created_reminder_id)

        if reminder is None:
            print_section("Reminder Result")
            print("Reminder ID was returned, but reminder was not found in SQLite.")
            return

        print_section("Saved Reminder")
        print("ID:", reminder.id)
        print("Title:", reminder.title)
        print("Note:", reminder.note)
        print("Status:", reminder.status)
        print("Priority:", reminder.priority)
        print("Due at:", reminder.due_at)
        print("Source message ID:", reminder.source_message_id)
        print("Source memory ID:", reminder.source_memory_id)
        print("Metadata:", reminder.reminder_metadata)

        print_section("Smoke Test Result")
        print("Memora real chat reminder flow worked successfully.")

    except httpx.HTTPStatusError as error:
        print_section("LLM Request Failed")
        print("Status code:", error.response.status_code)
        print("URL:", error.request.url)
        print("\nProvider response:")
        print(error.response.text)

    except httpx.RequestError as error:
        print_section("Network Request Failed")
        print(type(error).__name__ + ":", error)

    except Exception as error:
        print_section("Unexpected Error")
        print(type(error).__name__ + ":", error)
        raise

    finally:
        llm_provider.close()
        db.close()


if __name__ == "__main__":
    main()