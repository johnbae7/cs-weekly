"""메일 발송 (docs/prd.md 7.4 / T4-4-1, T5-2-1, T5-2-4). MAIL_PROVIDER: smtp(Gmail SMTP) 또는 console.

- 인증 메일(2단계 인증 코드·비밀번호 재설정)은 MAIL_AUTH_PROVIDER를 따른다. 비면 MAIL_PROVIDER(2026-12-03).

- console: 보내지 않고 로그에 건수만 남긴다(로컬용). 주소·본문은 로그에 남기지 않는다.
- smtp: Gmail SMTP(SSL 465). 발신 주소(MAIL_FROM)는 SMTP_USER와 같은 주소여야 한다.
- 제목·주소의 줄바꿈은 지운다(메일 헤더에 다른 내용을 끼워 넣지 못하게).
- 오류 내용은 짧게 잘라 돌려준다(비밀값·서버 응답 전체가 DB에 남지 않게).
- 받는 주소를 정하는 일(허용 목록·계정 상태)은 delivery.py가 한다. 이 파일은 보내기만 한다.
"""

import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from app.core.config import get_settings

logger = logging.getLogger(__name__)
SMTP_HOST, SMTP_PORT = "smtp.gmail.com", 465
SMTP_TIMEOUT = 20
ERROR_MAX = 200
FROM_NAME = "CS처리 위클리"

_env = Environment(
    loader=FileSystemLoader(Path(__file__).resolve().parents[1] / "templates"),
    autoescape=select_autoescape(enabled_extensions=("html", "j2"), default=True),
    undefined=StrictUndefined,
)


def _format_score(value) -> str:
    f = float(value)
    return f"{f:.0f}" if f.is_integer() else f"{f:.1f}"


_env.filters["score"] = _format_score


class MailError(Exception):
    """발송 실패. 메시지는 이력에 저장해도 되는 짧은 문구다."""


def clean_header(value: str) -> str:
    return " ".join(str(value).replace("\r", " ").replace("\n", " ").split())


def render(template: str, **context) -> str:
    return _env.get_template(f"mail/{template}.html.j2").render(**context)


def provider_for(auth: bool = False) -> str:
    """보낼 방식(smtp·console). 인증 메일은 MAIL_AUTH_PROVIDER가 있으면 그 값, 없으면 MAIL_PROVIDER."""
    settings = get_settings()
    value = (settings.mail_auth_provider if auth else "").strip() or settings.mail_provider
    return value.strip().lower()


def _deliver(to: str, subject: str, html: str, provider: str) -> None:
    settings = get_settings()
    if provider == "console":
        logger.info("메일 1건 (console: 실제로 보내지 않음)")
        return
    if provider != "smtp":
        raise MailError("메일 설정 오류: MAIL_PROVIDER·MAIL_AUTH_PROVIDER")
    if not (settings.smtp_user and settings.smtp_password and settings.mail_from):
        raise MailError("메일 설정 오류: 발신 계정 없음")
    message = EmailMessage()
    message["From"] = formataddr((FROM_NAME, clean_header(settings.mail_from)))
    message["To"] = to
    message["Subject"] = subject
    message.set_content("이 메일은 HTML로 작성되었습니다. HTML을 볼 수 있는 메일 앱에서 열어 주십시오.")
    message.add_alternative(html, subtype="html")
    try:
        with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=SMTP_TIMEOUT, context=ssl.create_default_context()) as smtp:
            smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.send_message(message)
    except smtplib.SMTPAuthenticationError:
        raise MailError("메일 서버 로그인 실패") from None
    except smtplib.SMTPRecipientsRefused:
        raise MailError("받는 주소를 메일 서버가 거부") from None
    except (smtplib.SMTPException, OSError) as exc:
        raise MailError(f"메일 서버 오류: {type(exc).__name__}"[:ERROR_MAX]) from None


def send(to: str, subject: str, html: str, *, auth: bool = False) -> None:
    """메일 1통. 실패하면 MailError. auth=True는 인증 메일(MAIL_AUTH_PROVIDER)."""
    to, subject = clean_header(to), clean_header(subject)
    if not to or "@" not in to or " " in to or "," in to or ";" in to:
        raise MailError("받는 주소 형식 오류")
    _deliver(to, subject, html, provider_for(auth))
