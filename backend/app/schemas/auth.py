"""계정 API 요청·응답 형식 (API-01, 17~21, 28). 응답 필드 이름을 바꾸면 프론트도 고친다."""

import re
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.password_policy import password_problems

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _clean_email(value: str) -> str:
    value = value.strip().lower()
    if len(value) > 254 or not _EMAIL.match(value):
        raise ValueError("이메일 형식이 올바르지 않습니다.")
    return value


class SignupRequest(BaseModel):
    # role·recipient_group이 들어와도 받기는 하되 쓰지 않는다(무시하고 보안 이벤트, A4-5)
    model_config = ConfigDict(extra="ignore")

    name: str = Field(min_length=1, max_length=50)
    email: str
    password: str
    department: str | None = Field(default=None, max_length=50)
    role: Any = None
    recipient_group: Any = None

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("이름을 입력하십시오.")
        return v

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        return _clean_email(v)

    @model_validator(mode="after")
    def _password(self):
        # 규칙은 core/password_policy.py 한 곳. 이메일·이름이 들어간 비밀번호도 여기서 걸러진다
        problems = password_problems(self.password, email=self.email, name=self.name)
        if problems:
            raise ValueError(" ".join(problems))
        return self


class SignupResponse(BaseModel):
    id: int
    status: str


class LoginRequest(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)


class UserBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str | None
    role: str | None
    recipient_group: str | None
    status: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserBrief
    has_password: bool = True  # False면 Google로만 로그인하는 계정(탈퇴할 때 비밀번호를 묻지 않는다)


class MfaChallenge(BaseModel):
    """검토자 로그인 1단계 응답: 비밀번호는 맞았고, 메일로 보낸 코드를 한 번 더 받아야 한다."""

    mfa_required: bool = True
    ticket: str
    sent_to: str  # 가린 이메일(예: ks***@naver.com)
    expires_in: int  # 초


class MfaVerifyRequest(BaseModel):
    ticket: str = Field(max_length=2000)
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str = Field(max_length=200)


class PasswordForgotRequest(BaseModel):
    email: str = Field(max_length=254)


class PasswordResetRequest(BaseModel):
    ticket: str = Field(max_length=2000)
    new_password: str = Field(max_length=200)


class Accepted(BaseModel):
    accepted: bool = True


class WithdrawRequest(BaseModel):
    password: str = Field(default="", max_length=200)  # Google로만 로그인하는 계정은 비밀번호가 없다


class Providers(BaseModel):
    google: bool


class TicketExchange(BaseModel):
    ticket: str = Field(max_length=2000)


class UserStatusResponse(BaseModel):
    id: int
    status: str


class AdminUser(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str | None
    email: str
    department: str | None
    role: str | None
    recipient_group: str | None
    status: str
    created_at: datetime
    approved_by: int | None = None  # 열람을 승인한 검토자 번호. 시드 계정·첫 팀장은 없음
    approved_at: datetime | None = None  # 열람 승인 시각(0009). 그 전에 승인된 계정은 보안 기록에서 찾은 값, 없으면 비어 있다
    last_login_at: datetime | None = None  # 마지막 로그인 성공 시각(0009)
    approved_by_name: str | None = None  # 그 검토자의 이름. 승인자가 삭제되었으면 비어 있다(화면은 '삭제된 사용자')


class AdminUserList(BaseModel):
    items: list[AdminUser]


class ApproveRequest(BaseModel):
    role: Literal["uploader", "reviewer", "recipient"]
    recipient_group: Literal["cs", "ops", "exec"] | None = None


class RoleChangeRequest(ApproveRequest):
    department: str | None = Field(default=None, max_length=50)  # None이면 소속을 바꾸지 않는다


class ApproveResponse(BaseModel):
    id: int
    role: str
    recipient_group: str | None
    status: str


class StatusChangeRequest(BaseModel):
    status: Literal["ACTIVE", "DISABLED", "SUSPENDED", "DELETED"]
