from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from backend.app.prompts.loader import render_prompt
from backend.app.schemas.discovery import DiscoveryResult
from backend.app.schemas.memory_extraction import MemoryExtractionResult
from backend.app.services.llm.provider import (
    LLMMessage,
    LLMRequest,
    OpenAICompatibleLLMProvider,
)
from backend.app.services.llm.structured_output import (
    StructuredOutputError,
    request_structured_output,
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

MONTH_NAME_TO_INT = {
    "january": 1,
    "jan": 1,
    "february": 2,
    "feb": 2,
    "march": 3,
    "mar": 3,
    "april": 4,
    "apr": 4,
    "may": 5,
    "june": 6,
    "jun": 6,
    "july": 7,
    "jul": 7,
    "august": 8,
    "aug": 8,
    "september": 9,
    "sep": 9,
    "sept": 9,
    "october": 10,
    "oct": 10,
    "november": 11,
    "nov": 11,
    "december": 12,
    "dec": 12,
}

MONTH_TO_NUMBER = {
    "january": 1,
    "jan": 1,
    "february": 2,
    "feb": 2,
    "march": 3,
    "mar": 3,
    "april": 4,
    "apr": 4,
    "may": 5,
    "june": 6,
    "jun": 6,
    "july": 7,
    "jul": 7,
    "august": 8,
    "aug": 8,
    "september": 9,
    "sep": 9,
    "sept": 9,
    "october": 10,
    "oct": 10,
    "november": 11,
    "nov": 11,
    "december": 12,
    "dec": 12,
}

RELATIONSHIP_WORDS = {
    "brother",
    "cousin",
    "dad",
    "daughter",
    "father",
    "friend",
    "grandfather",
    "grandmother",
    "mom",
    "mother",
    "sister",
    "son",
    "uncle",
    "aunt",
    "wife",
    "husband",
}


class MemoryExtractionServiceError(Exception):
    pass


class MemoryExtractionJSONError(MemoryExtractionServiceError):
    pass


class MemoryExtractionValidationError(MemoryExtractionServiceError):
    pass


class MemoryExtractionService:
    def __init__(
        self,
        llm_provider: OpenAICompatibleLLMProvider,
        default_timezone: str = "UTC",
    ) -> None:
        self.llm_provider = llm_provider
        try:
            self.default_timezone = ZoneInfo(default_timezone)
        except ZoneInfoNotFoundError as error:
            raise ValueError(
                f"Unknown default timezone: {default_timezone}"
            ) from error

    def extract(
        self,
        user_message: str,
        discovery_result: DiscoveryResult,
        current_datetime: datetime,
    ) -> MemoryExtractionResult:
        deterministic_result = self._extract_deterministically(
            user_message=user_message,
            discovery_result=discovery_result,
            current_datetime=current_datetime,
        )

        if deterministic_result is not None:
            return deterministic_result

        prompt = render_prompt(
            "memory_extraction",
            user_message=user_message,
            discovery_result=discovery_result.model_dump_json(),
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
            max_tokens=1800,
        )

        try:
            return request_structured_output(
                llm_provider=self.llm_provider,
                request=request,
                response_model=MemoryExtractionResult,
            )
        except StructuredOutputError as error:
            if error.kind == "json":
                raise MemoryExtractionJSONError(
                    "LLM returned invalid memory extraction JSON after "
                    "structured-output recovery."
                ) from error

            raise MemoryExtractionValidationError(
                "LLM returned invalid memory extraction data after "
                "structured-output recovery."
            ) from error

    def _extract_deterministically(
        self,
        *,
        user_message: str,
        discovery_result: DiscoveryResult,
        current_datetime: datetime,
    ) -> MemoryExtractionResult | None:
        if (
            discovery_result.primary_intent == "create_birthday"
            and discovery_result.memory_type == "birthday"
        ):
            birthday_metadata = self._extract_birthday_metadata(
                user_message
            )

            if birthday_metadata is None:
                return None

            return MemoryExtractionResult(
                raw_input=user_message,
                summary=self._birthday_summary(birthday_metadata),
                intent="create_birthday",
                memory_type="birthday",
                importance_score=max(
                    discovery_result.importance_score,
                    9,
                ),
                confidence_score=0.95,
                entities=self._birthday_entities(birthday_metadata),
                keywords=self._birthday_keywords(birthday_metadata),
                metadata=birthday_metadata,
            )

        if (
            discovery_result.primary_intent == "create_task"
            and discovery_result.memory_type == "task"
        ):
            task_metadata = self._extract_task_metadata(
                user_message=user_message,
                current_datetime=current_datetime,
            )

            if task_metadata is None:
                return None

            title = str(task_metadata["title"])
            summary_title = f"{title[0].lower()}{title[1:]}"
            return MemoryExtractionResult(
                raw_input=user_message,
                summary=f"User needs to {summary_title}.",
                intent="create_task",
                memory_type="task",
                importance_score=max(discovery_result.importance_score, 7),
                confidence_score=0.94,
                entities=self._task_entities(task_metadata),
                keywords=self._task_keywords(task_metadata),
                metadata=task_metadata,
            )

        if (
            discovery_result.primary_intent == "create_reminder"
            and discovery_result.memory_type == "reminder"
        ):
            reminder_metadata = self._extract_reminder_metadata(
                user_message=user_message,
                current_datetime=current_datetime,
            )

            if reminder_metadata is None:
                return None

            title = str(reminder_metadata["title"])
            summary_title = f"{title[0].lower()}{title[1:]}"
            return MemoryExtractionResult(
                raw_input=user_message,
                summary=f"User wants a reminder to {summary_title}.",
                intent="create_reminder",
                memory_type="reminder",
                importance_score=max(discovery_result.importance_score, 7),
                confidence_score=0.94,
                entities=self._reminder_entities(reminder_metadata),
                keywords=self._reminder_keywords(reminder_metadata),
                metadata=reminder_metadata,
            )

        if (
            discovery_result.primary_intent == "document_upload"
            and discovery_result.memory_type == "document"
        ):
            document_metadata = self._extract_document_metadata(user_message)

            return MemoryExtractionResult(
                raw_input=user_message,
                summary=self._document_summary(document_metadata),
                intent="document_upload",
                memory_type="document",
                importance_score=max(discovery_result.importance_score, 8),
                confidence_score=0.9,
                entities=self._document_entities(document_metadata),
                keywords=self._document_keywords(document_metadata),
                metadata=document_metadata,
            )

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

    def _extract_task_metadata(
        self,
        *,
        user_message: str,
        current_datetime: datetime,
    ) -> dict[str, Any] | None:
        title = self._extract_task_title(user_message)

        if not title:
            return None

        due_text, due_date = self._extract_task_due_date(
            user_message=user_message,
            current_datetime=current_datetime,
        )
        normalized = self._normalize(user_message)
        priority = "urgent" if "urgent" in normalized else "medium"

        metadata: dict[str, Any] = {
            "title": title,
            "priority_hint": priority,
        }

        if due_text is not None:
            metadata["due_text"] = due_text

        if due_date is not None:
            metadata["due_date"] = due_date.isoformat()

        return metadata

    def _extract_task_title(self, user_message: str) -> str | None:
        title = " ".join(user_message.strip().split()).strip(" .,-")
        title = re.sub(
            r"^(?:please\s+)?(?:can\s+you\s+)?",
            "",
            title,
            flags=re.IGNORECASE,
        )
        title = re.sub(
            r"^(?:i\s+)?(?:need|have)\s+to\s+",
            "",
            title,
            flags=re.IGNORECASE,
        )
        title = re.sub(
            r"^(?:create|add|make|set)\s+"
            r"(?:(?:me\s+)?(?:a|an)\s+)?(?:new\s+)?task\s*"
            r"(?:to|for)?\s*",
            "",
            title,
            flags=re.IGNORECASE,
        )
        title = re.sub(
            r"^(?:create|add|make|set)\s+"
            r"(?:(?:me\s+)?(?:a|an)\s+)?",
            "",
            title,
            flags=re.IGNORECASE,
        )
        title = re.sub(
            r"\s+(?:by|on|before)\s+"
            r"(?:the\s+)?(?:\d{1,2}(?:st|nd|rd|th)?\s+)?"
            r"(?:[a-z]+)(?:\s+\d{4})?"
            r"(?:\s+this\s+month)?"
            r"(?:\s+at\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?)?$",
            "",
            title,
            flags=re.IGNORECASE,
        )
        title = re.sub(
            r"\s+(?:today|tomorrow|tonight)"
            r"(?:\s+at\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?)?$",
            "",
            title,
            flags=re.IGNORECASE,
        )
        title = re.sub(
            r"\s+task(?:\s+(?:for|by|on)\s+.+)?$",
            "",
            title,
            flags=re.IGNORECASE,
        ).strip(" .,-")

        if not title:
            return None

        return f"{title[0].upper()}{title[1:]}"[:120]

    def _extract_task_due_date(
        self,
        *,
        user_message: str,
        current_datetime: datetime,
    ) -> tuple[str | None, datetime | None]:
        normalized = self._normalize(user_message)
        reference_datetime = current_datetime
        if (
            current_datetime.tzinfo is not None
            and current_datetime.utcoffset() is not None
        ):
            reference_datetime = current_datetime.astimezone(
                self.default_timezone
            )
        due_date: datetime | None = None
        due_text: str | None = None

        relative_match = re.search(
            r"\b(today|tomorrow|tonight)\b",
            normalized,
        )
        if relative_match:
            due_text = relative_match.group(1)
            day_offset = 1 if due_text == "tomorrow" else 0
            due_date = reference_datetime + timedelta(days=day_offset)
        else:
            date_match = re.search(
                r"\b(?P<day>\d{1,2})(?:st|nd|rd|th)?\s+"
                r"(?P<month>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|"
                r"apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|"
                r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|"
                r"dec(?:ember)?)(?:\s+(?P<year>\d{4}))?\b",
                normalized,
            )

            if date_match:
                day = int(date_match.group("day"))
                month = MONTH_TO_NUMBER[date_match.group("month")]
                year = int(date_match.group("year") or reference_datetime.year)

                try:
                    due_date = reference_datetime.replace(
                        year=year,
                        month=month,
                        day=day,
                    )
                except ValueError:
                    return None, None

                if (
                    date_match.group("year") is None
                    and due_date.date() < reference_datetime.date()
                ):
                    due_date = due_date.replace(year=year + 1)

                due_text = date_match.group(0)

        if due_date is None:
            return None, None

        time_match = re.search(
            r"\bat\s+(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s*"
            r"(?P<period>am|pm)?\b",
            normalized,
        )
        if time_match is None:
            time_match = re.search(
                r"\b(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s*"
                r"(?P<period>am|pm)\b",
                normalized,
            )
        if time_match:
            hour = int(time_match.group("hour"))
            minute = int(time_match.group("minute") or 0)
            period = time_match.group("period")

            if minute > 59 or hour > (12 if period else 23):
                return due_text, None

            if period:
                hour %= 12
                if period == "pm":
                    hour += 12

            due_date = due_date.replace(
                hour=hour,
                minute=minute,
                second=0,
                microsecond=0,
            )
            time_text = re.sub(
                r"^at\s+",
                "",
                time_match.group(0),
            ).strip()
            due_text = f"{due_text} at {time_text}"
        else:
            due_date = due_date.replace(
                hour=23,
                minute=59,
                second=0,
                microsecond=0,
            )

        return due_text, due_date

    def _task_entities(
        self,
        metadata: dict[str, Any],
    ) -> list[dict[str, str]]:
        entities = [
            {
                "text": str(metadata["title"]),
                "type": "task",
                "normalized_value": str(metadata["title"]).casefold(),
            }
        ]

        if metadata.get("due_text"):
            entities.append(
                {
                    "text": str(metadata["due_text"]),
                    "type": "date",
                    "normalized_value": str(metadata.get("due_date", "")),
                }
            )

        return entities

    def _task_keywords(self, metadata: dict[str, Any]) -> list[str]:
        ignored = {"a", "an", "the", "to", "for", "task"}
        keywords = ["task"]

        for word in re.findall(r"[a-z0-9]+", str(metadata["title"]).casefold()):
            if word not in ignored and word not in keywords:
                keywords.append(word)

        return keywords[:12]

    def _extract_reminder_metadata(
        self,
        *,
        user_message: str,
        current_datetime: datetime,
    ) -> dict[str, Any] | None:
        title = self._extract_reminder_title(user_message)

        if not title:
            return None

        has_date = self._contains_reminder_date(user_message)
        has_time = self._contains_reminder_time(user_message)
        due_text, due_at = self._extract_task_due_date(
            user_message=user_message,
            current_datetime=current_datetime,
        )
        metadata: dict[str, Any] = {
            "title": title,
            "priority_hint": (
                "urgent"
                if "urgent" in self._normalize(user_message)
                else "medium"
            ),
            "reminder_creation_ready": has_date and has_time,
        }

        missing_fields: list[str] = []
        if not has_date:
            missing_fields.append("date")
        if not has_time:
            missing_fields.append("time")

        if missing_fields:
            metadata["missing_fields"] = missing_fields
            metadata["clarification_question"] = (
                self._reminder_clarification_question(
                    missing_fields=missing_fields,
                    due_text=due_text,
                )
            )
            return metadata

        if due_at is None:
            metadata["reminder_creation_ready"] = False
            metadata["missing_fields"] = ["date", "time"]
            metadata["clarification_question"] = (
                "What date and time should I remind you?"
            )
            return metadata

        normalized = self._normalize(user_message)
        if not re.search(
            r"(?:\bat\s+)?\d{1,2}(?::\d{2})?\s*(?:am|pm)\b",
            normalized,
        ):
            default_hour = 9
            if "afternoon" in normalized:
                default_hour = 14
            elif "evening" in normalized:
                default_hour = 18
            elif "night" in normalized or "tonight" in normalized:
                default_hour = 20
            elif "noon" in normalized:
                default_hour = 12
            elif "midnight" in normalized:
                default_hour = 0

            due_at = due_at.replace(hour=default_hour, minute=0)

        metadata["due_text"] = due_text
        metadata["due_at"] = due_at.isoformat()
        return metadata

    def _contains_reminder_date(self, user_message: str) -> bool:
        normalized = self._normalize(user_message)
        if re.search(r"\b(?:today|tomorrow|tonight)\b", normalized):
            return True

        return bool(
            re.search(
                r"\b\d{1,2}(?:st|nd|rd|th)?\s+"
                r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|"
                r"may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|"
                r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|"
                r"dec(?:ember)?)\b",
                normalized,
            )
        )

    def _contains_reminder_time(self, user_message: str) -> bool:
        normalized = self._normalize(user_message)
        if re.search(
            r"(?:\bat\s+)?\d{1,2}(?::\d{2})?\s*(?:am|pm)\b",
            normalized,
        ):
            return True

        if re.search(r"\bat\s+\d{1,2}(?::\d{2})?\b", normalized):
            return True

        return bool(
            re.search(
                r"\b(?:morning|afternoon|evening|night|noon|midnight)\b",
                normalized,
            )
        )

    def _reminder_clarification_question(
        self,
        *,
        missing_fields: list[str],
        due_text: str | None,
    ) -> str:
        if missing_fields == ["date", "time"]:
            return "What date and time should I remind you?"

        if missing_fields == ["time"]:
            date_label = due_text or "that day"
            return f"What time {date_label} should I remind you?"

        return "Which day should I schedule that for?"

    def _extract_reminder_title(self, user_message: str) -> str | None:
        title = " ".join(user_message.strip().split()).strip(" .,-")
        title = re.sub(
            r"^(?:please\s+)?(?:can\s+you\s+)?(?:remind(?:\s+me)?\s+to|"
            r"set\s+(?:me\s+)?a\s+reminder\s+to|remember\s+to)\s+",
            "",
            title,
            flags=re.IGNORECASE,
        )
        title = re.sub(
            r"\s+(?:at\s+)?(?:today|tomorrow|tonight)"
            r"(?:\s+(?:morning|afternoon|evening|night))?"
            r"(?:\s+at\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?)?$",
            "",
            title,
            flags=re.IGNORECASE,
        )
        title = re.sub(
            r"\s+at\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?$",
            "",
            title,
            flags=re.IGNORECASE,
        ).strip(" .,-")

        if not title:
            return None

        return f"{title[0].upper()}{title[1:]}"[:120]

    def _reminder_entities(
        self,
        metadata: dict[str, Any],
    ) -> list[dict[str, str]]:
        entities = [
            {
                "text": str(metadata["title"]),
                "type": "reminder",
                "normalized_value": str(metadata["title"]).casefold(),
            }
        ]

        if metadata.get("due_text"):
            entities.append(
                {
                    "text": str(metadata["due_text"]),
                    "type": "date",
                    "normalized_value": str(metadata.get("due_at", "")),
                }
            )

        return entities

    def _reminder_keywords(self, metadata: dict[str, Any]) -> list[str]:
        ignored = {"a", "an", "the", "to", "for", "reminder"}
        keywords = ["reminder"]

        for word in re.findall(r"[a-z0-9]+", str(metadata["title"]).casefold()):
            if word not in ignored and word not in keywords:
                keywords.append(word)

        return keywords[:12]

    def _extract_birthday_metadata(
        self,
        user_message: str,
    ) -> dict[str, Any] | None:
        birthday_date = self._extract_birthday_date(user_message)

        if birthday_date is None:
            return None

        name = self._extract_birthday_name(
            user_message=user_message,
            date_text=birthday_date["date_text"],
        )

        if name is None:
            return None

        relationship = self._extract_relationship(user_message)
        email = self._extract_email(user_message)
        phone = self._extract_phone(user_message)
        reminder_times = self._extract_reminder_times(user_message)
        timezone = self._extract_timezone(user_message)
        reminder_days_before = self._extract_birthday_reminder_days(
            user_message
        )

        metadata: dict[str, Any] = {
            "birthday_creation_ready": True,
            "name": name,
            "birth_month": birthday_date["birth_month"],
            "birth_day": birthday_date["birth_day"],
            "birth_year": birthday_date.get("birth_year"),
            "relationship": relationship,
            "email": email,
            "phone": phone,
            "timezone": timezone,
            "reminder_days_before": reminder_days_before,
            "reminder_time": reminder_times[0] if reminder_times else None,
            "leap_day_policy": self._extract_leap_day_policy(user_message),
        }

        return {
            key: value
            for key, value in metadata.items()
            if value is not None
        }

    def _extract_document_metadata(
        self,
        user_message: str,
    ) -> dict[str, Any]:
        normalized = self._normalize(user_message)
        document_type = self._infer_document_type(normalized)
        owner_name = self._extract_document_owner(user_message)
        title = self._extract_document_title(
            user_message=user_message,
            owner_name=owner_name,
            document_type=document_type,
        )

        return {
            "title": title,
            "document_type": document_type,
            "owner_name": owner_name,
            "sensitivity": self._infer_document_sensitivity(
                document_type=document_type,
                normalized=normalized,
            ),
        }

    def _extract_document_title(
        self,
        *,
        user_message: str,
        owner_name: str | None,
        document_type: str,
    ) -> str:
        quoted = re.search(r'"([^"]+)"|' r"'([^']+)'", user_message)

        if quoted:
            return self._clean_document_title(
                quoted.group(1) or quoted.group(2)
            )

        patterns = (
            r"\bsave\s+(?:this\s+)?(?:document|file|pdf|docx)\s+as\s+(.+?)(?:\.|,|$)",
            r"\bremember\s+(?:this\s+)?(?:document|file|pdf|docx)\s+as\s+(.+?)(?:\.|,|$)",
            r"\b(?:my|the)\s+(.+?)(?:\s+document|\s+file|\s+pdf|\.|,|$)",
        )

        for pattern in patterns:
            match = re.search(pattern, user_message, flags=re.IGNORECASE)

            if match:
                title = self._clean_document_title(match.group(1))

                if title:
                    return title

        readable_type = document_type.replace("_", " ").title()

        if owner_name:
            return f"{owner_name} {readable_type}"

        return readable_type

    def _clean_document_title(self, value: str) -> str:
        title = " ".join(value.strip().split())
        title = re.sub(
            r"\b(send|save|store|remember|whenever|necessary|later)\b",
            "",
            title,
            flags=re.IGNORECASE,
        )
        title = " ".join(title.split()).strip(" .,-")
        return (title or "Document")[:255]

    def _extract_document_owner(
        self,
        user_message: str,
    ) -> str | None:
        owner_patterns = (
            r"\b([A-Z][a-z]+)'s\s+(?:aadhaar|aadhar|passport|pan card|income certificate|certificate|resume|bill|report|document|file)\b",
            r"\b(?:owner|for)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b",
        )

        for pattern in owner_patterns:
            match = re.search(pattern, user_message)

            if match:
                return " ".join(match.group(1).split())[:255]

        lowered = user_message.lower()

        if re.search(r"\b(my|mine)\b", lowered):
            return None

        relationship_match = re.search(
            r"\b(father|mother|dad|mom|brother|sister|wife|husband)'?s?\b",
            lowered,
        )

        if relationship_match:
            return relationship_match.group(1).title()

        return None

    def _infer_document_type(self, normalized: str) -> str:
        if re.search(r"\b(aadhaar|aadhar|passport|pan card|license|licence)\b", normalized):
            return "identity"

        if "income certificate" in normalized:
            return "income_certificate"

        if "resume" in normalized or "cv" in normalized:
            return "resume"

        if "bill" in normalized or "invoice" in normalized:
            return "bill"

        if "medical" in normalized or "health" in normalized or "report" in normalized:
            return "medical"

        if "legal" in normalized or "agreement" in normalized:
            return "legal"

        if "certificate" in normalized:
            return "certificate"

        return "other"

    def _infer_document_sensitivity(
        self,
        *,
        document_type: str,
        normalized: str,
    ) -> str:
        if document_type in {"identity", "medical", "legal"}:
            return "restricted"

        if re.search(r"\b(aadhaar|aadhar|pan card|passport)\b", normalized):
            return "restricted"

        if document_type in {"income_certificate", "certificate"}:
            return "high"

        return "medium"

    def _document_summary(self, metadata: dict[str, Any]) -> str:
        title = str(metadata.get("title") or "document")
        owner_name = metadata.get("owner_name")
        document_type = str(metadata.get("document_type") or "other").replace(
            "_",
            " ",
        )

        if owner_name:
            return f"User saved {owner_name}'s {document_type} document named {title}."

        return f"User saved a {document_type} document named {title}."

    def _document_entities(
        self,
        metadata: dict[str, Any],
    ) -> list[dict[str, str | None]]:
        entities: list[dict[str, str | None]] = []

        if metadata.get("title"):
            entities.append(
                {
                    "text": str(metadata["title"]),
                    "type": "document",
                    "normalized_value": str(metadata["title"]).lower(),
                }
            )

        if metadata.get("owner_name"):
            entities.append(
                {
                    "text": str(metadata["owner_name"]),
                    "type": "person",
                    "normalized_value": str(metadata["owner_name"]).lower(),
                }
            )

        return entities

    def _document_keywords(
        self,
        metadata: dict[str, Any],
    ) -> list[str]:
        keywords = ["document"]

        if metadata.get("document_type"):
            keywords.append(str(metadata["document_type"]).replace("_", " "))

        if metadata.get("title"):
            keywords.extend(str(metadata["title"]).lower().split())

        if metadata.get("owner_name"):
            keywords.append(str(metadata["owner_name"]).lower())

        return list(dict.fromkeys(keywords))[:20]

    def _extract_birthday_date(
        self,
        user_message: str,
    ) -> dict[str, Any] | None:
        month_names = "|".join(MONTH_NAME_TO_INT)

        month_first = re.search(
            rf"\b({month_names})\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?\b",
            user_message,
            flags=re.IGNORECASE,
        )

        if month_first:
            return self._birthday_date_payload(
                month=MONTH_NAME_TO_INT[month_first.group(1).lower()],
                day=int(month_first.group(2)),
                year=(
                    int(month_first.group(3))
                    if month_first.group(3)
                    else None
                ),
                date_text=month_first.group(0),
            )

        day_first = re.search(
            rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({month_names})(?:,?\s+(\d{{4}}))?\b",
            user_message,
            flags=re.IGNORECASE,
        )

        if day_first:
            return self._birthday_date_payload(
                month=MONTH_NAME_TO_INT[day_first.group(2).lower()],
                day=int(day_first.group(1)),
                year=(
                    int(day_first.group(3))
                    if day_first.group(3)
                    else None
                ),
                date_text=day_first.group(0),
            )

        numeric = re.search(
            r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{4}))?\b",
            user_message,
        )

        if numeric:
            return self._birthday_date_payload(
                month=int(numeric.group(1)),
                day=int(numeric.group(2)),
                year=(
                    int(numeric.group(3))
                    if numeric.group(3)
                    else None
                ),
                date_text=numeric.group(0),
            )

        return None

    def _birthday_date_payload(
        self,
        *,
        month: int,
        day: int,
        year: int | None,
        date_text: str,
    ) -> dict[str, Any] | None:
        if not 1 <= month <= 12 or not 1 <= day <= 31:
            return None

        return {
            "birth_month": month,
            "birth_day": day,
            "birth_year": year,
            "date_text": date_text,
        }

    def _extract_birthday_name(
        self,
        *,
        user_message: str,
        date_text: str,
    ) -> str | None:
        escaped_date = re.escape(date_text)
        patterns = (
            rf"\bremember\s+(.+?)'s\s+(?:birthday|birth day|bday)\s+(?:is|on)\s+{escaped_date}",
            rf"\b(.+?)'s\s+(?:birthday|birth day|bday)\s+(?:is|on)\s+{escaped_date}",
            rf"\b(?:birthday|birth day|bday)\s+(?:of|for)\s+(.+?)\s+(?:is|on)\s+{escaped_date}",
            rf"\b(.+?)\s+(?:birthday|birth day|bday)\s+(?:is|on)\s+{escaped_date}",
            rf"\b(?:save|add|create|remember)\s+(.+?)\s+(?:birthday|birth day|bday).*?{escaped_date}",
        )

        for pattern in patterns:
            match = re.search(
                pattern,
                user_message,
                flags=re.IGNORECASE,
            )

            if not match:
                continue

            name = self._clean_birthday_name(match.group(1))

            if name:
                return name

        before_birthday = re.split(
            r"\b(?:birthday|birth day|bday)\b",
            user_message,
            maxsplit=1,
            flags=re.IGNORECASE,
        )[0]
        return self._clean_birthday_name(before_birthday)

    def _clean_birthday_name(
        self,
        value: str,
    ) -> str | None:
        name = " ".join(value.strip().split())
        name = re.sub(
            r"^(remember|save|add|create|my|the|a|an)\s+",
            "",
            name,
            flags=re.IGNORECASE,
        ).strip()
        name = name.strip(" .,'\"")

        if not name:
            return None

        if name.lower() in {"birthday", "birth day", "bday"}:
            return None

        return name[:120]

    def _extract_relationship(
        self,
        user_message: str,
    ) -> str | None:
        normalized = self._normalize(user_message)

        for relationship in RELATIONSHIP_WORDS:
            if re.search(rf"\b{relationship}\b", normalized):
                return relationship

        relationship_match = re.search(
            r"\brelationship\s*(?:is|:)\s*([A-Za-z ]{2,40})\b",
            user_message,
            flags=re.IGNORECASE,
        )

        if relationship_match:
            return " ".join(relationship_match.group(1).split())

        return None

    def _extract_email(
        self,
        user_message: str,
    ) -> str | None:
        match = re.search(
            r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b",
            user_message,
        )

        if not match:
            return None

        return match.group(0).lower()

    def _extract_phone(
        self,
        user_message: str,
    ) -> str | None:
        match = re.search(
            r"(?<!\w)(?:\+?\d[\d(). -]{6,}\d)(?!\w)",
            user_message,
        )

        if not match:
            return None

        return match.group(0).strip()

    def _extract_birthday_reminder_days(
        self,
        user_message: str,
    ) -> list[int] | None:
        days = [
            int(match.group(1))
            for match in re.finditer(
                r"\b(\d{1,3})\s+days?\s+before\b",
                user_message,
                flags=re.IGNORECASE,
            )
        ]

        if re.search(r"\bon the day\b|\bsame day\b", user_message, re.IGNORECASE):
            days.append(0)

        valid_days = sorted(
            {day for day in days if 0 <= day <= 365},
            reverse=True,
        )

        return valid_days or None

    def _extract_leap_day_policy(
        self,
        user_message: str,
    ) -> str:
        normalized = self._normalize(user_message)

        if "march 1" in normalized or "march first" in normalized:
            return "march_1"

        return "february_28"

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

    def _birthday_entities(
        self,
        metadata: dict[str, Any],
    ) -> list[dict[str, str | None]]:
        entities: list[dict[str, str | None]] = []

        if metadata.get("name"):
            entities.append(
                {
                    "text": str(metadata["name"]),
                    "type": "person",
                    "normalized_value": str(metadata["name"]).lower(),
                }
            )

        if metadata.get("birth_month") and metadata.get("birth_day"):
            birthday_date = (
                f"{metadata['birth_month']:02d}-"
                f"{metadata['birth_day']:02d}"
            )
            entities.append(
                {
                    "text": birthday_date,
                    "type": "birthday_date",
                    "normalized_value": birthday_date,
                }
            )

        if metadata.get("relationship"):
            entities.append(
                {
                    "text": str(metadata["relationship"]),
                    "type": "relationship",
                    "normalized_value": str(
                        metadata["relationship"]
                    ).lower(),
                }
            )

        return entities

    def _birthday_keywords(
        self,
        metadata: dict[str, Any],
    ) -> list[str]:
        keywords = ["birthday"]

        if metadata.get("name"):
            keywords.append(str(metadata["name"]).lower())

        if metadata.get("relationship"):
            keywords.append(str(metadata["relationship"]).lower())

        if metadata.get("reminder_days_before"):
            keywords.append("reminder")

        return list(dict.fromkeys(keywords))

    def _birthday_summary(
        self,
        metadata: dict[str, Any],
    ) -> str:
        name = str(metadata.get("name") or "person")
        month = int(metadata.get("birth_month") or 1)
        day = int(metadata.get("birth_day") or 1)
        year = metadata.get("birth_year")
        relationship = metadata.get("relationship")

        birthday_text = f"{month:02d}-{day:02d}"

        if year:
            birthday_text = f"{birthday_text}-{year}"

        parts = [
            f"{name}'s birthday is {birthday_text}"
        ]

        if relationship:
            parts.append(f"and relationship is {relationship}")

        return " ".join(parts) + "."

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
