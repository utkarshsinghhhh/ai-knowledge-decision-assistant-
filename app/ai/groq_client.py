from __future__ import annotations

import asyncio
import json
import logging
import re

import httpx

from ..config import settings

log = logging.getLogger(__name__)

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


class LLMError(RuntimeError):
    pass


class _Retryable(Exception):
    def __init__(self, message: str, delay: float = 2.0) -> None:
        super().__init__(message)
        self.delay = delay


def extract_json(text: str) -> dict:
    """Parse JSON from a model response, tolerating fences and stray prose."""
    if not text:
        raise LLMError("empty model response")
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?", "", cleaned, flags=re.I).strip()
    cleaned = re.sub(r"```$", "", cleaned).strip()
    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end <= start:
            raise LLMError("model did not return JSON")
        try:
            value = json.loads(cleaned[start : end + 1])
        except json.JSONDecodeError as exc:
            raise LLMError("model returned malformed JSON") from exc
    if not isinstance(value, dict):
        raise LLMError("model JSON is not an object")
    return value


async def chat_json(
    system: str,
    user: str,
    *,
    max_tokens: int = 1200,
    temperature: float = 0.15,
) -> tuple[dict, dict]:
    """Call Groq with JSON mode, retries, backoff and a fallback model."""
    if not settings.llm_enabled:
        raise LLMError("GROQ_API_KEY is not configured")

    models = [settings.groq_model]
    if settings.groq_fallback_model and settings.groq_fallback_model != settings.groq_model:
        models.append(settings.groq_fallback_model)

    headers = {
        "Authorization": f"Bearer {settings.groq_api_key}",
        "Content-Type": "application/json",
    }
    last_error: Exception | None = None

    async with httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=10.0)) as client:
        for model_index, model in enumerate(models):
            for attempt in range(3):
                payload: dict = {
                    "model": model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    "temperature": temperature,
                    "response_format": {"type": "json_object"},
                }
                if model.startswith("openai/gpt-oss"):
                    payload["reasoning_effort"] = "low"
                    payload["max_completion_tokens"] = max_tokens
                else:
                    payload["max_tokens"] = max_tokens

                try:
                    response = await client.post(GROQ_URL, headers=headers, json=payload)

                    if response.status_code == 429:
                        retry_after = response.headers.get("retry-after", "")
                        try:
                            delay = min(20.0, max(1.0, float(retry_after)))
                        except (TypeError, ValueError):
                            delay = 3.0 * (attempt + 1)
                        raise _Retryable(f"HTTP 429 (retry in {delay:.0f}s)", delay)

                    if response.status_code in (500, 502, 503, 504):
                        raise _Retryable(
                            f"HTTP {response.status_code}", 1.5 * (attempt + 1)
                        )

                    if response.status_code in (403, 404) and model_index + 1 < len(models):
                        # Model not available on this key — try the fallback.
                        last_error = LLMError(
                            f"Groq HTTP {response.status_code} for {model}"
                        )
                        log.warning("groq model unavailable, falling back: %s", last_error)
                        break

                    if response.status_code >= 400:
                        detail = response.text[:300]
                        raise LLMError(f"Groq HTTP {response.status_code}: {detail}")

                    body = response.json()
                    choice = (body.get("choices") or [{}])[0]
                    content = (choice.get("message") or {}).get("content") or ""
                    parsed = extract_json(content)
                    usage = body.get("usage") or {}
                    log.info(
                        "groq ok model=%s prompt=%s completion=%s",
                        body.get("model", model),
                        usage.get("prompt_tokens"),
                        usage.get("completion_tokens"),
                    )
                    return parsed, usage

                except _Retryable as exc:
                    last_error = exc
                    delay = getattr(exc, "delay", 1.5 * (attempt + 1))
                    log.warning(
                        "groq retry model=%s attempt=%s: %s", model, attempt + 1, exc
                    )
                    if attempt < 2:
                        await asyncio.sleep(delay)
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    last_error = exc
                    log.warning("groq network error model=%s: %s", model, exc)
                    if attempt < 2:
                        await asyncio.sleep(1.0 * (attempt + 1))
                except LLMError:
                    raise

    raise LLMError(f"LLM unavailable: {last_error}")
