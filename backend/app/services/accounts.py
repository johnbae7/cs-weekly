"""계정: 가입, 로그인, 열람 승인·거절, 상태 변경, 탈퇴·삭제 (docs/prd.md 4장, S1-1~S1-5).

- 상태 전환은 UPDATE … WHERE status = :expected 로 하고 영향 행이 0이면 409(다른 요청이 먼저 바꾼 경우).
- 계정 조치는 누가·대상·전후 상태를 security_events에 남기고, 상태 변경과 한 번에 커밋한다.
- 행은 지우지 않는다(앱 DB 계정에 DELETE 권한 없음).
"""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import rate_limit
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.password_policy import password_problems
from app.core.security import burn_password_check, hash_password, read_short, sign_short, verify_password
from app.models import Recipient, User
from app.services import mailer, security_log

logger = logging.getLogger(__name__)
LOGIN_FAILED_MESSAGE = "이메일 또는 비밀번호가 올바르지 않습니다."

# API-21에서 허용하는 전환 (docs/prd.md 4.1). PENDING은 승인·거절 API로만 바뀐다
STATUS_TRANSITIONS: dict[str, set[str]] = {
    "ACTIVE": {"DISABLED", "SUSPENDED", "DELETED"},
    "DISABLED": {"ACTIVE", "DELETED"},
    "SUSPENDED": {"ACTIVE", "DELETED"},
}


def _conflict(message: str = "현재 계정 상태에서는 할 수 없는 동작입니다.") -> AppError:
    return AppError(409, "STATE_CONFLICT", message)


def signup(db: Session, *, name: str, email: str, password: str, department: str | None, extra_fields: bool) -> User:
    """가입. 이미 있는 이메일이면 409 EMAIL_EXISTS.

    중복 여부를 알려 주면 계정 유무가 드러나지만(계정 열거), 메일 인증이 없어 숨기면 사용자가 가입 여부를
    알 수 없다. 그래서 409를 유지하고 받아들이는 위험으로 기록한다(위협 목록 T-05, 2026-12-01 수정판).
    대신 가입·로그인 횟수를 IP 기준으로 제한하고(core/rate_limit) 중복 시도를 보안 이벤트로 남긴다.
    """
    existing = db.scalar(select(User.id).where(User.email == email))
    if existing is not None:
        security_log.record(db, "signup", security_log.BLOCKED, user_id=existing, reason="duplicate_email")
        raise AppError(409, "EMAIL_EXISTS", "이미 가입된 이메일입니다.")
    if name_taken(db, name):
        raise AppError(
            409, "NAME_EXISTS",
            "같은 이름으로 가입한 계정이 있습니다. 소속이나 구분을 붙여 주십시오(예: 홍길동(CS팀), 홍길동B).",
        )
    user = User(email=email, password_hash=hash_password(password), name=name, department=department or None)
    db.add(user)
    try:
        db.flush()
    except IntegrityError:  # 같은 이메일이 동시에 가입한 경우
        db.rollback()
        security_log.record(db, "signup", security_log.BLOCKED, reason="duplicate_email")
        raise AppError(409, "EMAIL_EXISTS", "이미 가입된 이메일입니다.") from None
    security_log.record(db, "signup", security_log.ALLOWED, user_id=user.id, target=f"user:{user.id}", commit=False)
    if extra_fields:
        security_log.record(
            db, "signup_role_ignored", security_log.BLOCKED, user_id=user.id, target=f"user:{user.id}",
            reason="role_in_request", commit=False,
        )
    db.commit()
    return user


def login(db: Session, *, email: str, password: str) -> User:
    """실패 사유(없는 계정·비밀번호 오류·잠금·중지·삭제)를 구분하지 않고 같은 401을 낸다.

    로그인 시도 제한: 비밀번호가 연속 LOGIN_MAX_FAILURES번 틀리면 계정을 LOGIN_LOCK_MINUTES분 동안 잠근다.
    잠긴 동안에는 맞는 비밀번호도 받지 않는다. 횟수와 잠금 시각은 DB에 둔다(백엔드가 여러 개 떠 있으므로).
    """
    settings = get_settings()
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    now = datetime.now(UTC)
    if user is None:
        burn_password_check(password)
        reason = "unknown_account"
    elif user.locked_until is not None and user.locked_until > now:
        burn_password_check(password)
        reason = "account_locked"
    elif not verify_password(password, user.password_hash):
        reason = "bad_password"
        if settings.login_max_failures > 0 and user.status not in ("SUSPENDED", "DELETED"):
            # 동시에 여러 요청이 와도 세어지도록 DB에서 더한다
            count = db.execute(
                update(User)
                .where(User.id == user.id)
                .values(failed_login_count=User.failed_login_count + 1)
                .returning(User.failed_login_count)
            ).scalar_one()
            if count >= settings.login_max_failures:
                db.execute(
                    update(User)
                    .where(User.id == user.id)
                    .values(failed_login_count=0, locked_until=now + timedelta(minutes=settings.login_lock_minutes))
                )
                security_log.record(
                    db, "login_locked", security_log.BLOCKED, user_id=user.id, target=f"user:{user.id}",
                    reason=f"failures={count}", commit=False,
                )
    elif user.status in ("SUSPENDED", "DELETED"):
        reason = f"account_{user.status.lower()}"
    else:
        if user.failed_login_count or user.locked_until is not None:
            db.execute(update(User).where(User.id == user.id).values(failed_login_count=0, locked_until=None))
        security_log.record(db, "login", security_log.ALLOWED, user_id=user.id)
        return user
    security_log.record(db, "login", security_log.BLOCKED, user_id=user.id if user else None, reason=reason)
    raise AppError(401, "LOGIN_FAILED", LOGIN_FAILED_MESSAGE)


def _name_key(name: str) -> str:
    return "".join(name.split()).lower()  # 띄어쓰기·대소문자만 다른 이름은 같은 이름으로 본다


def name_taken(db: Session, name: str, *, except_id: int | None = None) -> bool:
    """삭제되지 않은 계정 가운데 같은 이름이 있는가.

    화면(열람 현황, 조치 기록, 승인자)에 이름이 나오므로 동명이인이 섞이지 않게 가입 때 막는다.
    삭제된 계정은 이름이 비워져 있어 걸리지 않는다. 계정 수가 적어 목록을 읽어 비교한다.
    """
    key = _name_key(name)
    rows = db.execute(select(User.id, User.name).where(User.name.is_not(None), User.status != "DELETED")).all()
    return any(_name_key(n) == key for i, n in rows if i != except_id)


def change_role(
    db: Session, actor: User, target: User, *, role: str, recipient_group: str | None, department: str | None = None
) -> User:
    """열람 승인된 계정의 역할·수신 그룹을 바꾼다(승인 때 잘못 고른 경우, 담당이 바뀐 경우).

    - 활성(ACTIVE) 계정만 바꾼다. 마지막 남은 활성 검토자는 다른 역할로 바꿀 수 없다(T-38).
    - 본인 계정의 역할·수신 그룹은 바꿀 수 없다(409 SELF_ACCOUNT). 소속만 바꾸는 것은 된다.
    - 수신자 목록을 함께 맞춘다(_sync_recipient): 수신자가 되면 그 그룹으로 넣고, 아니게 되면 발송에서 뺀다.
    - department를 주면 소속도 바꾼다(빈 글자는 소속 없음). None이면 그대로 둔다.
    - 역할은 요청마다 DB에서 읽으므로 바꾼 즉시 적용된다.
    """
    if role == "recipient" and not recipient_group:
        raise AppError(400, "GROUP_REQUIRED", "수신자는 수신 그룹을 지정해야 합니다.")
    group = recipient_group if role == "recipient" else None
    old = f"{target.role}/{target.recipient_group or '-'}"
    if target.role == "reviewer" and role != "reviewer":
        _guard_last_reviewer(db, actor, target, "user_role")
    if role != target.role or group != target.recipient_group:
        _guard_self(db, actor, target, "user_role")
    values = {"role": role, "recipient_group": group}
    if department is not None:
        values["department"] = department.strip() or None
    _transition(db, target, "ACTIVE", values)
    _sync_recipient(db, target, group)
    security_log.record(
        db, "user_role", security_log.ALLOWED, user_id=actor.id, target=f"user:{target.id}",
        reason=f"{old}->{role}/{group or '-'}", commit=False,
    )
    db.commit()
    db.refresh(target)
    return target


def revoke_tokens(db: Session, user: User, action: str) -> None:
    """이 계정으로 발급된 토큰을 모두 무효로 만든다(로그아웃: T-04)."""
    db.execute(update(User).where(User.id == user.id).values(token_version=User.token_version + 1))
    security_log.record(db, action, security_log.ALLOWED, user_id=user.id, target=f"user:{user.id}", commit=False)
    db.commit()
    db.refresh(user)


def change_password(db: Session, user: User, current: str, new: str) -> User:
    """본인 비밀번호 변경. 현재 비밀번호를 확인하고, 바꾸면 이전 토큰을 모두 무효로 만든다(T-04)."""
    target = f"user:{user.id}"
    if not user.password_hash:
        raise AppError(400, "NO_PASSWORD", "Google 계정으로 로그인하는 계정은 비밀번호가 없습니다.")
    if not verify_password(current, user.password_hash):
        security_log.record(db, "password_change", security_log.BLOCKED, user_id=user.id, target=target, reason="bad_password")
        raise AppError(400, "PASSWORD_MISMATCH", "현재 비밀번호가 올바르지 않습니다.")
    problems = password_problems(new, email=user.email, name=user.name)
    if verify_password(new, user.password_hash):
        problems.append("현재 비밀번호와 다른 비밀번호를 쓰십시오.")
    if problems:
        raise AppError(400, "VALIDATION_ERROR", " ".join(problems))
    db.execute(
        update(User)
        .where(User.id == user.id)
        .values(
            password_hash=hash_password(new), token_version=User.token_version + 1, failed_login_count=0,
            locked_until=None,
        )
    )
    security_log.record(db, "password_change", security_log.ALLOWED, user_id=user.id, target=target, commit=False)
    db.commit()
    db.refresh(user)
    return user


RESET_TICKET = "pwreset"


def start_password_reset(db: Session, email: str) -> bool:
    """비밀번호 찾기: 계정이 있으면 재설정 링크를 메일로 보낸다. 보냈으면 True.

    호출하는 쪽은 결과와 상관없이 같은 응답을 준다(계정 유무를 드러내지 않는다).
    링크에는 짧은 수명의 서명 ticket이 들어 있다. ticket에는 계정 번호와 현재 토큰 버전만 넣는다:
    비밀번호를 바꾸면 버전이 올라 같은 링크를 다시 쓸 수 없다. 중지·삭제 계정과 비밀번호가 없는 계정(Google)은 보내지 않는다.
    """
    settings = get_settings()
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None or user.status in ("SUSPENDED", "DELETED") or not user.password_hash:
        security_log.record(db, "password_reset_request", security_log.BLOCKED, reason="no_account")
        return False
    ticket = sign_short(RESET_TICKET, {"sub": str(user.id), "ver": user.token_version}, settings.password_reset_minutes * 60)
    link = f"{settings.app_base_url.rstrip('/')}/reset-password#ticket={ticket}"
    html = (
        "<p>CS처리 위클리 비밀번호 재설정 안내입니다.</p>"
        f'<p><a href="{link}">비밀번호 다시 정하기</a></p>'
        f"<p>{settings.password_reset_minutes}분 안에 눌러 주십시오. 한 번 쓰면 다시 쓸 수 없습니다. "
        "본인이 요청하지 않았다면 이 메일을 무시하십시오. 비밀번호는 바뀌지 않습니다.</p>"
        f'<p style="font-size:12px;color:#6b7280">버튼이 열리지 않으면 이 주소를 복사하십시오: {link}</p>'
    )
    try:
        mailer.send(user.email, "[CS처리 위클리] 비밀번호 재설정", html, auth=True)
    except mailer.MailError:
        security_log.record(db, "password_reset_request", security_log.BLOCKED, user_id=user.id, reason="mail_failed")
        return False
    if mailer.provider_for(auth=True) != "smtp":
        logger.warning("[개발용] 메일을 보내지 않는 설정이라 재설정 링크를 로그에 남깁니다: user=%s link=%s", user.id, link)
    security_log.record(db, "password_reset_request", security_log.ALLOWED, user_id=user.id, target=f"user:{user.id}")
    return True


def finish_password_reset(db: Session, ticket: str, new: str) -> None:
    """재설정 링크의 ticket이 맞으면 새 비밀번호로 바꾼다. 이전 토큰은 모두 무효가 되고 로그인 잠금도 풀린다."""
    failed = AppError(400, "RESET_INVALID", "재설정 링크가 올바르지 않거나 만료되었습니다. 다시 요청해 주십시오.")
    claims = read_short(RESET_TICKET, ticket)
    try:
        user = db.get(User, int(claims["sub"])) if claims else None
    except (KeyError, TypeError, ValueError):
        user = None
    if user is None or user.status in ("SUSPENDED", "DELETED") or claims.get("ver") != user.token_version:
        security_log.record(db, "password_reset", security_log.BLOCKED, user_id=user.id if user else None, reason="bad_ticket")
        raise failed
    problems = password_problems(new, email=user.email, name=user.name)
    if problems:
        raise AppError(400, "VALIDATION_ERROR", " ".join(problems))
    result = db.execute(
        update(User)
        .where(User.id == user.id, User.token_version == claims["ver"])  # 같은 링크로 동시에 두 번 바꾸지 못하게
        .values(
            password_hash=hash_password(new), token_version=User.token_version + 1, failed_login_count=0,
            locked_until=None,
        )
    )
    if result.rowcount == 0:
        db.rollback()
        raise failed
    security_log.record(db, "password_reset", security_log.ALLOWED, user_id=user.id, target=f"user:{user.id}", commit=False)
    db.commit()


def _is_last_active_reviewer(db: Session, target: User) -> bool:
    """대상이 하나 남은 활성 검토자인지. 활성 검토자 행을 잠가 동시에 서로를 내리는 일을 막는다."""
    if target.role != "reviewer" or target.status != "ACTIVE":
        return False
    ids = db.scalars(
        select(User.id).where(User.role == "reviewer", User.status == "ACTIVE").with_for_update()
    ).all()
    return len(ids) <= 1


def _guard_last_reviewer(db: Session, actor: User, target: User, action: str) -> None:
    if _is_last_active_reviewer(db, target):
        db.rollback()
        security_log.record(
            db, action, security_log.BLOCKED, user_id=actor.id, target=f"user:{target.id}", reason="last_reviewer"
        )
        raise AppError(409, "LAST_REVIEWER", "활성 검토자가 1명뿐이라 이 계정은 바꿀 수 없습니다.")


def _guard_self(db: Session, actor: User, target: User, action: str) -> None:
    """팀장이 본인 계정의 상태·역할을 바꾸지 못하게 한다(실수로 권한을 잃거나, 훔친 토큰으로 계정을 망가뜨리는 것 방지).

    다른 팀장이 바꾸거나 본인이 탈퇴(API-28, 비밀번호 확인)하는 길은 그대로 둔다.
    마지막 검토자 검사 뒤에 부르므로, 팀장이 1명뿐일 때는 409 LAST_REVIEWER가 먼저 나온다.
    """
    if actor.id == target.id:
        db.rollback()
        security_log.record(db, action, security_log.BLOCKED, user_id=actor.id, target=f"user:{target.id}", reason="self")
        raise AppError(
            409, "SELF_ACCOUNT", "본인 계정의 상태와 역할은 바꿀 수 없습니다. 다른 팀장에게 요청하십시오."
        )


def _transition(db: Session, target: User, expected: str, values: dict) -> None:
    result = db.execute(update(User).where(User.id == target.id, User.status == expected).values(**values))
    if result.rowcount == 0:
        db.rollback()
        raise _conflict()


def _mark_deleted(db: Session, target: User, expected: str) -> None:
    """탈퇴·삭제: 이름을 비우고 이메일을 겹치지 않는 값으로 바꾼다. 같은 이메일로 다시 가입할 수 있다."""
    old_email = target.email
    _transition(
        db, target, expected,
        {
            "status": "DELETED", "name": None, "department": None, "email": f"deleted-{target.id}",
            "password_hash": "", "token_version": User.token_version + 1,
        },
    )
    # 통제 2: 같은 이메일의 수신자 행은 발송에서 뺀다
    db.execute(update(Recipient).where(Recipient.email == old_email).values(active=False))


def _mail_domain_allowed(email: str) -> bool:
    allowed = {d.strip().lower() for d in get_settings().mail_allowed_domains.split(",") if d.strip()}
    return not allowed or email.rsplit("@", 1)[-1].lower() in allowed


def _sync_recipient(db: Session, target: User, group: str | None) -> None:
    """계정의 역할·그룹에 수신자 목록을 맞춘다(커밋은 호출한 쪽).

    수신자로 승인하거나 그룹을 바꾸면 같은 이메일의 행을 그 그룹으로 켜고, 없으면 만든다.
    수신자가 아니게 되면 그 행을 발송에서 뺀다. 이렇게 해야 승인만으로 알림 메일과 열람 현황이 맞는다.
    허용 도메인(MAIL_ALLOWED_DOMAINS)이 정해져 있는데 그 밖의 주소면 목록에 넣지 않는다(T-21).
    """
    row = db.scalar(select(Recipient).where(Recipient.email == target.email))
    if group is None:
        if row is not None:
            row.active = False
        return
    if not _mail_domain_allowed(target.email):
        if row is not None:
            row.active = False
        return
    if row is None:
        db.add(Recipient(recipient_group=group, name=target.name or target.email, email=target.email, active=True))
    else:
        row.recipient_group, row.active = group, True
        row.name = target.name or row.name


def approve(db: Session, actor: User, target: User, *, role: str, recipient_group: str | None) -> User:
    if role == "recipient" and not recipient_group:
        raise AppError(400, "GROUP_REQUIRED", "수신자는 수신 그룹을 지정해야 합니다.")
    group = recipient_group if role == "recipient" else None
    _transition(
        db, target, "PENDING", {"status": "ACTIVE", "role": role, "recipient_group": group, "approved_by": actor.id, "approved_at": func.now()}
    )
    _sync_recipient(db, target, group)
    security_log.record(
        db, "user_approve", security_log.ALLOWED, user_id=actor.id, target=f"user:{target.id}",
        reason=f"PENDING->ACTIVE role={role} group={group or '-'}", commit=False,
    )
    db.commit()
    db.refresh(target)
    return target


def reject(db: Session, actor: User, target: User) -> User:
    _transition(db, target, "PENDING", {"status": "REJECTED"})
    security_log.record(
        db, "user_reject", security_log.ALLOWED, user_id=actor.id, target=f"user:{target.id}",
        reason="PENDING->REJECTED", commit=False,
    )
    db.commit()
    db.refresh(target)
    return target


def change_status(db: Session, actor: User, target: User, new_status: str) -> User:
    old = target.status
    if new_status not in STATUS_TRANSITIONS.get(old, set()):
        security_log.record(
            db, "user_status", security_log.BLOCKED, user_id=actor.id, target=f"user:{target.id}",
            reason=f"transition {old}->{new_status}",
        )
        raise _conflict("허용되지 않는 상태 전환입니다.")
    _guard_last_reviewer(db, actor, target, "user_status")
    _guard_self(db, actor, target, "user_status")
    if new_status == "DELETED":
        _mark_deleted(db, target, old)
    else:
        values = {"status": new_status}
        if new_status == "ACTIVE":  # 복구·활성화하면 로그인 잠금도 푼다
            values |= {"failed_login_count": 0, "locked_until": None}
        elif new_status == "SUSPENDED":
            # 중지: 발급된 토큰을 무효로 만든다. 나중에 복구해도 예전 토큰은 받지 않는다(T-04).
            # 열람 비활성(DISABLED)은 로그인은 되고 보호 API만 403이므로 토큰은 그대로 둔다
            values |= {"token_version": User.token_version + 1}
        _transition(db, target, old, values)
    security_log.record(
        db, "user_status", security_log.ALLOWED, user_id=actor.id, target=f"user:{target.id}",
        reason=f"{old}->{new_status}", commit=False,
    )
    db.commit()
    db.refresh(target)
    return target


WITHDRAW_MAX_FAILURES, WITHDRAW_FAILURE_WINDOW = 5, 600  # 같은 계정의 탈퇴 비밀번호 오류: 10분에 5번까지
RECENT_LOGIN_SECONDS = 600  # 비밀번호가 없는 계정의 탈퇴: 로그인한 지 이 시간 안이어야 한다


def withdraw(db: Session, user: User, password: str, token_issued_at: int | None = None) -> User:
    """본인 탈퇴. 현재 비밀번호를 다시 확인한다(통제 4).

    Google로만 로그인하는 계정은 비밀번호가 없다. 대신 방금 로그인한 토큰인지 본다
    (오래된 토큰을 훔쳐도 탈퇴시킬 수 없게). 지났으면 다시 로그인한 뒤 탈퇴한다.
    """
    target = f"user:{user.id}"
    if rate_limit.blocked("withdraw_fail", str(user.id), WITHDRAW_MAX_FAILURES, WITHDRAW_FAILURE_WINDOW):
        # 탈취한 토큰으로 비밀번호를 여러 번 넣어 보는 시도(T-37). 맞는 비밀번호도 잠시 받지 않는다
        security_log.record(db, "withdraw", security_log.BLOCKED, user_id=user.id, target=target, reason="rate_limit")
        raise rate_limit.too_many("탈퇴 시도가 너무 많습니다. 잠시 후 다시 시도해 주십시오.")
    if user.password_hash:
        if not verify_password(password, user.password_hash):
            rate_limit.allow("withdraw_fail", str(user.id), WITHDRAW_MAX_FAILURES, WITHDRAW_FAILURE_WINDOW)
            security_log.record(db, "withdraw", security_log.BLOCKED, user_id=user.id, target=target, reason="bad_password")
            # 401로 답하면 화면이 로그아웃시키므로 400으로 답한다
            raise AppError(400, "PASSWORD_MISMATCH", "비밀번호가 올바르지 않습니다.")
    else:
        age = datetime.now(UTC).timestamp() - (token_issued_at or 0)
        if age > RECENT_LOGIN_SECONDS:
            security_log.record(db, "withdraw", security_log.BLOCKED, user_id=user.id, target=target, reason="stale_login")
            raise AppError(400, "RELOGIN_REQUIRED", "다시 로그인한 뒤 10분 안에 탈퇴해 주십시오.")
    _guard_last_reviewer(db, user, user, "withdraw")
    old = user.status
    _mark_deleted(db, user, old)
    security_log.record(
        db, "withdraw", security_log.ALLOWED, user_id=user.id, target=target, reason=f"{old}->DELETED", commit=False
    )
    db.commit()
    db.refresh(user)
    return user


def login_with_google(db: Session, *, sub: str, email: str, name: str | None) -> User:
    """Google이 확인한 계정으로 로그인한다. 처음이면 PENDING(열람 승인 대기) 계정을 만든다.

    - 역할·수신 그룹은 주지 않는다. 비밀번호 가입과 똑같이 팀장의 열람 승인을 거친다.
    - 중지·삭제 계정은 거부한다(비밀번호 로그인과 같은 규칙).
    - 같은 이메일의 계정이 이미 있으면 그 계정에 연결한다. 그 계정이 아직 승인 전(PENDING)이면 비밀번호를 지운다:
      가입 때 이메일 소유를 확인하지 않으므로, 다른 사람이 그 이메일로 먼저 가입해 둔 비밀번호가 남지 않게 한다.
    """
    email = email.strip().lower()
    user = db.scalar(select(User).where(User.google_sub == sub))
    if user is None:
        user = db.scalar(select(User).where(User.email == email))
        if user is not None and user.google_sub not in (None, sub):
            security_log.record(db, "oauth_login", security_log.BLOCKED, user_id=user.id, reason="sub_mismatch")
            raise AppError(401, "LOGIN_FAILED", LOGIN_FAILED_MESSAGE)
    if user is None:
        display = (name or email.split("@")[0])[:50]
        if name_taken(db, display):  # Google이 준 이름이 이미 있으면 이메일 아이디를 붙여 구분한다
            display = f"{display[:30]} ({email.split('@')[0][:17]})"
        user = User(email=email, password_hash="", name=display, google_sub=sub)
        db.add(user)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            raise AppError(401, "LOGIN_FAILED", LOGIN_FAILED_MESSAGE) from None
        security_log.record(db, "signup", security_log.ALLOWED, user_id=user.id, target=f"user:{user.id}", reason="google", commit=False)
    elif user.status in ("SUSPENDED", "DELETED"):
        security_log.record(db, "oauth_login", security_log.BLOCKED, user_id=user.id, reason=f"account_{user.status.lower()}")
        raise AppError(401, "LOGIN_FAILED", LOGIN_FAILED_MESSAGE)
    elif user.google_sub is None:
        values = {"google_sub": sub}
        if user.status == "PENDING":
            values["password_hash"] = ""
        db.execute(update(User).where(User.id == user.id).values(**values))
        security_log.record(db, "oauth_link", security_log.ALLOWED, user_id=user.id, target=f"user:{user.id}", commit=False)
    security_log.record(db, "oauth_login", security_log.ALLOWED, user_id=user.id, commit=False)
    db.commit()
    db.refresh(user)
    return user


def list_users(db: Session, status: str | None) -> list[User]:
    """status를 주지 않으면 삭제된 계정은 뺀다(이름·이메일이 지워진 빈 행이라 평소 목록에는 필요 없다).

    삭제된 계정의 행 자체는 지우지 않는다. 열람 기록·조치 기록·승인자·업로드가 그 행을 가리키고(감사 기록),
    앱 DB 계정에는 DELETE 권한이 없다. 보려면 status=DELETED로 따로 조회한다.
    """
    query = select(User).where(User.purged_at.is_(None)).order_by(User.created_at.desc(), User.id.desc())
    query = query.where(User.status == status) if status else query.where(User.status != "DELETED")
    return list(db.scalars(query))


def purge(db: Session, actor: User, target: User) -> None:
    """삭제된 계정을 사용자 목록에서 지운다(다시 보이게 할 수 없다).

    행 자체는 남긴다. 이름·이메일·비밀번호는 삭제할 때 이미 비워졌고, 남는 것은 번호와 역할·상태뿐이다.
    열람 기록·조치 기록·승인자·업로드가 이 번호를 가리키므로 행을 없애면 그 기록이 깨진다
    (앱 DB 계정에도 DELETE 권한이 없다). 그래서 '보이지 않게'만 한다.
    """
    result = db.execute(
        update(User)
        .where(User.id == target.id, User.status == "DELETED", User.purged_at.is_(None))
        .values(purged_at=func.now())
    )
    if result.rowcount == 0:
        db.rollback()
        raise _conflict("삭제된 계정만 목록에서 지울 수 있습니다.")
    security_log.record(
        db, "user_purge", security_log.ALLOWED, user_id=actor.id, target=f"user:{target.id}", commit=False
    )
    db.commit()


def count_active_reviewers(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(User).where(User.role == "reviewer", User.status == "ACTIVE"))
