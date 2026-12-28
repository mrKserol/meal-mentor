from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from app.routers import my_curators, private_media
from app.db.session import init_db
from app.interfaces.api.routes_users import router as users_router
from app.interfaces.api.routes_meals import router as meals_router
from app.interfaces.api.routes_reports import router as reports_router
from app.interfaces.api.routes_nutrition import router as nutrition_router
from app.interfaces.api.routes_subscriptions import router as subscriptions_router
from app.routers.auth import router as auth_router
from app.routers.admin import router as admin_router
from app.routers.ai_chat import router as ai_chat_router
from app.routers.consents import router as consents_router
from app.routers.curator import router as curator_router
from app.routers.user_additives import router as user_additives_router
from app.routers.users import router as users_web_router
from app.core.use_cases.catalog_nutrition import active_catalog
from app.routers.users import analyze_my_meal_image


@asynccontextmanager
async def lifespan(app: FastAPI):
    active_catalog()
    init_db()
    yield
    # shutdown if needed


app = FastAPI(title="Meal Mentor API", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

app.include_router(users_router)
app.include_router(meals_router)
app.include_router(reports_router)
app.include_router(nutrition_router)
app.include_router(subscriptions_router)
app.include_router(auth_router)
app.include_router(consents_router)
app.include_router(ai_chat_router)
app.include_router(users_web_router)
app.include_router(user_additives_router)
app.include_router(admin_router)
app.include_router(curator_router)

app.include_router(my_curators.router)
app.include_router(private_media.router)


@app.middleware("http")
async def private_responses(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith(
        (
            "/curator/",
            "/users/",
            "/media/",
            "/admin/",
            "/meals/",
            "/nutrition/",
            "/reports/",
            "/subscriptions/",
            "/generate_response",
            "/api/ai-chat/",
        )
    ):
        response.headers["Cache-Control"] = "private, no-store"
    return response


# Streamlit uses the same authenticated and metered handler as the PWA.
app.post("/generate_response")(analyze_my_meal_image)
