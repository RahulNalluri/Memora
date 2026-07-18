from __future__ import annotations

import json
import logging
import re
from datetime import date
from typing import Protocol

from backend.app.core.config import get_settings
from backend.app.prompts.loader import load_prompt_template
from backend.app.schemas.daily_briefing import DailyBriefingSection
from backend.app.services.llm.provider import (
    LLMRequest,
    LLMWorkload,
    OpenAICompatibleLLMProvider,
)

logger = logging.getLogger(__name__)

MAX_DAILY_BRIEFING_WORDS = 300
MAX_DAILY_BRIEFING_CHARACTERS = 2500


class DailyBriefingGenerationServiceError(Exception):
    pass


class EmptyDailyBriefingContextError(DailyBriefingGenerationServiceError):
    pass


class EmptyDailyBriefingResponseError(DailyBriefingGenerationServiceError):
    pass


class DailyBriefingLLMClient(Protocol):
    def chat(self, request: LLMRequest):
        pass


class DailyBriefingGenerationService:
    def __init__(
        self,
        llm_provider: DailyBriefingLLMClient | None = None,
    ) -> None:
        self.llm_provider = llm_provider or OpenAICompatibleLLMProvider(
            settings=get_settings()
        )

    def generate_briefing_text(
        self,
        *,
        briefing_date: date,
        sections: list[DailyBriefingSection],
    ) -> str:
        if not sections:
            raise EmptyDailyBriefingContextError(
                "Daily briefing context cannot be empty."
            )

        system_prompt = load_prompt_template("daily_briefing")
        user_prompt = self._build_user_prompt(
            briefing_date=briefing_date,
            sections=sections,
        )

        response = self.llm_provider.chat(
            LLMRequest(
                messages=[
                    {
                        "role": "system",
                        "content": system_prompt,
                    },
                    {
                        "role": "user",
                        "content": user_prompt,
                    },
                ],
                temperature=0.2,
                max_tokens=700,
                workload=LLMWorkload.BACKGROUND,
            )
        )

        text = self._normalize_response(response.content)

        logger.info(
            "Daily briefing generated",
            extra={
                "briefing_date": briefing_date.isoformat(),
                "section_count": len(sections),
                "word_count": len(text.split()),
            },
        )

        return text

    def _build_user_prompt(
        self,
        *,
        briefing_date: date,
        sections: list[DailyBriefingSection],
    ) -> str:
        briefing_context = self._serialize_context(sections)

        return (
            f"Briefing Date:\n"
            f"{briefing_date.isoformat()}\n\n"
            f"Verified Structured Context:\n"
            f"{briefing_context}\n\n"
            f"Write the final daily briefing now."
        )

    def _serialize_context(
        self,
        sections: list[DailyBriefingSection],
    ) -> str:
        payload = [
            section.model_dump(mode="json")
            for section in sections
        ]

        return json.dumps(
            payload,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )

    def _normalize_response(
        self,
        value: str,
    ) -> str:
        cleaned = value.strip()

        if not cleaned:
            raise EmptyDailyBriefingResponseError(
                "LLM returned an empty daily briefing."
            )

        cleaned = re.sub(r"[ \t]+", " ", cleaned)
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)

        words = cleaned.split()

        if len(words) > MAX_DAILY_BRIEFING_WORDS:
            cleaned = " ".join(words[:MAX_DAILY_BRIEFING_WORDS])

        if len(cleaned) > MAX_DAILY_BRIEFING_CHARACTERS:
            cleaned = cleaned[:MAX_DAILY_BRIEFING_CHARACTERS].rstrip()

        return cleaned
