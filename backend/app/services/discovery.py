from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from backend.app.prompts.loader import render_discovery_prompt
from backend.app.schemas.discovery import DiscoveryResult
from backend.app.services.llm.provider import (
    LLMMessage,
    LLMRequest,
    OpenAICompatibleLLMProvider,
)
from backend.app.services.llm.structured_output import (
    StructuredOutputError,
    request_structured_output,
)


class DiscoveryServiceError(Exception):
    pass


class DiscoveryJSONError(DiscoveryServiceError):
    pass


class DiscoveryValidationError(DiscoveryServiceError):
    pass


@dataclass(frozen=True, slots=True)
class DeterministicIntentMatch:
    primary_intent: str
    memory_type: str | None
    action_type: str | None
    importance_score: int
    requires_action: bool
    requires_retrieval: bool = False
    retrieval_targets: list[str] | None = None
    should_store: bool = False
    keywords: list[str] | None = None
    reasoning: str = ""


IntentMatcher = Callable[[str], DeterministicIntentMatch | None]


class DiscoveryService:
    def __init__(
        self,
        llm_provider: OpenAICompatibleLLMProvider,
    ) -> None:
        self.llm_provider = llm_provider
        self.intent_matchers: tuple[IntentMatcher, ...] = (
            self._match_greeting,
            self._match_daily_briefing,
            self._match_create_habit,
            self._match_create_birthday,
            self._match_document_upload,
            self._match_document_question,
            self._match_create_reminder,
            self._match_create_task,
            self._match_create_watchlist_item,
        )

    def discover(
        self,
        user_message: str,
        current_datetime: datetime,
    ) -> DiscoveryResult:
        deterministic_result = self._discover_deterministically(
            user_message
        )

        if deterministic_result is not None:
            return deterministic_result

        prompt = render_discovery_prompt(
            user_message=user_message,
            current_datetime=current_datetime.isoformat(),
        )

        request = LLMRequest(
            messages=[
                LLMMessage(
                    role="system",
                    content=prompt,
                )
            ],
            temperature=0.1,
            max_tokens=2000,
        )

        try:
            return request_structured_output(
                llm_provider=self.llm_provider,
                request=request,
                response_model=DiscoveryResult,
            )
        except StructuredOutputError as error:
            if error.kind == "json":
                raise DiscoveryJSONError(
                    "LLM returned invalid JSON after structured-output "
                    "recovery."
                ) from error

            raise DiscoveryValidationError(
                "LLM returned invalid discovery data after "
                "structured-output recovery."
            ) from error

    def _discover_deterministically(
        self,
        user_message: str,
    ) -> DiscoveryResult | None:
        normalized = self._normalize_message(user_message)

        if not normalized:
            return self._result(
                primary_intent="unknown",
                memory_candidate=False,
                memory_type=None,
                importance_score=0,
                requires_llm_response=True,
                requires_action=False,
                action_type=None,
                should_store=False,
                reasoning="Empty message.",
            )

        for matcher in self.intent_matchers:
            match = matcher(normalized)

            if match is None:
                continue

            return self._result_from_match(
                match=match,
                user_message=user_message,
            )

        return None

    def _result_from_match(
        self,
        *,
        match: DeterministicIntentMatch,
        user_message: str,
    ) -> DiscoveryResult:
        return self._result(
            primary_intent=match.primary_intent,
            memory_candidate=match.should_store,
            memory_type=match.memory_type,
            importance_score=match.importance_score,
            requires_retrieval=match.requires_retrieval,
            retrieval_targets=match.retrieval_targets or [],
            requires_llm_response=True,
            requires_action=match.requires_action,
            action_type=match.action_type,
            entities=self._extract_simple_entities(user_message),
            keywords=match.keywords or [],
            sensitive_data_detected=False,
            sensitive_data_types=[],
            should_store=match.should_store,
            reasoning=match.reasoning,
        )

    def _result(
        self,
        *,
        primary_intent: str,
        memory_candidate: bool,
        memory_type: str | None,
        importance_score: int,
        requires_retrieval: bool = False,
        retrieval_targets: list[str] | None = None,
        requires_llm_response: bool,
        requires_action: bool,
        action_type: str | None,
        entities: list[str] | None = None,
        keywords: list[str] | None = None,
        sensitive_data_detected: bool = False,
        sensitive_data_types: list[str] | None = None,
        should_store: bool,
        reasoning: str,
    ) -> DiscoveryResult:
        return DiscoveryResult(
            primary_intent=primary_intent,
            secondary_intents=[],
            memory_candidate=memory_candidate,
            memory_type=memory_type,
            importance_score=importance_score,
            requires_retrieval=requires_retrieval,
            retrieval_targets=retrieval_targets or [],
            requires_llm_response=requires_llm_response,
            requires_action=requires_action,
            action_type=action_type,
            entities=entities or [],
            keywords=keywords or [],
            sensitive_data_detected=sensitive_data_detected,
            sensitive_data_types=sensitive_data_types or [],
            should_store=should_store,
            reasoning=reasoning,
        )

    def _match_greeting(
        self,
        normalized: str,
    ) -> DeterministicIntentMatch | None:
        if re.fullmatch(
            r"(hi|hello|hey|thanks|thank you|ok|okay|good morning|good evening|good night)( memora| there)?[!. ]*",
            normalized,
        ):
            return DeterministicIntentMatch(
                primary_intent="greeting",
                memory_type=None,
                action_type=None,
                importance_score=0,
                requires_action=False,
                should_store=False,
                keywords=[],
                reasoning="Message is a greeting or acknowledgement.",
            )

        return None

    def _match_daily_briefing(
        self,
        normalized: str,
    ) -> DeterministicIntentMatch | None:
        if any(
            phrase in normalized
            for phrase in {
                "daily briefing",
                "today's briefing",
                "todays briefing",
                "morning briefing",
                "brief me",
                "today summary",
                "summarize my day",
            }
        ):
            return DeterministicIntentMatch(
                primary_intent="daily_briefing",
                memory_type=None,
                action_type="generate_daily_briefing",
                importance_score=6,
                requires_action=True,
                requires_retrieval=True,
                retrieval_targets=[
                    "tasks",
                    "reminders",
                    "habits",
                    "birthdays",
                    "emails",
                    "daily_briefings",
                ],
                should_store=False,
                keywords=["daily briefing"],
                reasoning="User is asking for a daily briefing.",
            )

        return None

    def _match_create_habit(
        self,
        normalized: str,
    ) -> DeterministicIntentMatch | None:
        habit_patterns = (
            r"\b(create|add|start|track|build)\b.*\bhabit\b",
            r"\b(daily|weekly|monthly)\s+habit\b",
            r"\btrack my\b.*\b(workouts|exercise|reading|water|sleep)\b",
            r"\b(exercise|read|walk|drink water|meditate)\b.*\b(every day|daily|every morning|every night|per week|weekly|per month|monthly)\b",
        )

        if any(
            re.search(pattern, normalized)
            for pattern in habit_patterns
        ):
            return DeterministicIntentMatch(
                primary_intent="create_habit",
                memory_type="habit",
                action_type="create_habit",
                importance_score=8,
                requires_action=True,
                should_store=True,
                keywords=["habit"],
                reasoning="User wants to create or track a habit.",
            )

        return None

    def _match_document_upload(
        self,
        normalized: str,
    ) -> DeterministicIntentMatch | None:
        if (
            re.search(r"\b(save|store|remember|upload|add)\b", normalized)
            and re.search(
                r"\b(document|documents|doc|docs|file|files|pdf|pdfs|docx|certificate|aadhaar|aadhar|passport|pan card|resume|bill|report)\b",
                normalized,
            )
        ):
            return DeterministicIntentMatch(
                primary_intent="document_upload",
                memory_type="document",
                action_type="save_document",
                importance_score=8,
                requires_action=True,
                should_store=True,
                keywords=["document"],
                reasoning="User wants Memora to save a document.",
            )

        return None

    def _match_document_question(
        self,
        normalized: str,
    ) -> DeterministicIntentMatch | None:
        if (
            re.search(r"\b(send|show|find|get|open)\b", normalized)
            and re.search(
                r"\b(document|documents|doc|docs|file|files|pdf|pdfs|docx|certificate|aadhaar|aadhar|passport|pan card|resume|bill|report)\b",
                normalized,
            )
        ):
            return DeterministicIntentMatch(
                primary_intent="document_question",
                memory_type=None,
                action_type="search_documents",
                importance_score=7,
                requires_action=True,
                requires_retrieval=True,
                retrieval_targets=["documents"],
                should_store=False,
                keywords=["document"],
                reasoning="User wants to retrieve a saved document.",
            )

        return None

    def _match_create_reminder(
        self,
        normalized: str,
    ) -> DeterministicIntentMatch | None:
        if re.search(
            r"\bremind me\b|\bset a reminder\b|\bcreate a reminder\b",
            normalized,
        ):
            return DeterministicIntentMatch(
                primary_intent="create_reminder",
                memory_type="reminder",
                action_type="create_reminder",
                importance_score=8,
                requires_action=True,
                should_store=True,
                keywords=["reminder"],
                reasoning="User wants to create a reminder.",
            )

        if (
            "remember to" in normalized
            and self._contains_time_or_date_language(normalized)
        ):
            return DeterministicIntentMatch(
                primary_intent="create_reminder",
                memory_type="reminder",
                action_type="create_reminder",
                importance_score=8,
                requires_action=True,
                should_store=True,
                keywords=["reminder"],
                reasoning="User wants to remember something at a time or date.",
            )

        return None

    def _match_create_birthday(
        self,
        normalized: str,
    ) -> DeterministicIntentMatch | None:
        if re.search(
            r"\b(birthday|birth day|bday)\b",
            normalized,
        ):
            return DeterministicIntentMatch(
                primary_intent="create_birthday",
                memory_type="birthday",
                action_type="create_birthday",
                importance_score=9,
                requires_action=True,
                should_store=True,
                keywords=["birthday"],
                reasoning="User wants to save a birthday.",
            )

        return None

    def _match_create_task(
        self,
        normalized: str,
    ) -> DeterministicIntentMatch | None:
        task_patterns = (
            r"\b(i have to|i need to|need to|must|should)\b",
            r"\b(todo|to-do|task)\b",
            r"\b(buy|submit|finish|complete|send|call|pay|book)\b.+\b(today|tomorrow|tonight|this week|by|before)\b",
            r"^remember to\b",
        )

        if (
            any(re.search(pattern, normalized) for pattern in task_patterns)
            and not self._match_create_reminder(normalized)
            and not self._match_create_habit(normalized)
        ):
            return DeterministicIntentMatch(
                primary_intent="create_task",
                memory_type="task",
                action_type="create_task",
                importance_score=8,
                requires_action=True,
                should_store=True,
                keywords=["task"],
                reasoning="User wants to create a task.",
            )

        return None

    def _match_create_watchlist_item(
        self,
        normalized: str,
    ) -> DeterministicIntentMatch | None:
        if re.search(
            r"\b(i want to|want to|add)\b.*\b(watch|read|visit|view)\b",
            normalized,
        ):
            return DeterministicIntentMatch(
                primary_intent="create_watchlist_item",
                memory_type="watchlist",
                action_type="create_watchlist_item",
                importance_score=5,
                requires_action=True,
                should_store=True,
                keywords=["watchlist"],
                reasoning="User wants to add something to the watchlist.",
            )

        return None

    def _contains_time_or_date_language(
        self,
        normalized: str,
    ) -> bool:
        return bool(
            re.search(
                r"\b(today|tomorrow|tonight|morning|evening|night|next week|this week|weekend|monday|tuesday|wednesday|thursday|friday|saturday|sunday|\d{1,2}\s?(am|pm)|\d{1,2}:\d{2})\b",
                normalized,
            )
        )

    def _extract_simple_entities(
        self,
        user_message: str,
    ) -> list[str]:
        entities: list[str] = []

        patterns = (
            r"https?://[^\s]+",
            r'"([^"]+)"',
            r"'([^']+)'",
            r"\b\d{1,2}:\d{2}\s?(?:AM|PM|am|pm)?\b",
            r"\b\d{1,2}\s?(?:AM|PM|am|pm)\b",
            r"\b(?:today|tomorrow|tonight|this weekend|next week|this week)\b",
            r"\b(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\b",
            r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,4}\b",
        )

        for pattern in patterns:
            for match in re.finditer(pattern, user_message):
                value = (
                    match.group(1)
                    if match.lastindex
                    else match.group(0)
                )
                cleaned = value.strip()

                if cleaned and cleaned not in entities:
                    entities.append(cleaned)

                if len(entities) >= 8:
                    return entities

        return entities

    def _normalize_message(
        self,
        value: str,
    ) -> str:
        return " ".join(value.strip().lower().split())
