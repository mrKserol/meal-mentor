import httpx
from openai import OpenAI

from app.core.config import OPENAI_PROXY_URL


def create_openai_client(api_key: str) -> OpenAI:
    timeout = 120.0
    if not OPENAI_PROXY_URL:
        return OpenAI(api_key=api_key, timeout=timeout)

    return OpenAI(
        api_key=api_key,
        timeout=timeout,
        http_client=httpx.Client(
            proxy=OPENAI_PROXY_URL,
            timeout=timeout,
            trust_env=False,
        ),
    )
