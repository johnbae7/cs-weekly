"""로그인 뒤 돌아갈 주소 검사(T-10, 2026-12-02 보완). 화면 safeNext(frontend/src/api/client.js)와 같은 규칙.

'/'로 시작하지 않음(외부 주소), '//'로 시작, 역슬래시, 제어 문자(0x00~0x1F, 0x7F), 300자 초과,
로그인·가입·Google 화면이면 첫 화면(/)으로 보낸다.
"""

from urllib.parse import unquote

import pytest

from app.services.google_oauth import safe_next

UNSAFE = [
    None,
    "",
    "view/48",
    "https://evil.example.com",
    "javascript:alert(1)",
    "//evil.example.com",
    "/\\evil.example.com",
    "/\t/evil.example.com",
    "/\n/evil.example.com",
    "/\r/evil.example.com",
    "/\x00/evil.example.com",
    "/\x1f/evil.example.com",
    "/\x7f/evil.example.com",
    "/view/48\t",
    "/" + "a" * 300,
    "/login?next=/view/1",
    "/signup",
    "/oauth/callback",
]
SAFE = ["/", "/view", "/view/48", "/reports/48", "/issues", "/compare/weeks?from=2026-W47"]


@pytest.mark.parametrize("value", UNSAFE)
def test_unsafe_return_paths_go_to_first_screen(value):
    assert safe_next(value) == "/"


def test_percent_encoded_tab_in_link_is_ignored():
    # 메일·주소창의 /%09/evil.example.com 은 주소 해석 뒤 '/\t/evil.example.com'이 된다
    value = unquote("/%09/evil.example.com")
    assert value == "/\t/evil.example.com"
    assert safe_next(value) == "/"


@pytest.mark.parametrize("value", SAFE)
def test_in_app_paths_are_kept(value):
    assert safe_next(value) == value
