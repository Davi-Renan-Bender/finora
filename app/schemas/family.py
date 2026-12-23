from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class FamilyCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=80)

    @field_validator("name", mode="before")
    @classmethod
    def strip_name(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value


class FamilyJoinRequest(BaseModel):
    invite_code: str = Field(min_length=6, max_length=16)

    @field_validator("invite_code", mode="before")
    @classmethod
    def normalize_code(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().upper()
        return value


class FamilyMemberResponse(BaseModel):
    user_id: UUID
    full_name: str
    role: Literal["owner", "member"]
    joined_at: datetime


class FamilyResponse(BaseModel):
    id: UUID
    name: str
    role: Literal["owner", "member"]
    invite_code: str | None = None
    members_count: int
    created_at: datetime


class FamilyDetailResponse(FamilyResponse):
    members: list[FamilyMemberResponse]