"""안전장치(2026-12-03): 시험·시드·일괄 스크립트는 로컬 DB가 아니면 시작하지 않는다."""

import pytest

from app.core.config import Settings
from app.core.database import is_local_db_url
from scripts._guard import refuse_remote

REMOTE = "postgresql://app:changeme@cs-weekly.example.ap-northeast-2.rds.amazonaws.com:5432/cs_weekly"


@pytest.mark.parametrize(
    "url",
    ["postgresql://u:p@localhost:5432/x", "postgresql+psycopg://u:p@127.0.0.1/x", "postgres://u@[::1]:5432/x", "postgresql:///x"],
)
def test_local_addresses(url):
    assert is_local_db_url(url)


@pytest.mark.parametrize("url", [REMOTE, "postgresql://u:p@10.0.3.12:5432/x", "postgresql://u:p@db.internal/x"])
def test_remote_addresses(url):
    assert not is_local_db_url(url)


def test_scripts_refuse_remote_db_unless_allowed(capsys):
    assert refuse_remote([REMOTE], allow_remote=False) is True
    assert "changeme" not in capsys.readouterr().err  # 주소(비밀번호 포함)를 출력하지 않는다
    assert refuse_remote([REMOTE], allow_remote=True) is False
    assert refuse_remote(["postgresql://u:p@localhost/x", ""], allow_remote=False) is False


def test_groq_is_not_in_the_default_provider_order():
    """Groq는 기본 순서에서 뺐다(코드는 유지). 설정으로 다시 넣을 수 있다."""
    assert Settings.model_fields["llm_provider_order"].default == "claude,gemini"
