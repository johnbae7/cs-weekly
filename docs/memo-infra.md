# 인프라 담당에게 전하는 메모 (2026-12-03 기준)

앱 저장소에서 바뀐 것 중 배포 설정에 영향을 주는 것만 모았습니다. 근거는 `README.md`, `docs/prd.md` 11장·12.4, `.env.example`입니다.
`docs/contract.md`는 아직 고치지 않았습니다(아래 6번). 값이 다르면 이 메모가 아니라 `.env.example`과 코드가 기준입니다.

## 1. 환경 변수

| 변수 | 비밀값 | 바뀐 점 |
|---|---|---|
| `SESSION_SECRET` | 비밀값 | 새로 생김. 새로고침 때 로그인을 되살리는 쿠키의 서명 키. 비워 두면 `JWT_SECRET`을 같이 쓴다. 배포에서는 따로 넣는 것을 권한다 |
| `PII_RETENTION_DAYS` | | 새로 생김. 기본 0(정리하지 않음). 정리는 앱이 아니라 스크립트(3번)가 한다 |
| `LLM_PROVIDER_ORDER` | | 기본값이 `claude,gemini`로 바뀜. Groq는 제외(주 800건 입력을 받지 못함). `GROQ_API_KEY`·`GROQ_MODEL`은 넣지 않아도 된다 |
| `MIGRATION_DATABASE_URL` | 비밀값 | 마이그레이션은 소유자 계정, 앱은 `cs_app` 계정(`DATABASE_URL`)으로 나눠 쓴다 |
| `MAIL_PROVIDER` | | 배포는 `smtp`. `console`이면 메일을 보내지 않고 2단계 인증 코드·비밀번호 재설정 링크를 로그에 남기므로 배포에서 쓰면 안 된다 |

전체 목록은 저장소 루트 `.env.example`에 있습니다.

## 2. DB를 처음 만드는 순서 (마이그레이션 0001~0009)

1. `alembic upgrade head` (소유자 계정)
2. `psql … -f backend/scripts/db_roles.sql` (앱 계정 `cs_app` 권한. 비밀번호는 psql의 `\password cs_app`)
3. `python -m scripts.seed` (시드 계정·수신자)
4. 필요하면 `load_samples`, `backfill_reports --approve --mock-only`

- 2026-12-03에 빈 임시 DB와 시연용 DB(`cs_weekly_demo`)에서 이 순서로 만들어 확인했습니다. 슈퍼유저가 아닌 소유자 계정으로도 통과했습니다.
- 테이블을 새로 만드는 마이그레이션이 생기면 `db_roles.sql`을 다시 실행해야 합니다.
- `seed`·`load_samples`·`backfill_reports`·`purge_pii`·`admin_sql_log`는 DB 주소가 로컬이 아니면 멈춥니다. RDS에서 돌릴 때는 대상을 확인하고 `--allow-remote`를 붙입니다.
- pytest는 로컬 DB에서만 돕니다(로컬이 아닌 시험 DB 주소는 거부).

## 3. 주기적으로 돌릴 것 (앱 안에 스케줄러가 없음)

- `python -m scripts.purge_pii --days <N> --apply`: 보존 기간이 지난 상담의 개인정보 열과 본문 속 개인정보를 지웁니다. 되돌릴 수 없으므로 먼저 백업합니다. 주기와 기간은 아직 정하지 않았습니다.
- 운영자가 DB를 직접 고쳤을 때 `python -m scripts.admin_sql_log …`로 기록을 남깁니다.

## 4. 로그

- 앱의 INFO 로그가 표준 출력으로 나갑니다(게시 결과, Claude 사용량 토큰 수 등). 형식: `시각 수준 모듈 메시지`. 본문·주소·개인정보는 남기지 않습니다.
- 보안 기록(`security_events`)에 접속 IP 열이 생겼습니다. IP는 `X-Forwarded-For`의 **마지막 값**을 씁니다. Ingress(ALB)가 이 헤더의 끝에 실제 접속 주소를 붙이는 구성이어야 맞는 값이 남습니다. 같은 값으로 로그인·가입 횟수 제한도 겁니다.

## 5. 아직 정해지지 않은 것

- RDS로 옮기는 시점(개발·시험은 로컬 PostgreSQL에서 합니다).
- 생성 시간: 실제 Claude로 주 780~806건 2회, 업로드부터 초안까지 약 14~17초였습니다(로컬). `LLM_TIMEOUT`·`GENERATION_MAX_SECONDS` 기본값 안입니다.
- 요청 횟수 제한과 생성 동시 실행 수는 프로세스 메모리에 둡니다. 백엔드 파드를 2개 이상 띄우면 파드마다 따로 셉니다.

## 6. `docs/contract.md`와 다른 점 (문서를 고칠 때 리뷰 요청 예정)

- 4절에 `SESSION_SECRET`·`PII_RETENTION_DAYS`·`MIGRATION_DATABASE_URL`이 없습니다.
- 4절의 `LLM_PROVIDER_ORDER` 예시가 `claude,gemini,groq`로 남아 있습니다.
- 4절 DB 설명이 "개발 Supabase"로 남아 있습니다(지금은 로컬 PostgreSQL).
