from __future__ import annotations

from backend.app.core.config import Settings
from backend.app.services.llm.provider import (
    LLMDataClassification,
    LLMMessage,
    LLMRequest,
    LLMResponse,
)
from scripts.qualify_llm_model import (
    TrackingLLMProvider,
    _model_matches,
    qualification_settings,
)


class RecordingProvider:
    def __init__(self) -> None:
        self.requests: list[LLMRequest] = []

    def chat(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        return LLMResponse(content="ok", model="candidate-model")


def test_qualification_settings_force_only_selected_model() -> None:
    settings = Settings(
        llm_model="primary-model",
        llm_fallback_models=[
            "fallback-one",
            "fallback-two",
            "candidate-model:free",
        ],
        llm_public_only_models=["candidate-model:free"],
        llm_max_retries=3,
    )

    qualified = qualification_settings(
        settings,
        model="candidate-model:free",
    )

    assert qualified.llm_model == "candidate-model:free"
    assert qualified.llm_fallback_models == []
    assert qualified.llm_public_only_models == []
    assert qualified.llm_max_retries == 0


def test_model_match_accepts_openrouter_free_suffix_normalization() -> None:
    assert _model_matches(
        expected="nvidia/example:free",
        actual="nvidia/example",
    )


def test_model_match_rejects_hidden_fallback_model() -> None:
    assert not _model_matches(
        expected="nvidia/example:free",
        actual="google/another-model:free",
    )


def test_qualification_marks_synthetic_requests_as_public() -> None:
    provider = RecordingProvider()
    tracking_provider = TrackingLLMProvider(
        provider=provider,
        expected_model="candidate-model",
    )

    tracking_provider.chat(
        LLMRequest(
            messages=[LLMMessage(role="user", content="Synthetic input")]
        )
    )

    assert (
        provider.requests[0].data_classification
        == LLMDataClassification.PUBLIC
    )
