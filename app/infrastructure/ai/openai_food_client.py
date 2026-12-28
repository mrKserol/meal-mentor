import json
import hashlib
import logging
from time import perf_counter
from typing import Any

from app.core.config import OPENAI_PHOTO_MODEL, OPENAI_TEXT_MODEL, TIMEWEB_PHOTO_MODEL, TIMEWEB_TEXT_MODEL
from app.services.allergens import PROMPT, candidates
from app.core.prompts import PHOTO_PROMPT, TEXT_PROMPT, with_catalog_vocabulary
from app.infrastructure.ai.openai_client import AICompletionClient

# Uvicorn already configures this logger at INFO in deployed API containers.
logger = logging.getLogger("uvicorn.error")


def _normalize_model_json(parsed: Any) -> tuple[dict[str, Any], float | None]:
    """
    Model returns either:
      {"ingredients": {"name": grams}, "confidence": 0.85}
      {"ingredients": {"name": {"grams": n, "state": "cooked"}}, ...}
      {} (no food)
    Legacy:
      {"rice": 100, "chicken": 150}
    """
    if not isinstance(parsed, dict):
        return {}, None
    if not parsed:
        return {}, None

    if "ingredients" in parsed:
        ing = parsed["ingredients"]
        if not isinstance(ing, dict):
            ing = {}
        conf = parsed.get("confidence")
        if conf is not None:
            try:
                conf = float(conf)
            except (TypeError, ValueError):
                conf = None
        cleaned: dict[str, Any] = {}
        for k, v in ing.items():
            if not isinstance(k, str) or not k.strip():
                continue
            key = k.strip()
            if isinstance(v, dict):
                g = v.get("grams")
                st = v.get("state", "unknown")
                try:
                    gf = float(g)
                except (TypeError, ValueError):
                    continue
                st_s = str(st).strip().lower() if isinstance(st, str) else "unknown"
                # These are catalog serving labels, not observed cooking methods.
                # A model's generic serving label must not force a mismatched state.
                if st_s in {"as_sold", "ready_to_drink", "prepared"}:
                    st_s = "unknown"
                cleaned[key] = {"grams": gf, "state": st_s}
                name_translated = v.get("name_translated")
                name_language = v.get("name_language")
                if isinstance(name_translated, str) and name_translated.strip():
                    cleaned[key]["name_translated"] = name_translated.strip()
                if isinstance(name_language, str) and name_language.strip():
                    cleaned[key]["name_language"] = name_language.strip().lower()
            else:
                try:
                    float(v)
                except (TypeError, ValueError):
                    continue
                cleaned[key] = v
        return cleaned, conf

    # Legacy flat dict: only string keys mapping to numeric-like values
    meta = {"ingredients", "confidence"}
    if meta.isdisjoint(parsed.keys()):
        ingredients: dict[str, Any] = {}
        for k, v in parsed.items():
            if not isinstance(k, str):
                continue
            try:
                float(v)
            except (TypeError, ValueError):
                continue
            ingredients[k] = v
        if ingredients:
            return ingredients, None

    return {}, None


OBSERVATION_PROMPT = '\nOptional JSON field "meal_observation": only "protein" or "fiber" if evident. Keep ingredient grams unchanged.'


class OpenAIVisionService:
    """OpenAI vision + text meal analysis; unified JSON with ingredients + confidence."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        photo_prompt: str | None = None,
        text_prompt: str | None = None,
        temperature: float = 0.01,
        max_tokens: int = 1024,
        screen_allergens: bool = False,
    ):
        self.ai = AICompletionClient(openai_key=api_key, use_timeweb=not (api_key or model))
        self.model = model or OPENAI_TEXT_MODEL
        self.photo_model = model or OPENAI_PHOTO_MODEL
        self.photo_prompt = photo_prompt or with_catalog_vocabulary(PHOTO_PROMPT) + OBSERVATION_PROMPT
        self.text_prompt = text_prompt or with_catalog_vocabulary(TEXT_PROMPT) + OBSERVATION_PROMPT
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.screen_allergens = screen_allergens
        if screen_allergens:
            self.photo_prompt += PROMPT
            self.text_prompt += PROMPT

    def _accepts_meal(self, content: str) -> bool:
        return self._parse_content(content)["status"] == "success"

    def _create_food_completion(self, messages: list, *, mode: str, timeweb_model: str, openai_model: str):
        prompt = self.photo_prompt if mode.startswith("photo") else self.text_prompt
        revision = hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:12]

        def request(client, model):
            started = perf_counter()
            if model.rsplit("/", 1)[-1].startswith("gpt-6"):
                response = client.chat.completions.create(
                    model=model, messages=messages,
                    max_completion_tokens=self.max_tokens, reasoning_effort="low",
                )
            else:
                response = client.chat.completions.create(
                    model=model, messages=messages,
                    max_tokens=self.max_tokens, temperature=self.temperature,
                )
            usage = getattr(response, "usage", None)
            if usage is not None:
                cost = None
                if (
                    model == timeweb_model == "openai/gpt-6-luna"
                    and getattr(self.ai, "timeweb_token", None)
                    and isinstance(getattr(usage, "prompt_tokens", None), int)
                    and isinstance(getattr(usage, "completion_tokens", None), int)
                ):
                    cost = round((14 * usage.prompt_tokens + 68 * usage.completion_tokens) / 1_000_000, 6)
                # Only provider counters and revision/latency; never prompts, photos or user IDs.
                logger.info(
                    "meal_ai_usage mode=%s model=%s revision=%s prompt_tokens=%s completion_tokens=%s "
                    "cached_tokens=%s reasoning_tokens=%s latency_ms=%.0f estimated_rub=%s",
                    mode,
                    model,
                    revision,
                    getattr(usage, "prompt_tokens", None),
                    getattr(usage, "completion_tokens", None),
                    getattr(getattr(usage, "prompt_tokens_details", None), "cached_tokens", None),
                    getattr(getattr(usage, "completion_tokens_details", None), "reasoning_tokens", None),
                    (perf_counter() - started) * 1000,
                    cost,
                )
            return response

        return self.ai.complete(
            timeweb_model=timeweb_model, openai_model=openai_model,
            request=request, accepts=self._accepts_meal,
        )

    def _create_photo_completion(self, messages: list, *, mode: str = "photo"):
        return self._create_food_completion(
            messages, mode=mode, timeweb_model=TIMEWEB_PHOTO_MODEL, openai_model=self.photo_model,
        )

    def _build_photo_messages(self, image_base64: str, user_comment: str | None = None) -> list:
        clean = image_base64.replace("\n", "").replace("\r", "")
        url = f"data:image/jpeg;base64,{clean}"
        prompt = self.photo_prompt
        if user_comment and user_comment.strip():
            prompt = f"""
{self.photo_prompt}

Пользователь добавил комментарий к фото:
"{user_comment.strip()}"

При конфликте с изображением отдавай приоритет комментарию, если он правдоподобен. Не заменяй явно названный продукт другим.
""".strip()
        return [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": url}},
                ],
            }
        ]

    def _parse_content(self, content: str) -> dict[str, Any]:
        content = (content or "").strip()
        if not content:
            return {
                "status": "success",
                "ingredients": {},
                "confidence": None,
                "prediction": None,
                "prediction_translated": None,
                "result": {},
                "error": "",
            }
        start = content.find("{")
        end = content.rfind("}")
        if start != -1 and end != -1 and end >= start:
            try:
                try:
                    raw = json.loads(content[start : end + 1])
                except json.JSONDecodeError:
                    # An optional tail may be truncated at the existing output cap.
                    prefix, sep, _ = content[start:].partition('"meal_observation"')
                    if not sep and self.screen_allergens:
                        prefix, sep, _ = content[start:].partition('"possible_allergen_sources"')
                    if not sep or not prefix.rstrip().endswith(","):
                        raise
                    raw = json.loads(prefix.rstrip()[:-1] + "}")
                    if not isinstance(raw, dict) or not isinstance(raw.get("ingredients"), dict):
                        raise
                sources = None
                observation = None
                if isinstance(raw, dict):
                    observation = raw.pop("meal_observation", None)
                    extra = raw.pop("possible_allergen_sources", None)
                    if self.screen_allergens:
                        sources = candidates(extra)
                ingredients, confidence = _normalize_model_json(raw)
                prediction = None
                prediction_translated = None
                prediction_language = None
                if isinstance(raw, dict):
                    p = raw.get("prediction")
                    if isinstance(p, str) and p.strip():
                        prediction = p.strip()
                    pt = raw.get("prediction_translated")
                    if isinstance(pt, str) and pt.strip():
                        prediction_translated = pt.strip()
                    pl = raw.get("prediction_language")
                    if isinstance(pl, str) and pl.strip():
                        prediction_language = pl.strip().lower()
                return {
                    "status": "success",
                    **({"meal_observation": observation} if observation in ("protein", "fiber") else {}),
                    **({"possible_allergen_sources": sources} if sources is not None else {}),
                    "ingredients": ingredients,
                    "confidence": confidence,
                    "prediction": prediction,
                    "prediction_translated": prediction_translated,
                    "prediction_language": prediction_language,
                    "result": ingredients,
                    "error": "",
                }
            except json.JSONDecodeError as e:
                return {
                    "status": "error",
                    "ingredients": {},
                    "confidence": None,
                    "prediction": None,
                    "prediction_translated": None,
                    "result": {},
                    "error": str(e),
                }
        return {
            "status": "error",
            "ingredients": {},
            "confidence": None,
            "prediction": None,
            "prediction_translated": None,
            "result": {},
            "error": f"No JSON in response: {content[:100]}",
        }

    def analyze_image(self, image_base64: str, user_comment: str | None = None) -> dict[str, Any]:
        try:
            resp = self._create_photo_completion(
                self._build_photo_messages(image_base64, user_comment=user_comment),
            )
            choice = resp.choices[0] if resp.choices else None
            if not choice or not choice.message or not choice.message.content:
                return {
                    "status": "error",
                    "ingredients": {},
                    "confidence": None,
                    "prediction": None,
                    "prediction_translated": None,
                    "result": {},
                    "error": "Empty model response",
                }
            return self._parse_content(choice.message.content)
        except Exception as e:
            return {
                "status": "error",
                "ingredients": {},
                "confidence": None,
                "prediction": None,
                "prediction_translated": None,
                "result": {},
                "error": str(e),
            }

    def analyze_image_with_user_text(
        self,
        image_base64: str,
        user_text: str,
        previous_ingredients: dict[str, Any] | None = None,
        previous_prediction: str | None = None,
        initial_comment: str | None = None,
        correction_history: list[str] | None = None,
    ) -> dict[str, Any]:
        """
        Analyze food using both original photo and user's correction/description.
        Used when initial photo recognition was wrong and user typed clarification.
        """
        try:
            clean = image_base64.replace("\n", "").replace("\r", "")
            url = f"data:image/jpeg;base64,{clean}"

            previous_block = ""
            if previous_prediction or previous_ingredients:
                previous_block = f"""
Previous AI recognition:
prediction: {previous_prediction or ""}

previous_ingredients:
{json.dumps(previous_ingredients or {}, ensure_ascii=False, indent=2)}
""".strip()

            initial_comment_block = ""
            if initial_comment and initial_comment.strip():
                initial_comment_block = f"""
Initial user comment for the photo:
"{initial_comment.strip()}"
""".strip()

            history_block = ""
            clean_history = [item.strip() for item in (correction_history or []) if isinstance(item, str) and item.strip()]
            if clean_history:
                history_block = "Correction history:\n" + "\n".join(f"- {item}" for item in clean_history)

            prompt = f"""
{self.photo_prompt}

{previous_block}

{initial_comment_block}

{history_block}

User clarification:
"{user_text.strip()}"

Correction mode: user clarification overrides only items it actually corrects. Keep valid, still-visible ingredients and weights unless the user removes or changes them. Do not invent hidden items, compensate for eaten portions, or discard unmentioned visible sides, sauces, cheese or sweets. Re-estimate only the visible remaining edible food when correction changes the portion. Return ONLY the JSON contract above with English ingredient keys and translated display names.
""".strip()

            resp = self._create_photo_completion(
                [
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {"type": "image_url", "image_url": {"url": url}},
                        ],
                    }
                ],
                mode="photo_correction",
            )

            choice = resp.choices[0] if resp.choices else None
            if not choice or not choice.message or not choice.message.content:
                return {
                    "status": "error",
                    "ingredients": {},
                    "confidence": None,
                    "prediction": None,
                    "prediction_translated": None,
                    "result": {},
                    "error": "Empty model response",
                }

            return self._parse_content(choice.message.content)

        except Exception as e:
            return {
                "status": "error",
                "ingredients": {},
                "confidence": None,
                "prediction": None,
                "prediction_translated": None,
                "result": {},
                "error": str(e),
            }

    def analyze_text(
        self,
        user_text: str,
        previous_ingredients: dict[str, Any] | None = None,
        previous_prediction: str | None = None,
        correction: str | None = None,
        correction_history: list[str] | None = None,
    ) -> dict[str, Any]:
        """Same JSON shape as photo: ingredients + confidence."""
        try:
            if correction and correction.strip():
                previous_block = ""
                if previous_prediction or previous_ingredients:
                    previous_block = f"""
Previous AI recognition:
prediction: {previous_prediction or ""}

previous_ingredients:
{json.dumps(previous_ingredients or {}, ensure_ascii=False, indent=2)}
""".strip()
                clean_history = [
                    item.strip() for item in (correction_history or []) if isinstance(item, str) and item.strip()
                ]
                history_block = ""
                if clean_history:
                    history_block = "Correction history:\n" + "\n".join(f"- {item}" for item in clean_history)

                body = f"""
{self.text_prompt}

Original meal description:
"{user_text.strip()}"

{previous_block}

{history_block}

User correction:
"{correction.strip()}"

Important correction mode:
- The user is correcting the previous AI recognition.
- Update the result, preserve correct parts from the previous result, and change only what conflicts with the user's correction.
- Do not ignore the user's clarification.
- Do not add ingredients without a basis in the original description or correction.
- Return ONLY valid JSON in the same format as the original pipeline.
""".strip()
            else:
                body = f"{self.text_prompt}\n\nMeal description:\n{user_text.strip()}"
            resp = self._create_food_completion(
                [{"role": "user", "content": body}],
                mode="text_correction" if correction and correction.strip() else "text",
                timeweb_model=TIMEWEB_TEXT_MODEL, openai_model=self.model,
            )
            choice = resp.choices[0] if resp.choices else None
            if not choice or not choice.message or not choice.message.content:
                return {
                    "status": "error",
                    "ingredients": {},
                    "confidence": None,
                    "prediction": None,
                    "prediction_translated": None,
                    "result": {},
                    "error": "Empty model response",
                }
            return self._parse_content(choice.message.content)
        except Exception as e:
            return {
                "status": "error",
                "ingredients": {},
                "confidence": None,
                "prediction": None,
                "prediction_translated": None,
                "result": {},
                "error": str(e),
            }
