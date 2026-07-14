from __future__ import annotations

import logging
from typing import Literal, TypeVar

from pydantic import BaseModel, ValidationError

from backend.app.services.llm.json_parser import (
    LLMJSONParseError,
    parse_llm_json_object,
)
from backend.app.services.llm.provider import (
    LLMMessage,
    LLMRequest,
    OpenAICompatibleLLMProvider,
)


logger = logging.getLogger(__name__)

StructuredOutputErrorKind = Literal["json", "validation"]
ModelT = TypeVar("ModelT", bound=BaseModel)

RECOVERY_INSTRUCTION = (
    "Your previous response could not be accepted. Repeat the original task "
    "and return exactly one complete JSON object that follows the requested "
    "schema. Do not use markdown fences, commentary, or placeholder tokens."
)


class StructuredOutputError(ValueError):
    def __init__(
        self,
        message: str,
        *,
        kind: StructuredOutputErrorKind,
        attempts: int,
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.attempts = attempts


def request_structured_output(
    *,
    llm_provider: OpenAICompatibleLLMProvider,
    request: LLMRequest,
    response_model: type[ModelT],
    max_recovery_attempts: int = 1,
) -> ModelT:
    if max_recovery_attempts < 0:
        raise ValueError("max_recovery_attempts cannot be negative")

    total_attempts = max_recovery_attempts + 1

    for attempt in range(1, total_attempts + 1):
        active_request = (
            request
            if attempt == 1
            else _recovery_request(request)
        )
        response = llm_provider.chat(active_request)

        try:
            payload = parse_llm_json_object(response.content)
        except LLMJSONParseError as error:
            structured_error = StructuredOutputError(
                "LLM returned invalid JSON.",
                kind="json",
                attempts=attempt,
            )

            if attempt >= total_attempts:
                raise structured_error from error

            _log_recovery(
                response_model=response_model,
                attempt=attempt,
                total_attempts=total_attempts,
                kind=structured_error.kind,
            )
            continue

        try:
            return response_model.model_validate(payload)
        except ValidationError as error:
            structured_error = StructuredOutputError(
                "LLM returned JSON that did not match the required schema.",
                kind="validation",
                attempts=attempt,
            )

            if attempt >= total_attempts:
                raise structured_error from error

            _log_recovery(
                response_model=response_model,
                attempt=attempt,
                total_attempts=total_attempts,
                kind=structured_error.kind,
            )

    raise RuntimeError("Structured output request loop exited unexpectedly")


def _recovery_request(request: LLMRequest) -> LLMRequest:
    return request.model_copy(
        update={
            "messages": [
                *request.messages,
                LLMMessage(
                    role="user",
                    content=RECOVERY_INSTRUCTION,
                ),
            ]
        }
    )


def _log_recovery(
    *,
    response_model: type[BaseModel],
    attempt: int,
    total_attempts: int,
    kind: StructuredOutputErrorKind,
) -> None:
    logger.warning(
        "Retrying invalid structured LLM output",
        extra={
            "response_model": response_model.__name__,
            "attempt": attempt,
            "total_attempts": total_attempts,
            "error_kind": kind,
        },
    )
