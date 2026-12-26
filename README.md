# Meal Mentor

**Meal Mentor** — сервис учёта питания: веб-приложение (дашборд, дневник, профиль), Telegram-бот и API на **FastAPI**. Расчёт **КБЖУ** по локальной базе продуктов (`nutrition.csv`), распознавание блюд по фото и тексту через **Timeweb AI Gateway** с резервом OpenAI, тарифы и лимиты использования AI-функций.

| Документация | |
|--------------|--|
| **Русский** | [docs/README.ru.md](docs/README.ru.md) |
| **English** | [docs/README.en.md](docs/README.en.md) |
| Архитектура слоёв | [docs/architecture.md](docs/architecture.md) |
| Фронтенд (кратко) | [frontend/README.md](frontend/README.md) |

---

## Быстрый старт

**Backend**

```bash
pip install -r requirements.txt
cp .env.example .env   # OPENAI_API_KEY, JWT_SECRET_KEY, DATABASE_URL, …
alembic upgrade head
uvicorn service:app --reload
```

**Frontend**

```bash
cd frontend
cp .env.example .env   # VITE_API_URL, OAuth (Яндекс ID и Google)
npm install
npm run dev
```

**Telegram-бот** (отдельный процесс, нужен `BASE_URL` на API):

```bash
python -m app.bot.telegram_bot
```

---

## Quick start

**Backend**

```bash
pip install -r requirements.txt
cp .env.example .env
alembic upgrade head
uvicorn service:app --reload
```

**Frontend**

```bash
cd frontend
cp .env.example .env
npm install
npm run dev
```

**Telegram bot**

```bash
python -m app.bot.telegram_bot
```

---

## Провайдеры ИИ

| Сценарий | Основная модель Timeweb | Резервная модель OpenAI |
| --- | --- | --- |
| Фото блюда и уточнение | `TIMEWEB_PHOTO_MODEL=openai/gpt-6-luna` | `OPENAI_PHOTO_MODEL=gpt-6-luna` |
| Текстовое описание, этикетки и добавки | `TIMEWEB_GENERAL_MODEL=openai/gpt-4o` | `OPENAI_MODEL=gpt-4o` |
| ИИ-чат и приветствие | `TIMEWEB_CHAT_MODEL=openai/gpt-5.4-mini` | `OPENAI_CHAT_MODEL=gpt-5.4-mini` |

`TIMEWEB_AI_TOKEN` включает прямой маршрут к Timeweb для всех сценариев. `OPENAI_API_KEY` включает резерв. `OPENAI_PROXY_URL` применяется только к этому резерву. При сбое связности, недоступности модели или некорректном ответе Timeweb запрос повторяется через OpenAI, если резерв настроен. Примеры настроек – в [`.env.example`](.env.example).

## Стек

| Слой | Технологии |
|------|------------|
| API | FastAPI, SQLAlchemy, Alembic, JWT |
| AI | Timeweb AI Gateway, OpenAI fallback |
| Nutrition | `data/nutrition.csv`, aliases, fuzzy / optional semantic match; soup category scoring (see docs) |

### Weight estimation (vision / text)

Vision LLM can overestimate grams for single sweets and light bakery items (e.g. one small glazed pryanik logged as 200 g). Prompt rules in `data/promt.txt` and `data/promt2.txt` include typical piece weights for cookies, gingerbread, donuts, and muffins. **Do not** scale grams in `NutritionService` — the issue is LLM portion size, not per-100g math.

**TODO:** category-based weight calibration / caps for single-item servings.
| Web UI | React, Vite, TypeScript, Tailwind, PWA |
| Bot | Python, long polling → HTTP API |

Полное описание возможностей, API, env, админки, OAuth, лимитов и тестов — в [docs/README.ru.md](docs/README.ru.md) и [docs/README.en.md](docs/README.en.md).
