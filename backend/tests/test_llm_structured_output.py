from __future__ import annotations

from typing import Any

import pytest
from pydantic import BaseModel, Field

from backend.app.services.llm.provider import (
    LLMMessage,
    LLMRequest,
    LLMResponse,
)
from backend.app.services.llm.structured_output import (
    RECOVERY_INSTRUCTION,
    StructuredOutputError,
    request_structured_output,
)


class ExampleResult(BaseModel):
    name: str
    score: int = Field(ge=0, le=10)


class SequenceLLMProvider:
    def __init__(self, contents: list[str]) -> None:
        self.contents = list(contents)
        self.requests: list[LLMRequest] = []

    def chat(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        return LLMResponse(
            content=self.contents.pop(0),
            model="fake-model",
        )


def make_request() -> LLMRequest:
    return LLMRequest(
        messages=[
            LLMMessage(
                role="system",
                content="Return an ExampleResult JSON object.",
            )
        ],
        max_tokens=100,
    )


def test_structured_output_returns_valid_first_response() -> None:
    provider = SequenceLLMProvider(['{"name":"Memora","score":9}'])

    result = request_structured_output(
        llm_provider=provider,
        request=make_request(),
        response_model=ExampleResult,
    )

    assert result == ExampleResult(name="Memora", score=9)
    assert len(provider.requests) == 1


def test_structured_output_recovers_from_incomplete_json() -> None:
    provider = SequenceLLMProvider(
        [
            '{"name":"Memora","score":',
            '{"name":"Memora","score":9}',
        ]
    )

    result = request_structured_output(
        llm_provider=provider,
        request=make_request(),
        response_model=ExampleResult,
    )

    assert result.score == 9
    assert len(provider.requests) == 2
    recovery_request = provider.requests[1]
    assert recovery_request.messages[0].content == (
        "Return an ExampleResult JSON object."
    )
    assert recovery_request.messages[-1].content == RECOVERY_INSTRUCTION


def test_structured_output_recovers_from_schema_validation_error() -> None:
    provider = SequenceLLMProvider(
        [
            '{"name":"Memora","score":99}',
            '{"name":"Memora","score":8}',
        ]
    )

    result = request_structured_output(
        llm_provider=provider,
        request=make_request(),
        response_model=ExampleResult,
    )

    assert result.score == 8
    assert len(provider.requests) == 2


@pytest.mark.parametrize(
    ("contents", "expected_kind"),
    [
        (["not json", "still not json"], "json"),
        (
            [
                '{"name":"Memora","score":99}',
                '{"name":"Memora","score":99}',
            ],
            "validation",
        ),
    ],
)
def test_structured_output_stops_after_bounded_recovery(
    contents: list[str],
    expected_kind: str,
) -> None:
    provider = SequenceLLMProvider(contents)

    with pytest.raises(StructuredOutputError) as error_info:
        request_structured_output(
            llm_provider=provider,
            request=make_request(),
            response_model=ExampleResult,
        )

    assert error_info.value.kind == expected_kind
    assert error_info.value.attempts == 2
    assert len(provider.requests) == 2


def test_structured_output_can_disable_recovery() -> None:
    provider = SequenceLLMProvider(["not json"])

    with pytest.raises(StructuredOutputError) as error_info:
        request_structured_output(
            llm_provider=provider,
            request=make_request(),
            response_model=ExampleResult,
            max_recovery_attempts=0,
        )

    assert error_info.value.attempts == 1
    assert len(provider.requests) == 1


def test_structured_output_rejects_negative_recovery_limit() -> None:
    provider = SequenceLLMProvider([])

    with pytest.raises(
        ValueError,
        match="max_recovery_attempts cannot be negative",
    ):
        request_structured_output(
            llm_provider=provider,
            request=make_request(),
            response_model=ExampleResult,
            max_recovery_attempts=-1,
        )
