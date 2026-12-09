"""전달·열람·수신자 API 형식 (API-10, 11, 15, 22, 23, 24)."""

import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_EMAIL = re.compile(r"^[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+$")


class Queued(BaseModel):
    queued: int


class DeliveryItem(BaseModel):
    id: int
    recipient_group: str | None
    name: str | None
    email: str
    status: str  # SENT·FAILED·SENDING(enums.DELIVERY_DISPLAY_SENDING, 게시 작업이 보내는 중이거나 그 도중 끊김: 실패가 아님, T7-4-6)
    error: str | None
    sent_at: datetime


class DeliveryList(BaseModel):
    items: list[DeliveryItem]


class ReadCreated(BaseModel):
    report_id: int
    first_read_at: datetime


class ReadMember(BaseModel):
    name: str | None
    is_read: bool
    first_read_at: datetime | None


class ReadGroup(BaseModel):
    recipient_group: str
    total: int
    read_count: int
    members: list[ReadMember]


class ReadStatus(BaseModel):
    groups: list[ReadGroup]


class RecipientIn(BaseModel):
    recipient_group: Literal["cs", "ops", "exec"]
    name: str = Field(min_length=1, max_length=50)
    email: str = Field(max_length=254)
    active: bool = True

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        value = value.strip().lower()
        if not _EMAIL.match(value):
            raise ValueError("이메일 형식이 올바르지 않습니다.")
        return value

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("이름을 입력하십시오.")
        return value


class RecipientsPut(BaseModel):
    items: list[RecipientIn] = Field(max_length=200)

    @model_validator(mode="after")
    def _unique(self):
        emails = [item.email for item in self.items]
        if len(emails) != len(set(emails)):
            raise ValueError("같은 이메일이 두 번 들어 있습니다.")
        return self


class RecipientOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    recipient_group: str
    name: str
    email: str
    active: bool


class RecipientList(BaseModel):
    items: list[RecipientOut]
