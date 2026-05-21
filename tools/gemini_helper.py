"""Gemini calls with model fallbacks and retries when a model is overloaded."""
from __future__ import annotations

import time

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

# Try fastest/cheapest first; fall back if 503/429/unavailable.
GEMINI_MODELS = (
    "gemini-2.0-flash",
    "gemini-2.5-flash",
    "gemini-2.0-flash-lite",
    "gemini-1.5-flash",
)

_RETRYABLE = ("503", "429", "unavailable", "high demand", "overloaded", "resource exhausted")


def _retryable(exc: BaseException) -> bool:
    msg = str(exc).lower()
    return any(token in msg for token in _RETRYABLE)


def generate_text(
    client: genai.Client,
    prompt: str,
    *,
    config: types.GenerateContentConfig | None = None,
) -> str:
    """Call Gemini with fallbacks across models. Raises the last error if all fail."""
    last_error: BaseException | None = None

    for model in GEMINI_MODELS:
        for attempt in range(2):
            try:
                kwargs: dict = {"model": model, "contents": prompt}
                if config is not None:
                    kwargs["config"] = config
                response = client.models.generate_content(**kwargs)
                text = (response.text or "").strip()
                if text:
                    return text
            except genai_errors.APIError as exc:
                last_error = exc
                if _retryable(exc) and (attempt == 0 or model != GEMINI_MODELS[-1]):
                    time.sleep(1.0 + attempt)
                    continue
                break
            except Exception as exc:
                last_error = exc
                break

    if last_error is not None:
        raise last_error
    raise RuntimeError("Gemini returned an empty response")
