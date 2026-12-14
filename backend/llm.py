"""Client LLM vers l'API Grok (xAI), compatible OpenAI.

Remplace Ollama. Seul le backend utilise cette clé ; elle ne transite jamais
par Flutter ni par Telegram.

Usage :
    from llm import chat_once, chat_stream
    reply = chat_once(messages, model=GROK_MODEL, ...)
    for chunk in chat_stream(messages, model=GROK_VISION_MODEL, ...):
        ...
"""

from __future__ import annotations

import logging
from collections.abc import Generator
from typing import Any

from openai import OpenAI
from openai import APIConnectionError, APIStatusError, RateLimitError

from config import (
    GROK_BASE_URL,
    GROK_MAX_TOKENS,
    GROK_MODEL,
    GROK_TEMPERATURE,
    GROK_VISION_MODEL,
    XAI_API_KEY,
)

logger = logging.getLogger("emsi.llm")

if not XAI_API_KEY:
    logger.warning("XAI_API_KEY non configuree : les appels LLM echoueront.")

_client: OpenAI | None = None


def get_client() -> OpenAI:
    global _client
    if _client is None:
        _client = OpenAI(base_url=GROK_BASE_URL, api_key=XAI_API_KEY)
    return _client


def chat_once(
    messages: list[dict[str, Any]],
    model: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> str:
    """Appel non-streaming : renvoie le texte complet du dernier message assistant."""
    client = get_client()
    try:
        completion = client.chat.completions.create(
            model=model or GROK_MODEL,
            messages=messages,
            temperature=temperature if temperature is not None else GROK_TEMPERATURE,
            max_tokens=max_tokens if max_tokens is not None else GROK_MAX_TOKENS,
        )
    except APIStatusError as e:
        body = getattr(e, "body", None) or getattr(e.response, "text", str(e))
        logger.error("[llm] chat_once 400 body: %s", body)
        raise
    content = completion.choices[0].message.content or ""
    usage = getattr(completion, "usage", None)
    if usage:
        logger.info(
            "[llm] model=%s prompt=%d completion=%d total=%d",
            model or GROK_MODEL,
            getattr(usage, "prompt_tokens", 0),
            getattr(usage, "completion_tokens", 0),
            getattr(usage, "total_tokens", 0),
        )
    return content


def chat_stream(
    messages: list[dict[str, Any]],
    model: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> Generator[str, None, None]:
    """Appel streaming : yied les morceaux de texte au fil de l'eau."""
    client = get_client()
    stream = client.chat.completions.create(
        model=model or GROK_MODEL,
        messages=messages,
        temperature=temperature if temperature is not None else GROK_TEMPERATURE,
        max_tokens=max_tokens if max_tokens is not None else GROK_MAX_TOKENS,
        stream=True,
    )
    try:
        for chunk in stream:
            delta = chunk.choices[0].delta
            content = getattr(delta, "content", None)
            if content:
                yield content
    except (RateLimitError, APIConnectionError, APIStatusError) as e:
        logger.error("[llm] erreur streaming : %s", e)
        raise


def vision_once(
    image_data_uri: str,
    text: str,
    model: str | None = None,
) -> str:
    """Appel vision : une image (data URI) + texte, reponse texte."""
    client = get_client()
    completion = client.chat.completions.create(
        model=model or GROK_VISION_MODEL,
        messages=[
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": text},
                    {"type": "image_url", "image_url": {"url": image_data_uri}},
                ],
            }
        ],
        temperature=GROK_TEMPERATURE,
        max_tokens=GROK_MAX_TOKENS,
    )
    return completion.choices[0].message.content or ""
