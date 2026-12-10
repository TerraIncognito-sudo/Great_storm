import logging

import openai
from pydantic import BaseModel, ValidationError

from app.config import settings

logger = logging.getLogger(__name__)


class LLMParseError(Exception):
    """Raised when the LLM response cannot be parsed into the expected schema."""


def get_openrouter_client() -> openai.AsyncOpenAI:
    if not settings.openrouter_api_key:
        raise RuntimeError("OPENROUTER_API_KEY is not set")
    return openai.AsyncOpenAI(
        api_key=settings.openrouter_api_key,
        base_url="https://openrouter.ai/api/v1",
        timeout=90.0,
    )


def _strip_fences(content: str) -> str:
    """Some models wrap JSON in ```json fences despite JSON mode."""
    text = content.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else ""
        if text.rstrip().endswith("```"):
            text = text.rstrip()[:-3]
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        text = text[start : end + 1]
    return text


async def chat_completion(
    client: openai.AsyncOpenAI,
    prompt: str,
    response_format: type[BaseModel],
) -> BaseModel:
    """
    Calls the OpenRouter chat completion endpoint.
    Parses and validates response against response_format.
    Raises LLMParseError on validation failure.
    """
    try:
        response = await client.chat.completions.create(
            model=settings.openrouter_model,
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content or ""
        return response_format.model_validate_json(_strip_fences(content))
    except ValidationError as exc:
        raise LLMParseError(f"Failed to parse LLM response: {exc}") from exc
    except (openai.OpenAIError, IndexError, AttributeError, TypeError) as exc:
        raise LLMParseError(f"OpenRouter API error: {exc}") from exc
