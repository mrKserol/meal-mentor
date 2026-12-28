from contextvars import ContextVar
from datetime import datetime
from functools import cached_property

import httpx
from openai import APIConnectionError, APIStatusError, OpenAI

from app.core.config import OPENAI_API_KEY, OPENAI_PROXY_URL, TIMEWEB_AI_TOKEN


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


# Bound only during one metered call. Never include request/response bodies or error messages.
attempt_sink = ContextVar("attempt_sink", default=None)


def _report(attempt):
    sink = attempt_sink.get()
    if sink:
        sink(dict(attempt))


def _rejected(exc):
    cause = exc.__cause__ if isinstance(exc, APIConnectionError) else exc
    # A gateway status alone is not billing evidence. Only a failure to
    # acquire a connection proves no request bytes went to the provider.
    return isinstance(cause, (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout))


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
        providers = []
        if self.timeweb_token:
            providers.append(("timeweb", timeweb_model))
        if self.openai_key:
            providers.append(("openai", openai_model))
        if not providers:
            raise RuntimeError("No AI provider configured")
        for provider, model in providers:
            attempt = dict(
                provider=provider,
                model=model,
                started=datetime.utcnow().isoformat(),
                status="pending",
                stage="dispatch",
            )
            _report(attempt)
            ready = False
            try:
                client = getattr(self, provider)
                ready = True
                response = request(client, model)
            except Exception as exc:
                rejected = not ready or _rejected(exc)
                attempt.update(
                    status="rejected" if rejected else "unknown",
                    error=type(exc).__name__,
                    stage="transport" if ready else "setup",
                )
                if isinstance(exc, APIStatusError):
                    attempt.update(http=exc.status_code, stage="http")
                _report(attempt)
                if (
                    not rejected
                    or provider == providers[-1][0]
                    or getattr(exc, "code", None)
                    in {"content_filter", "content_policy_violation", "safety_violation"}
                ):
                    raise
                continue

            attempt.update(status="accepted", stage="response")
            for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
                count = getattr(getattr(response, "usage", None), key, None)
                if type(count) is int:
                    attempt[key] = count
            request_id = getattr(response, "_request_id", None)
            if isinstance(request_id, str):
                attempt["request_id"] = request_id[:128]
            choices = getattr(response, "choices", None)
            choice = choices[0] if choices else None
            if choice and getattr(choice, "finish_reason", None) == "length":
                attempt.update(stage="decode", error="TruncatedResponse")
                _report(attempt)
                raise ValueError("Incomplete provider response")
            if accepts is not None:
                try:
                    valid = accepts(completion_content(response))
                except Exception as exc:
                    attempt.update(stage="decode", error=type(exc).__name__)
                else:
                    if not valid:
                        attempt.update(stage="decode", error="InvalidResult")
            _report(attempt)
            return response
