from datetime import date

from pydantic import BaseModel


class CuratorUserProfileResponse(BaseModel):
    id: int
    first_name: str | None = None
    birth_date: date | None = None
    height_cm: int | None = None
    weight_kg: float | None = None
    target_weight_kg: float | None = None
    activity_level: str | None = None


class CuratorUserListItem(BaseModel):
    id: int
    first_name: str | None = None
