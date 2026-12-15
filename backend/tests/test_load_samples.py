"""scripts/load_samples.py: 옵션 없이는 지난 주만, --include-future는 year2026 52주 전체, 로컬이 아닌 DB는 거부."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select

from app.core.config import get_settings
from app.models import Upload
from app.services import upload_parser
from scripts import load_samples

REMOTE = "postgresql://u:changeme@db.example.com:5432/cs_weekly"


@pytest.fixture
def run(world, db, db_urls, monkeypatch):
    """시험 DB(world의 client 픽스처가 연결을 바꿔 둔다)에서 스크립트를 실행한다. 오늘은 2026-12-15(W51)로 고정."""
    owner_url, app_url = db_urls
    monkeypatch.setattr(get_settings(), "database_url", app_url)
    monkeypatch.setattr(get_settings(), "migration_database_url", owner_url)

    def _run(*args: str) -> int:
        # 스크립트가 '지금'을 바꾸므로 실행마다 다시 고정한다. 시험이 끝나면 monkeypatch가 되돌린다
        monkeypatch.setattr(upload_parser, "_now", lambda: datetime(2026, 12, 15, 3, 0, tzinfo=UTC))
        monkeypatch.setattr("sys.argv", ["load_samples", "--email", world["uploader"].email, *args])
        return load_samples.main()

    return _run


def _loaded(db) -> tuple[int, int, set[str]]:
    db.rollback()  # 스크립트가 다른 연결로 저장한 값을 새로 읽는다
    count, rows = db.execute(select(func.count(Upload.id), func.coalesce(func.sum(Upload.row_count), 0))).one()
    return count, rows, set(db.scalars(select(Upload.file_name)))


def test_default_skips_future_weeks_and_include_future_loads_all_52(run, db):
    assert run() == 0
    count, _, names = _loaded(db)
    assert count == 50 and not names & {"W51.csv", "W52.csv"}  # 기본값: 지난 주만

    assert run("--include-future") == 0
    count, rows, names = _loaded(db)
    assert (count, rows) == (52, 39_336)  # 이미 넣은 50주는 건너뛰고 남은 2주만 더 들어간다
    assert names == {f"W{n:02d}.csv" for n in range(1, 53)}


@pytest.mark.parametrize("args", [(), ("--include-future",)])
def test_remote_db_is_refused_without_allow_remote(run, db, monkeypatch, capsys, args):
    monkeypatch.setattr(get_settings(), "database_url", REMOTE)
    assert run(*args) == 1
    assert "--allow-remote" in capsys.readouterr().err
    assert _loaded(db)[0] == 0
