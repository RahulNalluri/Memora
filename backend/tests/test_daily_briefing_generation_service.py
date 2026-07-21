from datetime import date

import pytest

from backend.app.schemas.daily_briefing import (
    DailyBriefingSection,
    DailyBriefingSourceItem,
)
from backend.app.services.daily_briefing_generation import (
    DailyBriefingGenerationService,
    EmptyDailyBriefingContextError,
    EmptyDailyBriefingResponseError,
)
from backend.app.services.llm.provider import LLMWorkload


class FakeLLMResponse:
    def __init__(self, content: str) -> None:
        self.content = content


class FakeLLMProvider:
    def __init__(self, content: str) -> None:
        self.content = content
        self.requests = []

    def chat(self, request):
        self.requests.append(request)
        return FakeLLMResponse(self.content)


def sample_sections() -> list[DailyBriefingSection]:
    return [
        DailyBriefingSection(
            section_type="tasks",
            title="Pending Work",
            items=[
                DailyBriefingSourceItem(
                    source_type="tasks",
                    source_id=1,
                    title="Finish report",
                    summary="Submit the weekly report",
                    priority="high",
                )
            ],
            summary="1 pending task.",
        )
    ]


def test_generate_briefing_text_returns_clean_response() -> None:
    fake_provider = FakeLLMProvider(
        "  Good morning. Finish your weekly report today.  "
    )
    service = DailyBriefingGenerationService(
        llm_provider=fake_provider,
    )

    text = service.generate_briefing_text(
        briefing_date=date(2026, 6, 25),
        sections=sample_sections(),
    )

    assert text == "Good morning. Finish your weekly report today."
    assert len(fake_provider.requests) == 1


def test_generate_briefing_sends_structured_context_to_llm() -> None:
    fake_provider = FakeLLMProvider("Briefing ready.")
    service = DailyBriefingGenerationService(
        llm_provider=fake_provider,
    )

    service.generate_briefing_text(
        briefing_date=date(2026, 6, 25),
        sections=sample_sections(),
    )

    request = fake_provider.requests[0]
    system_prompt = request.messages[0].content
    user_prompt = request.messages[1].content

    assert request.messages[0].role == "system"
    assert request.messages[1].role == "user"
    assert "Daily Briefing Writer" in system_prompt
    assert "2026-06-25" in user_prompt
    assert "Finish report" in user_prompt
    assert "Pending Work" in user_prompt
    assert request.temperature == 0.2
    assert request.workload == LLMWorkload.BACKGROUND


def test_generate_briefing_rejects_empty_context() -> None:
    service = DailyBriefingGenerationService(
        llm_provider=FakeLLMProvider("Briefing ready."),
    )

    with pytest.raises(EmptyDailyBriefingContextError):
        service.generate_briefing_text(
            briefing_date=date(2026, 6, 25),
            sections=[],
        )


def test_generate_briefing_rejects_empty_llm_response() -> None:
    service = DailyBriefingGenerationService(
        llm_provider=FakeLLMProvider("   "),
    )

    with pytest.raises(EmptyDailyBriefingResponseError):
        service.generate_briefing_text(
            briefing_date=date(2026, 6, 25),
            sections=sample_sections(),
        )


def test_generate_briefing_trims_to_word_limit() -> None:
    long_response = " ".join(["word"] * 350)
    service = DailyBriefingGenerationService(
        llm_provider=FakeLLMProvider(long_response),
    )

    text = service.generate_briefing_text(
        briefing_date=date(2026, 6, 25),
        sections=sample_sections(),
    )

    assert len(text.split()) <= 220
    assert text.endswith(".")
    
def test_generate_briefing_preserves_paragraph_breaks() -> None:
    fake_provider = FakeLLMProvider(
        "Good morning.\n\nNeeds attention first:\nFinish the report."
    )
    service = DailyBriefingGenerationService(
        llm_provider=fake_provider,
    )

    text = service.generate_briefing_text(
        briefing_date=date(2026, 6, 25),
        sections=sample_sections(),
    )

    assert "\n\n" in text
    assert "Needs attention first:" in text


def test_generate_briefing_removes_markdown_formatting() -> None:
    fake_provider = FakeLLMProvider(
        "**Today's Highlights**\n- Submit the report.\n\n### Next\n* Read email."
    )
    service = DailyBriefingGenerationService(
        llm_provider=fake_provider,
    )

    text = service.generate_briefing_text(
        briefing_date=date(2026, 6, 25),
        sections=sample_sections(),
    )

    assert "*" not in text
    assert "#" not in text
    assert "- Submit" not in text
    assert "Today's Highlights" in text
    assert "Submit the report." in text
