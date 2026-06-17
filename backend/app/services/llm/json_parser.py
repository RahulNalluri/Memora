import json
from typing import Any


class LLMJSONParseError(ValueError):
    pass


def parse_llm_json_object(content: str) -> dict[str, Any]:
    cleaned_content = content.strip()

    if not cleaned_content:
        raise LLMJSONParseError("LLM returned empty content")

    try:
        payload = json.loads(cleaned_content)
        return _ensure_json_object(payload)
    except json.JSONDecodeError:
        pass

    json_text = _extract_first_json_object(cleaned_content)

    try:
        payload = json.loads(json_text)
    except json.JSONDecodeError as error:
        preview = cleaned_content[:500]
        raise LLMJSONParseError(
            f"LLM returned invalid JSON object. Response preview: {preview}"
        ) from error

    return _ensure_json_object(payload)


def _ensure_json_object(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise LLMJSONParseError("LLM JSON response must be an object")

    return payload


def _extract_first_json_object(content: str) -> str:
    start_index = content.find("{")

    if start_index == -1:
        raise LLMJSONParseError(
            f"LLM response did not contain a JSON object. Response preview: {content[:500]}"
        )

    brace_depth = 0
    in_string = False
    escaped = False

    for index in range(start_index, len(content)):
        character = content[index]

        if escaped:
            escaped = False
            continue

        if character == "\\":
            escaped = True
            continue

        if character == '"':
            in_string = not in_string
            continue

        if in_string:
            continue

        if character == "{":
            brace_depth += 1
            continue

        if character == "}":
            brace_depth -= 1

            if brace_depth == 0:
                return content[start_index : index + 1]

    raise LLMJSONParseError(
        f"LLM response contained incomplete JSON. Response preview: {content[:500]}"
    )