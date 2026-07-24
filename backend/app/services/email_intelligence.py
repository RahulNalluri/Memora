from __future__ import annotations

import html
import re
from dataclasses import dataclass


OPPORTUNITY_TERMS = (
    "internship",
    "job alert",
    "job application",
    "job offer",
    "job opportunity",
    "career",
    "career opportunity",
    "hiring",
    "hackathon",
    "competition",
    "coding challenge",
    "hiring challenge",
    "scholarship",
    "fellowship",
    "apprenticeship",
    "graduate program",
    "graduate role",
    "trainee role",
    "stipend",
    "interview invitation",
    "recruiter",
    "application status",
    "assessment invitation",
    "offer letter",
    "placement",
    "campus placement",
    "campus recruitment",
    "startup",
    "founder program",
    "entrepreneurship",
    "funding opportunity",
    "business opportunity",
)
ACTION_TERMS = (
    "action required",
    "please confirm",
    "please respond",
    "please reply",
    "reply by",
    "respond by",
    "submit by",
    "complete by",
    "registration closes",
    "application deadline",
    "assessment due",
)
MOJIBAKE_MARKERS = ("Ã", "Â", "â", "ï»¿", "ðŸ")
INVISIBLE_TEXT_PATTERN = re.compile(
    r"[\u200b-\u200f\u202a-\u202e\u2060\ufeff]"
)
HTML_TAG_PATTERN = re.compile(r"<[^>]+>")
WHITESPACE_PATTERN = re.compile(r"\s+")
REPEATED_NOISE_PATTERN = re.compile(r"(?:\s*[ÍÎ]\s*[»]){2,}")


@dataclass(frozen=True, slots=True)
class EmailIntelligenceResult:
    subject: str
    snippet: str | None
    summary: str | None
    category: str
    category_confidence: float
    importance_score: int
    importance_reason: str | None
    is_action_required: bool
    briefing_kind: str | None


@dataclass(slots=True)
class EmailIntelligenceService:
    summary_max_chars: int = 240
    snippet_max_chars: int = 500

    def analyze(
        self,
        *,
        subject: str,
        snippet: str | None,
        label_category: str,
        label_importance_score: int,
        gmail_marked_important: bool,
    ) -> EmailIntelligenceResult:
        cleaned_subject = self.clean_text(subject) or "No subject"
        cleaned_snippet = self.clean_text(snippet)
        searchable_text = " ".join(
            part for part in (cleaned_subject, cleaned_snippet) if part
        ).casefold()

        opportunity_term = self._first_match(
            searchable_text,
            OPPORTUNITY_TERMS,
        )
        action_term = self._first_match(searchable_text, ACTION_TERMS)
        category = label_category
        score = label_importance_score
        reason: str | None = None
        confidence = 0.8
        briefing_kind: str | None = None

        if gmail_marked_important:
            category = "important"
            score = max(score, 8)
            reason = "Gmail marked this message as important."
            confidence = 0.95
            briefing_kind = "important"

        if opportunity_term is not None:
            if category not in {"important", "spam"}:
                category = "work"
            score = max(score, 7)
            reason = self._opportunity_reason(opportunity_term)
            confidence = max(confidence, 0.9)
            briefing_kind = "opportunity"

        is_action_required = action_term is not None and category != "spam"

        if is_action_required:
            category = "important"
            score = max(score, 8)
            reason = self._action_reason(action_term)
            confidence = max(confidence, 0.92)
            briefing_kind = "important"

        return EmailIntelligenceResult(
            subject=cleaned_subject,
            snippet=self._truncate(cleaned_snippet, self.snippet_max_chars),
            summary=self._truncate(cleaned_snippet, self.summary_max_chars),
            category=category,
            category_confidence=confidence,
            importance_score=min(max(score, 0), 10),
            importance_reason=reason,
            is_action_required=is_action_required,
            briefing_kind=briefing_kind,
        )

    def clean_text(self, value: str | None) -> str | None:
        if value is None:
            return None

        cleaned = html.unescape(str(value))
        cleaned = HTML_TAG_PATTERN.sub(" ", cleaned)
        cleaned = INVISIBLE_TEXT_PATTERN.sub("", cleaned)
        cleaned = cleaned.replace("ï»¿", " ")
        cleaned = REPEATED_NOISE_PATTERN.sub(" ", cleaned)
        cleaned = self._repair_mojibake(cleaned)
        cleaned = WHITESPACE_PATTERN.sub(" ", cleaned).strip()
        return cleaned or None

    def _repair_mojibake(self, value: str) -> str:
        if not any(marker in value for marker in MOJIBAKE_MARKERS):
            return value

        try:
            repaired = value.encode("latin-1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            return value

        original_markers = sum(value.count(marker) for marker in MOJIBAKE_MARKERS)
        repaired_markers = sum(
            repaired.count(marker) for marker in MOJIBAKE_MARKERS
        )
        return repaired if repaired_markers < original_markers else value

    def _first_match(
        self,
        searchable_text: str,
        terms: tuple[str, ...],
    ) -> str | None:
        return next(
            (term for term in terms if term in searchable_text),
            None,
        )

    def _opportunity_reason(self, term: str) -> str:
        reasons = {
            "internship": "Detected an internship opportunity.",
            "hackathon": "Detected a hackathon opportunity.",
            "scholarship": "Detected a scholarship opportunity.",
            "hiring": "Detected a hiring opportunity.",
        }
        return reasons.get(term, "Detected a career opportunity.")

    def _action_reason(self, term: str) -> str:
        return f"The message requests action: {term}."

    def _truncate(self, value: str | None, max_chars: int) -> str | None:
        if value is None or len(value) <= max_chars:
            return value

        shortened = value[: max_chars + 1].rsplit(" ", 1)[0].rstrip(" ,;:-")
        return f"{shortened}..."
