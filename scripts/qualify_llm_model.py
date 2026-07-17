from __future__ import annotations

import argparse
import sys
import time
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Callable, Protocol

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.core.config import Settings, get_settings
from backend.app.schemas.daily_briefing import (
    DailyBriefingSection,
    DailyBriefingSourceItem,
)
from backend.app.schemas.discovery import DiscoveryResult
from backend.app.services.daily_briefing_generation import (
    DailyBriefingGenerationService,
)
from backend.app.services.discovery import DiscoveryService
from backend.app.services.llm.provider import (
    LLMDataClassification,
    LLMRequest,
    LLMResponse,
    OpenAICompatibleLLMProvider,
)
from backend.app.services.memory_extraction import MemoryExtractionService
from backend.app.services.response_generation import ResponseGenerationService


DEFAULT_MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"
SYNTHETIC_NOW = datetime(2026, 7, 15, 8, 0, tzinfo=UTC)


class QualificationFailure(AssertionError):
    pass


class ChatProvider(Protocol):
    def chat(self, request: LLMRequest) -> LLMResponse: ...


@dataclass(slots=True)
class CallRecord:
    elapsed_seconds: float
    response: LLMResponse


@dataclass(slots=True)
class CaseResult:
    name: str
    passed: bool
    detail: str
    elapsed_seconds: float
    call_count: int
    total_tokens: int | None


@dataclass(slots=True)
class TrackingLLMProvider:
    provider: ChatProvider
    expected_model: str
    calls: list[CallRecord] = field(default_factory=list)

    def chat(self, request: LLMRequest) -> LLMResponse:
        started_at = time.perf_counter()
        public_request = request.model_copy(
            update={
                "data_classification": LLMDataClassification.PUBLIC,
            }
        )
        response = self.provider.chat(public_request)
        elapsed_seconds = time.perf_counter() - started_at
        self.calls.append(
            CallRecord(
                elapsed_seconds=elapsed_seconds,
                response=response,
            )
        )

        if not _model_matches(
            expected=self.expected_model,
            actual=response.model,
        ):
            raise QualificationFailure(
                "OpenRouter returned an unexpected model: "
                f"{response.model!r}."
            )

        return response


def qualification_settings(
    base_settings: Settings,
    *,
    model: str,
) -> Settings:
    return base_settings.model_copy(
        update={
            "llm_model": model,
            "llm_fallback_models": [],
            "llm_public_only_models": [],
            "llm_max_retries": 0,
        }
    )


def run_qualification(
    *,
    model: str,
    base_settings: Settings | None = None,
) -> list[CaseResult]:
    settings = qualification_settings(
        base_settings or get_settings(),
        model=model,
    )

    if not settings.llm_api_key:
        raise RuntimeError("LLM_API_KEY is not configured in .env.")

    provider = OpenAICompatibleLLMProvider(settings=settings)
    tracking_provider = TrackingLLMProvider(
        provider=provider,
        expected_model=model,
    )

    cases: tuple[tuple[str, Callable[[TrackingLLMProvider], str]], ...] = (
        ("discovery", _qualify_discovery),
        ("memory_extraction", _qualify_memory_extraction),
        ("grounded_response", _qualify_grounded_response),
        ("daily_briefing", _qualify_daily_briefing),
    )

    results: list[CaseResult] = []

    try:
        for name, case in cases:
            first_call_index = len(tracking_provider.calls)
            started_at = time.perf_counter()

            try:
                detail = case(tracking_provider)
                passed = True
            except Exception as error:
                detail = f"{type(error).__name__}: {error}"
                passed = False

            elapsed_seconds = time.perf_counter() - started_at
            case_calls = tracking_provider.calls[first_call_index:]
            token_values = [
                call.response.total_tokens
                for call in case_calls
                if call.response.total_tokens is not None
            ]

            results.append(
                CaseResult(
                    name=name,
                    passed=passed,
                    detail=detail,
                    elapsed_seconds=elapsed_seconds,
                    call_count=len(case_calls),
                    total_tokens=(sum(token_values) if token_values else None),
                )
            )
    finally:
        provider.close()

    return results


def _qualify_discovery(provider: TrackingLLMProvider) -> str:
    result = DiscoveryService(llm_provider=provider).discover(
        user_message=(
            "Would learning Spanish this year be a useful skill for travel?"
        ),
        current_datetime=SYNTHETIC_NOW,
    )

    if result.primary_intent != "general_question":
        raise QualificationFailure(
            f"Expected general_question, received {result.primary_intent!r}."
        )

    if result.should_store:
        raise QualificationFailure("A general question must not be stored.")

    return "Produced valid discovery JSON with the expected intent."


def _qualify_memory_extraction(provider: TrackingLLMProvider) -> str:
    user_message = "I want to read The Glass Orchard later."
    discovery = DiscoveryResult(
        primary_intent="create_watchlist_item",
        memory_candidate=True,
        memory_type="watchlist",
        importance_score=5,
        requires_llm_response=True,
        requires_action=True,
        action_type="create_watchlist_item",
        entities=["The Glass Orchard"],
        keywords=["book", "read"],
        should_store=True,
        reasoning="The user wants to save a book for later.",
    )

    result = MemoryExtractionService(llm_provider=provider).extract(
        user_message=user_message,
        discovery_result=discovery,
        current_datetime=SYNTHETIC_NOW,
    )

    if result.raw_input != user_message:
        raise QualificationFailure("Memory extraction changed the raw input.")

    if result.memory_type != "watchlist":
        raise QualificationFailure(
            f"Expected watchlist memory, received {result.memory_type!r}."
        )

    searchable_text = " ".join(
        [result.summary, *result.keywords]
    ).lower()
    if "glass orchard" not in searchable_text:
        raise QualificationFailure("Extracted memory lost the book title.")

    return "Produced schema-valid memory extraction without losing facts."


def _qualify_grounded_response(provider: TrackingLLMProvider) -> str:
    response = ResponseGenerationService(
        llm_provider=provider
    ).generate_response(
        user_message="When is my Project Lighthouse review?",
        retrieved_context=(
            "Project Lighthouse review is Thursday at 3:00 PM in Room 204."
        ),
        current_datetime=SYNTHETIC_NOW,
    )
    normalized = response.lower()

    if "thursday" not in normalized or "3" not in normalized:
        raise QualificationFailure(
            "Grounded response omitted the verified day or time."
        )

    return "Answered the question using the supplied synthetic context."


def _qualify_daily_briefing(provider: TrackingLLMProvider) -> str:
    sections = [
        DailyBriefingSection(
            section_type="tasks",
            title="Tasks",
            items=[
                DailyBriefingSourceItem(
                    source_type="tasks",
                    source_id=101,
                    title="Submit the Orion design draft",
                    summary="Due today at 11:00 AM.",
                    priority="urgent",
                    due_at="2026-07-15T11:00:00+00:00",
                )
            ],
        ),
        DailyBriefingSection(
            section_type="reminders",
            title="Reminders",
            items=[
                DailyBriefingSourceItem(
                    source_type="reminders",
                    source_id=202,
                    title="Call the Atlas clinic",
                    summary="Reminder for 4:30 PM.",
                    priority="high",
                    due_at="2026-07-15T16:30:00+00:00",
                )
            ],
        ),
    ]

    briefing = DailyBriefingGenerationService(
        llm_provider=provider
    ).generate_briefing_text(
        briefing_date=date(2026, 7, 15),
        sections=sections,
    )
    normalized = briefing.lower()

    if "orion" not in normalized or "atlas" not in normalized:
        raise QualificationFailure(
            "Briefing omitted one or more verified source items."
        )

    if len(briefing.split()) > 300:
        raise QualificationFailure("Briefing exceeded 300 words.")

    return "Generated a concise briefing grounded in every supplied item."


def _model_matches(*, expected: str, actual: str) -> bool:
    normalized_expected = expected.removesuffix(":free")
    normalized_actual = actual.removesuffix(":free")
    return normalized_actual == normalized_expected


def _print_results(*, model: str, results: list[CaseResult]) -> None:
    print("=" * 80)
    print("Memora LLM Model Qualification")
    print("=" * 80)
    print(f"Model: {model}")
    print("Data: synthetic only")
    print("Fallbacks: disabled")
    print("Provider retries: disabled")
    print()

    for result in results:
        status = "PASS" if result.passed else "FAIL"
        token_text = (
            str(result.total_tokens)
            if result.total_tokens is not None
            else "not reported"
        )
        print(f"[{status}] {result.name}")
        print(f"  Detail: {result.detail}")
        print(f"  Time: {result.elapsed_seconds:.2f}s")
        print(f"  Calls: {result.call_count}")
        print(f"  Tokens: {token_text}")

    passed_count = sum(result.passed for result in results)
    print("-" * 80)
    print(f"Passed: {passed_count}/{len(results)}")
    print(
        "Decision: "
        + (
            "QUALIFIED for fallback testing"
            if passed_count == len(results)
            else "NOT QUALIFIED"
        )
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Qualify one OpenRouter model for Memora workflows."
    )
    parser.add_argument(
        "--model",
        default=DEFAULT_MODEL,
        help="Exact OpenRouter model slug to test.",
    )
    args = parser.parse_args()

    try:
        results = run_qualification(model=args.model)
    except Exception as error:
        print(f"Qualification could not start: {type(error).__name__}: {error}")
        return 2

    _print_results(model=args.model, results=results)
    return 0 if all(result.passed for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
