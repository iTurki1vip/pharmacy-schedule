"""Thin wrapper around the Claude API returning schema-checked JSON."""
from __future__ import annotations

import json

import anthropic

_client: anthropic.Anthropic | None = None


class AIError(Exception):
    pass


def client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY (or `ant auth login`)
    return _client


def structured(*, model: str, system_static: str, user: str, schema: dict,
               effort: str = "medium", max_tokens: int = 16000) -> dict:
    """One request whose reply must match `schema`.

    `system_static` holds the large unchanging part (your profile), cached across jobs.
    """
    try:
        resp = client().beta.messages.create(
            model=model,
            max_tokens=max_tokens,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",  # if a safety check declines, the API retries on another model
            system=[{"type": "text", "text": system_static, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": user}],
            output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
        )
    except anthropic.RateLimitError as e:
        raise AIError(f"rate limited: {e}") from e
    except anthropic.APIStatusError as e:
        raise AIError(f"API error {e.status_code}: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise AIError(f"cannot reach the API: {e}") from e

    if resp.stop_reason == "refusal":
        raise AIError("the model declined this request")
    if resp.stop_reason == "max_tokens":
        raise AIError("reply was cut off (max_tokens)")
    text = "".join(b.text for b in resp.content if b.type == "text")
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise AIError(f"reply was not valid JSON: {e}") from e


def obj(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props,
            "required": required if required is not None else list(props), "additionalProperties": False}


STR = {"type": "string"}
INT = {"type": "integer"}
STRS = {"type": "array", "items": STR}
