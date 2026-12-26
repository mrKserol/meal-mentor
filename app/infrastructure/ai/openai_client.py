from functools import cached_property
import logging

import httpx
from openai import APIConnectionError, APIStatusError, OpenAI

from app.core.config import OPENAI_API_KEY, OPENAI_PROXY_URL, TIMEWEB_AI_TOKEN

logger = logging.getLogger(__name__)


def create_timeweb_ai_client(api_key: str) -> OpenAI:
    timeout = httpx.Timeout(45.0, connect=6.0)
    return OpenAI(
        api_key=api_key,
        base_url="https://api.timeweb.ai/v1",
        timeout=timeout,
        max_retries=0,
        http_client=httpx.Client(timeout=timeout, trust_env=False),
    )


def create_openai_client(api_key: str) -> OpenAI:
    timeout = httpx.Timeout(60.0, connect=8.0)
    return OpenAI(
        api_key=api_key,
        timeout=timeout,
        max_retries=0,
        http_client=httpx.Client(timeout=timeout, proxy=OPENAI_PROXY_URL or None, trust_env=False),
    )


def completion_content(response) -> str:
    choice = response.choices[0] if response.choices else None
    return (choice.message.content or "").strip() if choice and choice.message else ""


def _can_fallback(exc: APIStatusError) -> bool:
    if getattr(exc, "code", None) in {"content_filter", "content_policy_violation", "safety_violation"}:
        return False
    return (
        exc.status_code in {401, 403, 404, 408, 429}
        or exc.status_code >= 500
        or getattr(exc, "code", None) in {"model_not_found", "insufficient_quota", "model_unavailable"}
    )


class AICompletionClient:
    """Timeweb first, with lazy construction of the direct OpenAI fallback client."""

    def __init__(self, *, openai_key: str | None = None, use_timeweb: bool = True):
        self.openai_key = openai_key or OPENAI_API_KEY
        self.timeweb_token = TIMEWEB_AI_TOKEN if use_timeweb else ""

    @cached_property
    def openai(self) -> OpenAI:
        if not self.openai_key:
            raise RuntimeError("OpenAI fallback is not configured")
        return create_openai_client(self.openai_key)

    @cached_property
    def timeweb(self) -> OpenAI:
        return create_timeweb_ai_client(self.timeweb_token)

    def complete(self, *, timeweb_model, openai_model, request, accepts=None):
        if not self.timeweb_token:
            if not self.openai_key:
                raise RuntimeError("No AI provider configured")
            return request(self.openai, openai_model)

        try:
            response = request(self.timeweb, timeweb_model)
        except APIConnectionError as exc:
            if not self.openai_key:
                raise
            reason = type(exc).__name__
        except APIStatusError as exc:
            if not self.openai_key or not _can_fallback(exc):
                raise
            reason = f"http_{exc.status_code}"
        else:
            choice = response.choices[0] if response.choices else None
            if choice and (
                getattr(choice, "finish_reason", None) == "content_filter"
                or getattr(choice.message, "refusal", None)
            ):
                return response
            content = completion_content(response)
            if content and (accepts is None or accepts(content)):
                return response
            if not self.openai_key:
                return response
            reason = "invalid_response"

        logger.warning("AI fallback to OpenAI: model=%s reason=%s", timeweb_model, reason)
        return request(self.openai, openai_model)
