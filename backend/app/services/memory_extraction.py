from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from pydantic import ValidationError

from backend.app.prompts.loader import render_prompt
from backend.app.schemas.discovery import DiscoveryResult
from backend.app.schemas.memory_extraction import MemoryExtractionResult
from backend.app.services.llm.json_parser import (
    LLMJSONParseError,
    parse_llm_json_object,
)
from backend.app.services.llm.provider import (
    LLMMessage,
    LLMRequest,
    OpenAICompatibleLLMProvider,
)


WEEKDAY_TO_INDEX = {
    "monday": 0,
    "mon": 0,
    "tuesday": 1,
    "tue": 1,
    "tues": 1,
    "wednesday": 2,
    "wed": 2,
    "thursday": 3,
    "thu": 3,
    "thur": 3,
    "thurs": 3,
    "friday": 4,
    "fri": 4,
    "saturday": 5,
    "sat": 5,
    "sunday": 6,
    "sun": 6,
}

WORD_NUMBER_TO_INT = {
    "once": 1,
    "one": 1,
    "twice": 2,
    "two": 2,
    "thrice": 3,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}

TIMEZONE_PATTERN = re.compile(r"\b[A-Z][A-Za-z_]+/[A-Z][A-Za-z_]+\b")


class MemoryExtractionServiceError(Exception):
    pass


class MemoryExtractionJSONError(MemoryExtractionServiceError):
    pass


class MemoryExtractionValidationError(MemoryExtractionServiceError):
    pass


class MemoryExtractionService:
    def __init__(self, llm_provider: OpenAICompatibleLLMProvider) -> None:
        self.llm_provider = llm_provider

    def extract(
        self,
        user_message: str,
        discovery_result: DiscoveryResult,
        current_datetime: datetime,
    ) -> MemoryExtractionResult:
        deterministic_result = self._extract_deterministically(
            user_message=user_message,
            discovery_result=discovery_result,
        )

        if deterministic_result is not None:
            return deterministic_result

        prompt = render_prompt(
            "memory_extraction",
            user_message=user_message,
            discovery_result=discovery_result.model_dump_json(),
            current_datetime=current_datetime.isoformat(),
        )

        response = self.llm_provider.chat(
            LLMRequest(
                messages=[
                    LLMMessage(
                        role="system",
                        content=prompt,
                    )
                ],
                temperature=0.1,
                max_tokens=1800,
            )
        )

        try:
            payload = parse_llm_json_object(response.content)
        except LLMJSONParseError as error:
            raise MemoryExtractionJSONError(
                f"LLM returned invalid memory extraction JSON: {error}"
            ) from error

        try:
            return MemoryExtractionResult(**payload)
        except ValidationError as error:
            raise MemoryExtractionValidationError(
                "LLM returned invalid memory extraction data"
            ) from error

    def _extract_deterministically(
        self,
        *,
        user_message: str,
        discovery_result: DiscoveryResult,
    ) -> MemoryExtractionResult | None:
        if (
            discovery_result.primary_intent != "create_habit"
            or discovery_result.memory_type != "habit"
        ):
            return None

        metadata = self._extract_habit_metadata(user_message)

        if metadata is None:
            return None

        return MemoryExtractionResult(
            raw_input=user_message,
            summary=self._habit_summary(metadata),
            intent="create_habit",
            memory_type="habit",
            importance_score=max(discovery_result.importance_score, 8),
            confidence_score=0.95,
            entities=self._habit_entities(metadata),
            keywords=self._habit_keywords(metadata),
            metadata=metadata,
        )

    def _extract_habit_metadata(
        self,
        user_message: str,
    ) -> dict[str, Any] | None:
        title = self._extract_habit_title(user_message)

        if title is None:
            return None

        normalized = self._normalize(user_message)

        if not self._has_enough_habit_schedule_detail(normalized):
            return {
                "habit_creation_ready": False,
                "title": title,
                "clarification_question": (
                    "How often do you want to complete this habit?"
                ),
            }

        days_of_week = self._extract_days_of_week(normalized)
        day_of_month = self._extract_day_of_month(normalized)
        reminder_times = self._extract_reminder_times(user_message)
        timezone = self._extract_timezone(user_message)

        frequency = self._extract_frequency(
            normalized=normalized,
            days_of_week=days_of_week,
            day_of_month=day_of_month,
        )
        schedule_mode = self._extract_schedule_mode(
            normalized=normalized,
            frequency=frequency,
            days_of_week=days_of_week,
            day_of_month=day_of_month,
        )
        target_count, target_unit = self._extract_target(
            normalized=normalized,
            frequency=frequency,
            days_of_week=days_of_week,
        )

        metadata: dict[str, Any] = {
            "habit_creation_ready": True,
            "title": title,
            "description": f"User wants to build the habit: {title}.",
            "frequency": frequency,
            "schedule_mode": schedule_mode,
            "target_count": target_count,
            "target_unit": target_unit,
            "days_of_week": days_of_week,
            "day_of_month": day_of_month,
            "monthly_overflow_policy": self._extract_monthly_overflow_policy(
                normalized=normalized,
                day_of_month=day_of_month,
            ),
            "timezone": timezone,
            "reminder_times": reminder_times,
        }

        return {
            key: value
            for key, value in metadata.items()
            if value is not None
        }

    def _has_enough_habit_schedule_detail(
        self,
        normalized: str,
    ) -> bool:
        return bool(
            re.search(
                r"\b(daily|weekly|monthly|every day|every week|every month|per day|per week|per month|times|once|twice|thrice|weekday|weekdays|weekend|weekends|monday|mon|tuesday|tue|wednesday|wed|thursday|thu|friday|fri|saturday|sat|sunday|sun|day \d{1,2}|remind me|at \d{1,2}\s?(am|pm)|timezone|\d+\s?(x|glasses|steps|pages|minutes))\b",
                normalized,
            )
        )

    def _extract_habit_title(
        self,
        user_message: str,
    ) -> str | None:
        patterns = (
            r"\bhabit named\s+(.+?)(?:\.|,|\bon\b|\bfor\b|\bevery\b|\bwith\b|\buse\b|\bremind\b|$)",
            r"\bcreate\s+(?:an?\s+)?(.+?)\s+habit\b",
            r"\bstart\s+(?:an?\s+)?(.+?)\s+habit\b",
            r"\btrack\s+my\s+(.+?)(?:\.|,|\bevery\b|\bfor\b|\bwith\b|\buse\b|\bremind\b|$)",
            r"\bi want to\s+(.+?)(?:\.|,|\bevery\b|\bdaily\b|\bweekly\b|\bmonthly\b|\bfor\b|\bat\b|\bwith\b|\bremind\b|$)",
            r"^(.+?)\s+(?:every day|daily|weekly|monthly|weekday|weekdays|weekend|weekends|every weekday|every weekdays|every weekend|every weekends|every morning|every night|every monday|every tuesday|every wednesday|every thursday|every friday|every saturday|every sunday)\b",
            r"^(.+?)\s+(?:\d+\s?(?:x|glasses|steps|pages|minutes)|once|twice|thrice|one|two|three|four|five|six|seven|eight|nine|ten)\b",
        )

        for pattern in patterns:
            match = re.search(
                pattern,
                user_message,
                flags=re.IGNORECASE,
            )

            if not match:
                continue

            title = self._clean_title(match.group(1))

            if title:
                return title

        return None

    def _clean_title(
        self,
        value: str,
    ) -> str | None:
        title = " ".join(value.strip().split())
        title = re.sub(
            r"^(a|an|the|named|to)\s+",
            "",
            title,
            flags=re.IGNORECASE,
        ).strip()
        title = re.sub(
            r"\s+(once|twice|thrice|one|two|three|four|five|six|seven|eight|nine|ten|\d+)\s+times?\s+per\s+(day|week|month).*$",
            "",
            title,
            flags=re.IGNORECASE,
        ).strip()
        title = re.sub(
            r"\s+(once|twice|thrice|one|two|three|four|five|six|seven|eight|nine|ten)\s+per\s+(day|week|month).*$",
            "",
            title,
            flags=re.IGNORECASE,
        ).strip()
        title = re.sub(
            r"\s+\d+\s?(x|glasses|steps|pages|minutes).*$",
            "",
            title,
            flags=re.IGNORECASE,
        ).strip()
        title = re.sub(
            r"\s+(daily|weekly|monthly|every day|every week|every month|weekday|weekdays|weekend|weekends|every weekday|every weekdays|every weekend|every weekends|every morning|every night).*$",
            "",
            title,
            flags=re.IGNORECASE,
        ).strip()
        title = re.sub(
            r"^(create|start|track|do|go to)\s+",
            "",
            title,
            flags=re.IGNORECASE,
        ).strip()

        if not title:
            return None

        return title[:120]

    def _extract_frequency(
        self,
        *,
        normalized: str,
        days_of_week: list[int],
        day_of_month: int | None,
    ) -> str:
        if day_of_month is not None or "month" in normalized:
            return "monthly"

        if (
            days_of_week
            or "week" in normalized
            or "weekday" in normalized
            or "weekdays" in normalized
            or "weekend" in normalized
            or "weekends" in normalized
        ):
            return "weekly"

        return "daily"

    def _extract_schedule_mode(
        self,
        *,
        normalized: str,
        frequency: str,
        days_of_week: list[int],
        day_of_month: int | None,
    ) -> str:
        if frequency == "weekly":
            if "any day" in normalized or "any days" in normalized:
                return "flexible"

            return "fixed" if days_of_week else "flexible"

        if frequency == "monthly":
            if "any day" in normalized or "any days" in normalized:
                return "flexible"

            return "fixed" if day_of_month is not None else "flexible"

        return "fixed"

    def _extract_target(
        self,
        *,
        normalized: str,
        frequency: str,
        days_of_week: list[int],
    ) -> tuple[int, str | None]:
        numeric_patterns = (
            r"\bcomplete it\s+(\d+)\s+times\b",
            r"\b(\d+)\s+times\s+(?:every|per|a)\s+(?:day|week|month)\b",
            r"\b(\d+)\s*(?:x)\s+(?:every|per|a)?\s*(?:day|week|month|daily|weekly|monthly)?\b",
        )

        for pattern in numeric_patterns:
            match = re.search(pattern, normalized)

            if match:
                return max(1, min(int(match.group(1)), 100)), "times"

        unit_match = re.search(
            r"\b(\d+)\s*(glasses|steps|pages|minutes)\b",
            normalized,
        )

        if unit_match:
            return max(1, min(int(unit_match.group(1)), 100)), unit_match.group(2)

        word_pattern = (
            r"\b(once|twice|thrice|one|two|three|four|five|six|seven|eight|nine|ten)"
            r"\s+(?:times?\s+)?(?:every|per|a)?\s*(?:day|week|month)\b"
        )
        word_match = re.search(word_pattern, normalized)

        if word_match:
            return WORD_NUMBER_TO_INT[word_match.group(1)], "times"

        if frequency == "weekly" and days_of_week:
            return len(days_of_week), "times"

        return 1, "times"

    def _extract_days_of_week(
        self,
        normalized: str,
    ) -> list[int]:
        if "weekday" in normalized or "weekdays" in normalized:
            return [0, 1, 2, 3, 4]

        if "weekend" in normalized or "weekends" in normalized:
            return [5, 6]

        days = []

        for day, index in WEEKDAY_TO_INDEX.items():
            if re.search(rf"\b{day}\b", normalized):
                days.append(index)

        compressed_match = re.search(
            r"\b(m\s+w\s+f|mon\s+wed\s+fri)\b",
            normalized,
        )

        if compressed_match:
            days.extend([0, 2, 4])

        return sorted(set(days))

    def _extract_day_of_month(
        self,
        normalized: str,
    ) -> int | None:
        patterns = (
            r"\bday\s+(\d{1,2})\b",
            r"\bon\s+the\s+(\d{1,2})(?:st|nd|rd|th)?\b",
            r"\bon\s+(\d{1,2})(?:st|nd|rd|th)?\s+of\b",
        )

        for pattern in patterns:
            match = re.search(pattern, normalized)

            if not match:
                continue

            day = int(match.group(1))

            if 1 <= day <= 31:
                return day

        return None

    def _extract_monthly_overflow_policy(
        self,
        *,
        normalized: str,
        day_of_month: int | None,
    ) -> str | None:
        if day_of_month is None:
            return None

        if "skip" in normalized:
            return "skip"

        if (
            "last day" in normalized
            or "no day" in normalized
            or "does not have" in normalized
            or "doesn't have" in normalized
        ):
            return "last_day"

        return "last_day"

    def _extract_reminder_times(
        self,
        user_message: str,
    ) -> list[str]:
        times: list[str] = []

        for match in re.finditer(
            r"\b(\d{1,2}):(\d{2})\b",
            user_message,
        ):
            hour = int(match.group(1))
            minute = int(match.group(2))

            if 0 <= hour <= 23 and 0 <= minute <= 59:
                formatted_time = f"{hour:02d}:{minute:02d}:00"

                if formatted_time not in times:
                    times.append(formatted_time)

        for match in re.finditer(
            r"\b(\d{1,2})(?::(\d{2}))?\s*(AM|PM|am|pm)\b",
            user_message,
        ):
            hour = int(match.group(1))
            minute = int(match.group(2) or "0")
            meridiem = match.group(3).lower()

            if meridiem == "pm" and hour != 12:
                hour += 12

            if meridiem == "am" and hour == 12:
                hour = 0

            if 0 <= hour <= 23 and 0 <= minute <= 59:
                formatted_time = f"{hour:02d}:{minute:02d}:00"

                if formatted_time not in times:
                    times.append(formatted_time)

        lowered = user_message.lower()

        if re.search(r"\bnoon\b", lowered) and "12:00:00" not in times:
            times.append("12:00:00")

        if re.search(r"\bmidnight\b", lowered) and "00:00:00" not in times:
            times.append("00:00:00")

        return sorted(times)

    def _extract_timezone(
        self,
        user_message: str,
    ) -> str | None:
        match = TIMEZONE_PATTERN.search(user_message)

        if match:
            return match.group(0)

        normalized = self._normalize(user_message)

        timezone_aliases = {
            "utc": "UTC",
            "gmt": "UTC",
            "ist": "Asia/Kolkata",
        }

        for alias, timezone in timezone_aliases.items():
            if re.search(rf"\b{alias}\b", normalized):
                return timezone

        return None

    def _habit_entities(
        self,
        metadata: dict[str, Any],
    ) -> list[dict[str, str | None]]:
        entities: list[dict[str, str | None]] = []

        if metadata.get("title"):
            entities.append(
                {
                    "text": str(metadata["title"]),
                    "type": "habit",
                    "normalized_value": str(metadata["title"]).lower(),
                }
            )

        if metadata.get("frequency"):
            entities.append(
                {
                    "text": str(metadata["frequency"]),
                    "type": "frequency",
                    "normalized_value": str(metadata["frequency"]),
                }
            )

        if metadata.get("target_unit"):
            entities.append(
                {
                    "text": str(metadata["target_unit"]),
                    "type": "target_unit",
                    "normalized_value": str(metadata["target_unit"]),
                }
            )

        for reminder_time in metadata.get("reminder_times", []):
            entities.append(
                {
                    "text": str(reminder_time),
                    "type": "time",
                    "normalized_value": str(reminder_time),
                }
            )

        return entities

    def _habit_keywords(
        self,
        metadata: dict[str, Any],
    ) -> list[str]:
        keywords = ["habit"]

        if metadata.get("frequency"):
            keywords.append(str(metadata["frequency"]))

        if metadata.get("title"):
            keywords.append(str(metadata["title"]).lower())

        if metadata.get("target_unit"):
            keywords.append(str(metadata["target_unit"]).lower())

        if metadata.get("reminder_times"):
            keywords.append("reminder")

        return list(dict.fromkeys(keywords))

    def _habit_summary(
        self,
        metadata: dict[str, Any],
    ) -> str:
        title = str(metadata.get("title") or "habit")
        frequency = str(metadata.get("frequency") or "habit")
        target_count = metadata.get("target_count")
        target_unit = metadata.get("target_unit") or "times"
        reminder_times = metadata.get("reminder_times") or []

        parts = [f"User wants to create a {frequency} habit named {title}"]

        if target_count:
            parts.append(f"with a target of {target_count} {target_unit}")

        if reminder_times:
            parts.append(f"with reminders at {', '.join(reminder_times)}")

        return " ".join(parts) + "."

    def _normalize(
        self,
        value: str,
    ) -> str:
        return " ".join(value.strip().lower().split())
