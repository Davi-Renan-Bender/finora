from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class CategoryCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=50)
    type: Literal["income", "expense", "both"]
    color: str = Field(default="#6366F1", pattern=r"^#[0-9A-Fa-f]{6}$")
    icon: str = Field(default="tag", pattern=r"^[a-z0-9_-]{1,32}$")
    family_id: UUID | None = None

    @field_validator("name", mode="before")
    @classmethod
    def strip_name(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("color", mode="after")
    @classmethod
    def uppercase_color(cls, value: str) -> str:
        return value.upper()


class CategoryUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=50)
    color: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")
    icon: str | None = Field(default=None, pattern=r"^[a-z0-9_-]{1,32}$")
    is_active: bool | None = None

    @field_validator("name", mode="before")
    @classmethod
    def strip_name(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("color", mode="after")
    @classmethod
    def uppercase_color(cls, value: str | None) -> str | None:
        return value.upper() if value is not None else None


class CategoryResponse(BaseModel):
    id: UUID
    user_id: UUID | None
    family_id: UUID | None
    name: str
    type: Literal["income", "expense", "both"]
    color: str
    icon: str
    is_system: bool
    is_active: bool
    created_at: datetime


class CategoryDeleteResponse(BaseModel):
    status: Literal["deleted", "archived"]
    message: str