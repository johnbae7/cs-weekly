"""비밀번호 규칙 한 곳 (잠정: 협의 16, 보안 확정 전). 가입(API-17)과 시드가 같은 규칙을 쓴다.

규칙
1. 길이: PASSWORD_MIN_LENGTH(기본 10)자 이상, bcrypt 한도(72바이트) 이하
2. 구성: 영문·숫자·특수문자 중 2종류 이상
3. 추측하기 쉬운 값 금지: 흔한 비밀번호, 같은 문자 4번 연속, 연속된 문자·숫자 4개(1234, abcd),
   이메일 아이디나 이름이 들어간 값

화면(frontend/src/pages/Signup.jsx)에도 같은 안내를 보여 주지만, 판정은 항상 서버가 한다.
규칙을 바꾸면 이 파일과 화면 안내 문구를 함께 고친다.
"""

import re

from app.core.config import get_settings
from app.core.security import password_fits

# 흔히 쓰이는 비밀번호(소문자로 비교). 길이·구성 규칙을 통과하는 것 위주로 둔다
COMMON_PASSWORDS = frozenset(
    {
        "password1!", "password12", "password123", "password1234", "passw0rd123", "p@ssw0rd123",
        "qwerty1234", "qwerty12345", "qwer1234!!", "1q2w3e4r5t", "1q2w3e4r!!", "asdf1234!!",
        "abcd1234!!", "abc1234567", "a123456789", "1234567890a", "iloveyou123", "welcome123",
        "admin12345", "admin1234!", "letmein123", "changeme123", "test123456", "csweekly123",
    }
)
_SEQUENCES = ("abcdefghijklmnopqrstuvwxyz", "0123456789", "qwertyuiop", "asdfghjkl", "zxcvbnm")
_RUN = 4


def _has_repeat(value: str) -> bool:
    return re.search(rf"(.)\1{{{_RUN - 1},}}", value) is not None


def _has_sequence(value: str) -> bool:
    lowered = value.lower()
    for seq in _SEQUENCES:
        for source in (seq, seq[::-1]):
            for i in range(len(source) - _RUN + 1):
                if source[i : i + _RUN] in lowered:
                    return True
    return False


def password_problems(password: str, *, email: str | None = None, name: str | None = None) -> list[str]:
    """규칙에 맞지 않는 점을 사람이 읽을 문장으로 돌려준다. 빈 목록이면 통과."""
    min_length = get_settings().password_min_length
    problems: list[str] = []
    if len(password) < min_length:
        problems.append(f"비밀번호는 {min_length}자 이상이어야 합니다.")
    if not password_fits(password):
        problems.append("비밀번호가 너무 깁니다.")
    kinds = sum(
        bool(re.search(pattern, password)) for pattern in (r"[A-Za-z]", r"\d", r"[^A-Za-z0-9\s]")
    )
    if kinds < 2:
        problems.append("영문·숫자·특수문자 중 2종류 이상을 섞어야 합니다.")
    if _has_repeat(password) or _has_sequence(password):
        problems.append("같은 문자 반복이나 연속된 문자·숫자(예: 1234, abcd)는 쓸 수 없습니다.")
    lowered = password.lower()
    if lowered in COMMON_PASSWORDS:
        problems.append("너무 흔한 비밀번호입니다.")
    personal = [(email or "").split("@")[0].lower(), (name or "").strip().lower()]
    if any(len(p) >= 3 and p in lowered for p in personal):
        problems.append("이메일 아이디나 이름이 들어간 비밀번호는 쓸 수 없습니다.")
    return problems
