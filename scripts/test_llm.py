import sys
from pathlib import Path

import httpx

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.core.config import get_settings
from backend.app.services.llm.provider import (
    LLMMessage,
    LLMRequest,
    OpenAICompatibleLLMProvider,
)


def main() -> None:
    settings = get_settings()

    print("Provider:", settings.llm_provider)
    print("Base URL:", settings.llm_base_url)
    print("Model:", settings.llm_model)
    print("API key configured:", bool(settings.llm_api_key))

    if not settings.llm_api_key:
        print("\nLLM_API_KEY is missing in your .env file.")
        return

    provider = OpenAICompatibleLLMProvider(settings=settings)

    try:
        response = provider.chat(
            LLMRequest(
                messages=[
                    LLMMessage(
                        role="user",
                        content="Reply with exactly: Memora LLM test successful",
                    )
                ],
                temperature=0.1,
                max_tokens=50,
            )
        )

        print("\nLLM response:")
        print(response.content)

        print("\nToken usage:")
        print("Prompt tokens:", response.prompt_tokens)
        print("Completion tokens:", response.completion_tokens)
        print("Total tokens:", response.total_tokens)

    except httpx.HTTPStatusError as error:
        print("\nLLM request failed.")
        print("Status code:", error.response.status_code)
        print("URL:", error.request.url)

        print("\nProvider response:")
        print(error.response.text)

        if error.response.status_code == 429:
            print(
                "\nMeaning: OpenRouter received the request, but the model/provider "
                "is currently rate-limited or out of free quota."
            )

    except httpx.RequestError as error:
        print("\nNetwork request failed.")
        print("Error:", error)

    except Exception as error:
        print("\nUnexpected error while testing LLM.")
        print(type(error).__name__ + ":", error)

    finally:
        provider.close()


if __name__ == "__main__":
    main()