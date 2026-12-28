import base64
from typing import Any
from uuid import UUID
from fastapi import Header
from app.services.web_meal_photo_retry import run_photo_draft_operation

from app.auth.telegram_channel import telegram_actor
from app.routers import users as web
from fastapi import File, UploadFile, APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.schemas import MealLogRequest
from app.core.use_cases.catalog_nutrition import public_match, scaled_nutrients
from app.core.use_cases.meal_analysis import (
    persist_meal_to_database,
    recalculate_nutrition_from_ingredients,
)
from app.db.session import get_db
from app.db.repository import (
    delete_meal_for_user,
    get_meal_by_id_for_user,
    get_meals,
    get_user_by_telegram_id,
)
from app.core.use_cases.meal_item_edit import recalculate_meal_item_weight
from app.core.use_cases.meal_items_mutations import (
    add_meal_items_from_text_description,
    remove_meal_item,
)

router = APIRouter(prefix="/meals", tags=["meals"])


class RecalculateNutritionBody(BaseModel):
    ingredients: dict[str, Any]


class SaveMealBody(BaseModel):
    telegram_id: int
    username: str | None = None
    first_name: str | None = None
    ingredients: dict[str, Any]
    source_type: str = "photo"
    telegram_file_id: str | None = None
    prediction: str | None = None
    user_text: str | None = None
    image_base64: str | None = None
    meal_photo_large: str | None = None
    meal_photo_thumb: str | None = None


class LogMealBody(BaseModel):
    operation_id: UUID | None = None
    telegram_id: int
    username: str | None = None
    first_name: str | None = None
    image_base64: str
    telegram_file_id: str | None = None


class AddMealItemBody(BaseModel):
    operation_id: UUID | None = None
    telegram_id: int
    description: str


@router.post("/analyze")
def analyze_meal_image(
    body: web.WebAnalyzeImageBody, user=Depends(telegram_actor), db: Session = Depends(get_db)
):
    return web.analyze_my_meal_image(body, user, db)


@router.post("/analyze-text")
def analyze_meal_text(
    body: web.WebAnalyzeTextBody, user=Depends(telegram_actor), db: Session = Depends(get_db)
):
    return web.analyze_my_meal_text(body, user, db)


@router.post("/analyze-image-text")
def analyze_meal_image_text(
    body: web.WebAnalyzeImageTextBody, user=Depends(telegram_actor), db: Session = Depends(get_db)
):
    return web.analyze_my_meal_image_text(body, user, db)


@router.post("/label")
async def telegram_label(
    user=Depends(telegram_actor),
    db: Session = Depends(get_db),
    file: UploadFile = File(...),
    operation_id: UUID | None = Header(None, alias="Idempotency-Key"),
):
    return await web.analyze_product_label(user, db, file, operation_id)


@router.post("/recalculate")
def recalculate_meal_nutrition(body: RecalculateNutritionBody):
    """
    Recalculate nutrition from edited ingredients without AI request.
    Used by web add-meal confirmation UI.
    """
    if not body.ingredients:
        return {
            "status": "success",
            "ingredients": {},
            "nutrition": {
                "calories": 0,
                "proteins": 0,
                "fats": 0,
                "carbohydrates": 0,
            },
        }

    return recalculate_nutrition_from_ingredients(body.ingredients).to_api_dict()


@router.post("/save", dependencies=[Depends(telegram_actor)])
def save_meal(body: SaveMealBody, db: Session = Depends(get_db)):
    """Save a confirmed meal to the database (after user tapped Yes)."""
    if not body.ingredients:
        raise HTTPException(status_code=400, detail="ingredients required")
    out = persist_meal_to_database(
        db,
        MealLogRequest(
            telegram_id=body.telegram_id,
            username=body.username,
            first_name=body.first_name,
            ingredients=body.ingredients,
            source_type=body.source_type,
            telegram_file_id=body.telegram_file_id,
            prediction=body.prediction,
            user_text=body.user_text,
            image_base64=body.image_base64,
            meal_photo_large=body.meal_photo_large,
            meal_photo_thumb=body.meal_photo_thumb,
        ),
    ).to_api_dict()
    if out.get("status") != "success":
        raise HTTPException(status_code=400, detail=out.get("error", "save failed"))
    return out


@router.post("/log")
def log_meal_from_photo(body: LogMealBody, user=Depends(telegram_actor), db: Session = Depends(get_db)):
    """Legacy: analyze + save in one request."""
    if not body.image_base64:
        raise HTTPException(status_code=400, detail="image_base64 is required")
    try:
        base64.b64decode(body.image_base64)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid base64: {e}") from e
    result = web.analyze_my_meal_image(
        web.WebAnalyzeImageBody(image_base64=body.image_base64, photo_draft_id=body.operation_id), user, db
    )
    if result.get("status") == "success":
        web.save_my_meal(
            web.WebMealSaveRequest(
                image_base64=body.image_base64,
                photo_draft_id=body.operation_id,
                telegram_file_id=body.telegram_file_id,
                ingredients=result["ingredients"],
                prediction=result.get("prediction"),
            ),
            user,
            db,
        )
    return result


def _absolute_url(request: Request, path: str | None) -> str | None:
    if not path:
        return None
    if path.startswith("http://") or path.startswith("https://"):
        return path
    return str(request.base_url).rstrip("/") + (path if path.startswith("/") else "/" + path)


def _meal_to_json(meal, request: Request) -> dict[str, Any]:
    items = [_item_to_json(item) for item in meal.items]
    has_catalog_items = any(item["nutrition_match"] is not None for item in items)
    complete = None
    if has_catalog_items:
        keys = ("calories", "protein_g", "fat_g", "carbs_g")
        complete = all(item["nutrition"] and all(item["nutrition"][key] is not None for key in keys) for item in items)
    return {
        "id": meal.id,
        "meal_datetime": meal.meal_datetime.isoformat(),
        "source_type": meal.source_type,
        "telegram_file_id": meal.telegram_file_id,
        "prediction": meal.prediction,
        "user_text": meal.user_text,
        "meal_photo_large": meal.meal_photo_large,
        "meal_photo_thumb": meal.meal_photo_thumb,
        "meal_photo_large_url": _absolute_url(request, meal.meal_photo_large),
        "meal_photo_thumb_url": _absolute_url(request, meal.meal_photo_thumb),
        "items": items,
        "nutrition_complete": complete,
    }


def _item_to_json(item):
    match = public_match(item.nutrition_snapshot, item.ingredient_state, item.name_translated)
    grams = item.estimated_weight_g
    nutrients = scaled_nutrients(item.nutrition_snapshot, grams) if grams is not None else None
    fields = {"calories": "calories", "protein_g": "protein", "fat_g": "fat", "carbs_g": "carbohydrate", "fiber_g": "fiber"}
    return {
        "id": item.id, "item_name": item.item_name, "estimated_weight_g": grams,
        "ingredient_state": item.ingredient_state, "nutrition_match": match,
        "nutrients": nutrients,
        "nutrition": {
            column: nutrients[field]["value"] if nutrients else getattr(item.nutrition, column)
            for column, field in fields.items()
        } if nutrients or item.nutrition else None,
    }


@router.get("/list", dependencies=[Depends(telegram_actor)])
def meals_list(
    request: Request,
    telegram_id: int = Query(...),
    limit: int = 10,
    offset: int = 0,
    db: Session = Depends(get_db),
):
    user = get_user_by_telegram_id(db, telegram_id)
    if not user:
        raise HTTPException(404, "user not found")
    meals = get_meals(db, user.id, limit=min(limit, 50), offset=offset)
    return {"items": [_meal_to_json(m, request) for m in meals], "limit": limit, "offset": offset}


@router.get("/{meal_id}", dependencies=[Depends(telegram_actor)])
def meal_detail(
    request: Request,
    meal_id: int,
    telegram_id: int = Query(...),
    db: Session = Depends(get_db),
):
    user = get_user_by_telegram_id(db, telegram_id)
    if not user:
        raise HTTPException(404, "user not found")
    meal = get_meal_by_id_for_user(db, meal_id, user.id)
    if not meal:
        raise HTTPException(404, "meal not found")
    return _meal_to_json(meal, request)


@router.delete("/{meal_id}", dependencies=[Depends(telegram_actor)])
def meal_delete(
    meal_id: int,
    telegram_id: int = Query(...),
    db: Session = Depends(get_db),
):
    user = get_user_by_telegram_id(db, telegram_id)
    if not user:
        raise HTTPException(404, "user not found")
    ok = delete_meal_for_user(db, meal_id, user.id)
    if not ok:
        raise HTTPException(404, "meal not found")
    return {"status": "ok"}


@router.patch("/{meal_id}/items/{item_id}", dependencies=[Depends(telegram_actor)])
def meal_item_patch_weight(
    meal_id: int,
    item_id: int,
    telegram_id: int = Query(...),
    weight_g: int = Query(...),
    db: Session = Depends(get_db),
):
    if weight_g <= 0 or weight_g > 50000:
        raise HTTPException(400, "invalid weight_g")
    out = recalculate_meal_item_weight(db, telegram_id, meal_id, item_id, weight_g)
    if out.get("status") != "ok":
        raise HTTPException(400, out.get("error", "update failed"))
    return out


@router.delete("/{meal_id}/items/{item_id}", dependencies=[Depends(telegram_actor)])
def meal_item_delete_row(
    meal_id: int,
    item_id: int,
    telegram_id: int = Query(...),
    db: Session = Depends(get_db),
):
    out = remove_meal_item(db, telegram_id, meal_id, item_id)
    if out.get("status") != "ok":
        raise HTTPException(404, out.get("error", "not found"))
    return {"status": "ok"}


@router.post("/{meal_id}/items")
def meal_item_add_from_text(
    meal_id: int,
    body: AddMealItemBody,
    user=Depends(telegram_actor),
    db: Session = Depends(get_db),
):
    if not body.description.strip():
        raise HTTPException(400, "description required")
    if not get_meal_by_id_for_user(db, meal_id, user.id):
        raise HTTPException(404)
    result = web.analyze_my_meal_text(
        web.WebAnalyzeTextBody(text=body.description, operation_id=body.operation_id), user, db
    )

    def append():
        outcome = add_meal_items_from_text_description(db, body.telegram_id, meal_id, result, commit=False)
        if outcome["status"] == "ok":
            return {**outcome, "status": "success", "meal_id": meal_id}
        return outcome

    out = run_photo_draft_operation(db, user.id, body.operation_id, "append", append)
    if out.get("status") == "success":
        if out["meal_id"] != meal_id:
            raise HTTPException(409, "Другой приём пищи")
        return {"status": "ok", "items_added": out["items_added"]}
    if out.get("status") != "ok":
        raise HTTPException(400, out.get("error", "failed"))
    return out
