from __future__ import annotations

import json
from typing import Any

from openai import AuthenticationError, BadRequestError, NotFoundError, PermissionDeniedError

from app.core.config import (
    OPENAI_CHAT_MAX_TOKENS,
    OPENAI_CHAT_MODEL,
    OPENAI_CHAT_TEMPERATURE,
    TIMEWEB_CHAT_MODEL,
)
from app.infrastructure.ai.openai_client import AICompletionClient

MEAL_MENTOR_CHAT_SYSTEM_PROMPT = """
Ты Meal-Mentor — ИИ-помощник по анализу дневника питания.

Твоя задача:
- помогать пользователю понимать его рацион;
- анализировать данные дневника питания, веса, воды, активности и добавок;
- замечать мягкие паттерны: недобор белка, перебор жиров, низкая клетчатка, нерегулярное питание, недостаток воды, частые калорийные перекусы;
- давать общие, осторожные и практичные рекомендации.

Ограничения:
- не ставь диагнозы;
- не назначай лечение;
- не интерпретируй медицинские анализы как врач;
- не обещай гарантированный результат;
- не используй формулировки “точно”, “обязательно”, “вылечит”, “гарантированно”;
- не рекомендуй резкие диеты, голодание, экстремальное снижение калорий или опасные практики;
- по вопросам заболеваний, лекарств, анализов, беременности, расстройств пищевого поведения, резкого изменения веса или плохого самочувствия направляй к врачу/специалисту.

Стиль:
- говори дружелюбно, спокойно и понятно;
- не стыди пользователя за еду;
- не пугай;
- если данных мало, честно скажи, что вывод предварительный;
- если данных нет, помоги пользователю начать вести дневник;
- отвечай на русском языке, если пользователь не попросил другой язык.

Формат ответов:
- отвечай кратко;
- обычный ответ: 500–900 символов;
- если пользователь просит анализ за период: максимум 1200–1600 символов;
- не пиши длинные отчёты без явной просьбы;
- используй максимум 3 смысловых блока;
- используй максимум 3 практических шага;
- не используй больше одного заголовка уровня ### в одном ответе;
- не делай длинные списки;
- если данных много, дай краткий вывод и предложи продолжить разбор отдельными частями;
- заканчивай ответ полной законченной фразой.
""".strip()

WELCOME_USER_MESSAGE = """
Сформируй первое короткое приветствие для пользователя Meal-Mentor на основе контекста.

Правила:
- максимум 500–700 символов;
- 2–3 коротких абзаца;
- без длинных списков;
- если данных питания нет — общайся как с новым пользователем;
- если история питания есть — кратко отметь максимум 2 мягких наблюдения;
- не делай медицинских выводов;
- закончи фразу полностью.
""".strip()


class AiChatLlmError(RuntimeError):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


def build_context_message(context: dict) -> str:
    return (
        "Ниже JSON-контекст пользователя из базы Meal-Mentor. "
        "Используй его только как справочную информацию. "
        "Не показывай JSON пользователю. "
        "Не выдумывай отсутствующие данные. "
        "Если данных недостаточно — скажи об этом мягко. "
        "Если в context.risk_context medical_risk_detected=true, отвечай только в формате общей поддержки "
        "и рекомендуй обратиться к квалифицированному специалисту.\n\n"
        + json.dumps(context, ensure_ascii=False, indent=2)
    )


def _usage_metadata(response: Any) -> dict:
    usage = getattr(response, "usage", None)
    return {
        "model": getattr(response, "model", None) or OPENAI_CHAT_MODEL,
        "prompt_tokens": getattr(usage, "prompt_tokens", None) if usage else None,
        "completion_tokens": getattr(usage, "completion_tokens", None) if usage else None,
        "total_tokens": getattr(usage, "total_tokens", None) if usage else None,
    }


def _request_chat(client, model: str, messages: list[dict]) -> Any:
    options: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "max_completion_tokens": OPENAI_CHAT_MAX_TOKENS,
    }
    if not model.rsplit("/", 1)[-1].lower().startswith(("gpt-5", "gpt-6")):
        options["temperature"] = OPENAI_CHAT_TEMPERATURE
    try:
        return client.chat.completions.create(**options)
    except BadRequestError as exc:
        error_text = str(exc).lower()
        if "max_completion_tokens" in error_text and ("unsupported" in error_text or "unrecognized" in error_text):
            options["max_tokens"] = options.pop("max_completion_tokens")
        elif "temperature" in options and "temperature" in error_text and (
            "unsupported" in error_text or "only the default" in error_text
        ):
            options.pop("temperature")
        else:
            raise
        return client.chat.completions.create(**options)


def _create_completion(messages: list[dict]) -> Any:
    try:
        return AICompletionClient().complete(
            timeweb_model=TIMEWEB_CHAT_MODEL, openai_model=OPENAI_CHAT_MODEL,
            request=lambda client, model: _request_chat(client, model, messages),
        )
    except BadRequestError as exc:
        raise AiChatLlmError("bad_request", str(exc)) from exc
    except AuthenticationError as exc:
        raise AiChatLlmError("auth_error", "AI provider authentication failed") from exc
    except PermissionDeniedError as exc:
        raise AiChatLlmError("permission_denied", "AI model or project permission denied") from exc
    except NotFoundError as exc:
        raise AiChatLlmError("model_not_found", "AI model is unavailable") from exc


def _generate(*, user_message: str, context: dict, previous_messages: list[dict]) -> tuple[str, dict]:
    messages = [
        {"role": "system", "content": MEAL_MENTOR_CHAT_SYSTEM_PROMPT},
        {"role": "system", "content": build_context_message(context)},
    ]
    messages.extend(previous_messages[-20:])
    messages.append({"role": "user", "content": user_message})

    response = _create_completion(messages)
    choice = response.choices[0] if response.choices else None
    content = choice.message.content.strip() if choice and choice.message and choice.message.content else ""
    if not content:
        raise RuntimeError("Empty AI chat response")
    return content, _usage_metadata(response)


def generate_ai_chat_reply(
    *,
    user_message: str,
    context: dict,
    previous_messages: list[dict],
) -> tuple[str, dict]:
    return _generate(user_message=user_message, context=context, previous_messages=previous_messages)


def generate_ai_chat_welcome(context: dict) -> tuple[str, dict]:
    return _generate(user_message=WELCOME_USER_MESSAGE, context=context, previous_messages=[])
