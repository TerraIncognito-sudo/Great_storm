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
    )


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
        return response_format.model_validate_json(content)
    except ValidationError as exc:
        raise LLMParseError(f"Failed to parse LLM response: {exc}") from exc
    except openai.OpenAIError as exc:
        raise LLMParseError(f"OpenRouter API error: {exc}") from exc
