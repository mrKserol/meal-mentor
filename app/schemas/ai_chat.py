from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class AiChatMessageResponse(BaseModel):
    id: int
    role: str
    content: str
    created_at: datetime

    class Config:
        from_attributes = True
        orm_mode = True


class AiChatThreadResponse(BaseModel):
    id: int
    status: str
    title: str | None = None
    last_message_at: datetime | None = None
    messages: list[AiChatMessageResponse] = []

    class Config:
        from_attributes = True
        orm_mode = True


class AiChatSendRequest(BaseModel):
    operation_id: UUID | None = None
    message: str = Field(min_length=1, max_length=2000)


class AiChatSendResponse(BaseModel):
    thread_id: int
    user_message: AiChatMessageResponse
    assistant_message: AiChatMessageResponse


class AiChatBootstrapResponse(BaseModel):
    thread_id: int | None = None
    disclaimer_required: bool
    disclaimer_version: str
    messages: list[AiChatMessageResponse] = []
    has_more_messages: bool = False
    oldest_message_id: int | None = None


class AiChatMessagesPageResponse(BaseModel):
    messages: list[AiChatMessageResponse]
    has_more: bool
    oldest_message_id: int | None = None


class AiChatLimitsResponse(BaseModel):
    enabled: bool
    daily_limit: int
    used_today: int
    remaining_today: int | None
