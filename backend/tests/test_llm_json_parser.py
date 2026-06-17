import pytest

from backend.app.services.llm.json_parser import (
    LLMJSONParseError,
    parse_llm_json_object,
)


def test_parse_llm_json_object_accepts_clean_json() -> None:
    payload = parse_llm_json_object('{"primary_intent": "greeting"}')

    assert payload == {"primary_intent": "greeting"}


def test_parse_llm_json_object_extracts_json_from_markdown_fence() -> None:
    payload = parse_llm_json_object(
        """
        Here is the JSON:

        ```json
        {
          "primary_intent": "create_reminder",
          "memory_type": "reminder"
        }
        ```
        """
    )

    assert payload == {
        "primary_intent": "create_reminder",
        "memory_type": "reminder",
    }


def test_parse_llm_json_object_extracts_first_json_object_from_text() -> None:
    payload = parse_llm_json_object(
        """
        Sure. {
          "primary_intent": "create_task",
          "reasoning": "User said \\"I have to submit work\\"."
        }
        Done.
        """
    )

    assert payload == {
        "primary_intent": "create_task",
        "reasoning": 'User said "I have to submit work".',
    }


def test_parse_llm_json_object_rejects_empty_content() -> None:
    with pytest.raises(LLMJSONParseError, match="empty content"):
        parse_llm_json_object("   ")


def test_parse_llm_json_object_rejects_missing_json_object() -> None:
    with pytest.raises(LLMJSONParseError, match="did not contain a JSON object"):
        parse_llm_json_object("No JSON here.")


def test_parse_llm_json_object_rejects_json_array() -> None:
    with pytest.raises(LLMJSONParseError, match="must be an object"):
        parse_llm_json_object('[{"primary_intent": "greeting"}]')


def test_parse_llm_json_object_rejects_incomplete_json() -> None:
    with pytest.raises(LLMJSONParseError, match="incomplete JSON"):
        parse_llm_json_object('{"primary_intent": "greeting"')