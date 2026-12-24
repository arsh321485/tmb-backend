"""
Reusable OpenAI text-generation call -- PRIMARY provider project-wide
(sir's call), with plans/nvidia_client.py as the one secondary backup
everywhere it's used. Originally added as scenario_generator.py's
second backup after NVIDIA, instead of gemini_client.py there:
confirmed live, Gemini's free tier returned a real HTTP 429 (rate
limit exceeded) during heavy same-day testing, which meant NVIDIA
failing (timeout) AND Gemini failing (rate limit) at the same moment,
with no third option.

Same calling convention as nvidia_client.generate() (prompt in, text
out, None on any failure, never raises) so a caller can swap between
them without changing anything else. Deliberately does NOT force
response_format=json_object: some real callers here generate plain
prose (e.g. plans/drill_report_narrator.py, chatbot/views.py's chat
replies), not JSON, and OpenAI's API itself requires the literal word
"json" to appear somewhere in the prompt/system text whenever that
param is set, or it rejects the whole request outright -- callers
that want JSON back already say so explicitly in their own prompts
and parse the response defensively (same as every other provider
here), so forcing it structurally here would only break the plain-
prose callers without actually helping the JSON ones.
"""

import logging
import time

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

OPENAI_API_URL = "https://api.openai.com/v1/chat/completions"

_MAX_ATTEMPTS = 2
_RETRY_STATUS_CODES = {429, 500, 502, 503, 504}


def generate(
    prompt: str, *, system: str = "", timeout: int = 90, max_tokens: int = 8192, temperature: float = 0.6,
) -> str | None:
    """
    Returns the model's text reply, or None if the key isn't configured
    or every attempt failed -- never raises.

    max_tokens/temperature accepted (not just hardcoded) now that this
    is the PRIMARY provider project-wide (sir's call), not just a
    backup -- callers that used to tune these for nvidia_client.generate()
    need the same control here so swapping which provider is primary
    doesn't change their actual generation behavior.
    """
    api_key = settings.OPENAI_API_KEY
    if not api_key or not prompt:
        return None

    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    last_error = None
    for attempt in range(1, _MAX_ATTEMPTS + 1):
        try:
            response = requests.post(
                OPENAI_API_URL,
                headers={"Authorization": f"Bearer {api_key}", "content-type": "application/json"},
                json={
                    "model": settings.OPENAI_MODEL,
                    "messages": messages,
                    "max_tokens": max_tokens,
                    "temperature": temperature,
                },
                timeout=timeout,
            )
        except requests.RequestException as exc:
            last_error = exc
        else:
            if response.status_code not in _RETRY_STATUS_CODES:
                try:
                    response.raise_for_status()
                except requests.RequestException:
                    logger.exception("OpenAI request failed (non-retryable)")
                    return None
                try:
                    return response.json()["choices"][0]["message"]["content"]
                except (KeyError, IndexError, TypeError):
                    logger.warning("Unexpected OpenAI response shape: %s", response.text[:500])
                    return None
            last_error = f"HTTP {response.status_code}"

        if attempt < _MAX_ATTEMPTS:
            logger.warning("OpenAI call failed (attempt %s/%s): %s -- retrying", attempt, _MAX_ATTEMPTS, last_error)
            time.sleep(attempt)

    logger.error("OpenAI call failed after %s attempts: %s", _MAX_ATTEMPTS, last_error)
    return None
