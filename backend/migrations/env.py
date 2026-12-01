"""Alembic 실행 환경. 소유자 계정(MIGRATION_DATABASE_URL, 없으면 DATABASE_URL)으로 접속합니다.
앱 계정에는 테이블을 바꿀 권한이 없습니다 (scripts/db_roles.sql).

pytest처럼 코드에서 alembic을 부를 때는 Config의 sqlalchemy.url을 먼저 씁니다(시험 DB로만 연결하기 위해).
"""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

import app.models  # noqa: F401  모델을 불러와 metadata에 등록
from app.core.config import get_settings
from app.core.database import connect_args_for, normalize_db_url
from app.models.base import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _url() -> str:
    url = normalize_db_url(config.get_main_option("sqlalchemy.url") or get_settings().owner_database_url)
    if not url:
        raise RuntimeError("MIGRATION_DATABASE_URL(또는 DATABASE_URL) 환경 변수가 없습니다.")
    return url


def run_migrations_offline() -> None:
    context.configure(url=_url(), target_metadata=target_metadata, literal_binds=True, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    url = _url()
    engine = create_engine(url, poolclass=pool.NullPool, connect_args=connect_args_for(url))
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
