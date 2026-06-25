import re
from pathlib import Path


PROMPTS_DIR = Path(__file__).resolve().parent
PLACEHOLDER_PATTERN = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")


def load_prompt_template(prompt_name: str) -> str:
    prompt_path = PROMPTS_DIR / f"{prompt_name}.md"

    if not prompt_path.exists():
        raise FileNotFoundError(f"Prompt file not found: {prompt_path}")

    return prompt_path.read_text(encoding="utf-8")


def render_prompt(prompt_name: str, **values: str) -> str:
    template = load_prompt_template(prompt_name)
    required_placeholders = set(PLACEHOLDER_PATTERN.findall(template))

    missing_values = required_placeholders - set(values.keys())
    if missing_values:
        missing = ", ".join(sorted(missing_values))
        raise KeyError(f"Missing prompt values: {missing}")

    rendered = template
    for key, value in values.items():
        rendered = rendered.replace(f"{{{key}}}", value)

    return rendered


def render_discovery_prompt(user_message: str, current_datetime: str) -> str:
    return render_prompt(
        "discovery",
        user_message=user_message,
        current_datetime=current_datetime,
    )
    
def render_daily_briefing_prompt(
    *,
    briefing_date: str,
    briefing_context: str,
) -> str:
    return render_prompt(
        "daily_briefing",
        briefing_date=briefing_date,
        briefing_context=briefing_context,
    )