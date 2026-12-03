-- 앱 전용 DB 계정(cs_app) 권한. 로컬 PostgreSQL과 RDS에서 같은 파일을 쓴다.
--
-- 계정 2개
--   소유자 계정: 마이그레이션(alembic), 시드, 테스트 DB 정리에만 쓴다 (MIGRATION_DATABASE_URL)
--   앱 계정 cs_app: 서버 실행과 API 시험에 쓴다 (DATABASE_URL)
--
-- 실행: 소유자 계정으로, `alembic upgrade head` 뒤에 실행한다. 여러 번 실행해도 결과가 같다.
--   python -m scripts.apply_roles            (psql 없이, MIGRATION_DATABASE_URL. 배포 Job에서 쓰는 방법)
--   psql "<소유자 연결 문자열>" -v ON_ERROR_STOP=1 -f scripts/db_roles.sql   (psql이 있으면 이것도 같음)
-- 테이블을 새로 만드는 마이그레이션을 추가하면 이 파일의 목록에도 추가하고 다시 실행한다.
--
-- 비밀번호는 이 파일에 쓰지 않는다. 계정을 만든 뒤 따로 정한다.
--   python -m scripts.apply_roles --password-env <비밀번호가 든 환경 변수 이름>   또는 psql에서: \password cs_app

-- 1) 계정이 없으면 만든다(비밀번호 없음 → 비밀번호를 정하기 전에는 접속할 수 없다)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'cs_app') THEN
        CREATE ROLE cs_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
    END IF;
END
$$;

-- 2) 이전에 준 권한을 모두 거둔 뒤 다시 준다
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM cs_app;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM cs_app;
REVOKE ALL ON SCHEMA public FROM cs_app;

-- 3) 스키마는 사용만. 테이블을 만들거나 바꿀 수 없다(CREATE 없음)
GRANT USAGE ON SCHEMA public TO cs_app;

-- 4) 업무 테이블: SELECT·INSERT·UPDATE만. DELETE·TRUNCATE·REFERENCES·TRIGGER는 주지 않는다
GRANT SELECT, INSERT, UPDATE ON TABLE
    users,
    uploads,
    consults,
    reports,
    recipients,
    deliveries,
    report_reads,
    issues
TO cs_app;

-- 5) 보안 이벤트: INSERT만. 앱은 기록을 읽거나 고치거나 지울 수 없다
GRANT INSERT ON TABLE security_events TO cs_app;

-- 6) 이슈 이력(0007): SELECT·INSERT만. 추가만 하고 고치거나 지우지 않는다
GRANT SELECT, INSERT ON TABLE issue_history TO cs_app;

-- alembic_version에는 권한을 주지 않는다(마이그레이션은 소유자 계정으로만 한다).
-- 기본키는 identity 열이라 시퀀스 권한이 따로 필요 없다.
