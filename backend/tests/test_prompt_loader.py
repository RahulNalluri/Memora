import pytest

from backend.app.prompts.loader import (
    load_prompt_template,
    render_discovery_prompt,
    render_prompt,
)

from backend.app.prompts.loader import render_daily_briefing_prompt

def test_load_discovery_prompt_template() -> None:
    template = load_prompt_template("discovery")

    assert "Discovery Agent" in template
    assert "valid JSON object" in template
    assert "primary_intent" in template
    assert "{user_message}" in template
    assert "{current_datetime}" in template


def test_render_discovery_prompt_inserts_values() -> None:
    prompt = render_discovery_prompt(
        user_message="I want to watch Interstellar this weekend.",
        current_datetime="2026-05-31 10:00:00",
    )

    assert "I want to watch Interstellar this weekend." in prompt
    assert "2026-05-31 10:00:00" in prompt
    assert "{user_message}" not in prompt
    assert "{current_datetime}" not in prompt


def test_missing_prompt_file_raises_error() -> None:
    with pytest.raises(FileNotFoundError):
        load_prompt_template("missing_prompt")


def test_missing_template_value_raises_error() -> None:
    with pytest.raises(KeyError):
        render_prompt("discovery", user_message="Hello")
        
        
        
def test_load_memory_extraction_prompt_template() -> None:
    template = load_prompt_template("memory_extraction")

    assert "Memory Extraction Agent" in template
    assert "JSON memory record" in template
    assert "raw_input" in template
    assert "summary" in template
    assert "{user_message}" in template
    assert "{discovery_result}" in template
    assert "{current_datetime}" in template


def test_render_memory_extraction_prompt_inserts_values() -> None:
    prompt = render_prompt(
        "memory_extraction",
        user_message="I want to watch Interstellar this weekend.",
        discovery_result='{"primary_intent": "create_watchlist_item"}',
        current_datetime="2026-05-31 10:00:00",
    )

    assert "I want to watch Interstellar this weekend." in prompt
    assert '{"primary_intent": "create_watchlist_item"}' in prompt
    assert "2026-05-31 10:00:00" in prompt
    assert "{user_message}" not in prompt
    assert "{discovery_result}" not in prompt
    assert "{current_datetime}" not in prompt
    
def test_load_response_generation_prompt_template() -> None:
    template = load_prompt_template("response_generation")

    assert "You are Memora" in template
    assert "{user_message}" in template
    assert "{retrieved_context}" in template
    assert "{current_datetime}" in template


def test_render_response_generation_prompt_inserts_values() -> None:
    prompt = render_prompt(
        "response_generation",
        user_message="What movie did I want to watch?",
        retrieved_context="Relevant memories:\n1. [watchlist] User wants to watch Fight Club this weekend.",
        current_datetime="2026-06-12 10:00:00",
    )

    assert "What movie did I want to watch?" in prompt
    assert "User wants to watch Fight Club this weekend." in prompt
    assert "2026-06-12 10:00:00" in prompt
    assert "{user_message}" not in prompt
    assert "{retrieved_context}" not in prompt
    assert "{current_datetime}" not in prompt
    
def test_render_daily_briefing_prompt_inserts_values() -> None:
    prompt = render_daily_briefing_prompt(
        briefing_date="2026-06-25",
        briefing_context='[{"section_type": "tasks"}]',
    )

    assert "2026-06-25" in prompt
    assert '[{"section_type": "tasks"}]' in prompt
    assert "Daily Briefing Writer" in prompt
