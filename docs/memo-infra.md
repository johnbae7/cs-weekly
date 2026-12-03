# 인프라 담당에게 전하는 메모 (2026-12-03 기준)

앱 저장소에서 바뀐 것 중 배포 설정에 영향을 주는 것만 모았습니다. 근거는 `README.md`, `docs/prd.md` 11장·12.4, `.env.example`입니다.
`docs/contract.md`는 12/3에 코드에 맞춰 고쳤습니다(아래 6번, 리뷰 부탁드립니다). 값이 다르면 이 메모가 아니라 `.env.example`과 코드가 기준입니다.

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

## 6. `docs/contract.md` 개정 (2026-12-03, 리뷰 필요)

전에 다르던 3가지(`SESSION_SECRET`·`PII_RETENTION_DAYS`·`MIGRATION_DATABASE_URL` 없음, `LLM_PROVIDER_ORDER` 예시에 groq, DB 설명이 Supabase)를 고쳤고, 아래를 더했습니다. 팀 저장소에 반영할 때 리뷰어로 지정하겠습니다.

- 4절: 환경 변수 전체(분류별 표), 배포에 넣지 않는 변수(`TEST_*`, `SEED_PASSWORD`), `API_DOCS_ENABLED=false`·`MAIL_PROVIDER=smtp`·`SHOW_PII_IN_RAW_ROWS=false`는 운영 필수값
- 3절: 화면과 API는 **같은 도메인**이어야 함(세션 쿠키 `SameSite=Strict`·경로 `/api/auth/session`, `Origin` 검사, CORS 없음). `X-Forwarded-For` 마지막 값
- 8절: 0009까지, 마이그레이션 → `db_roles.sql` → 첫 팀장 계정(제안) 순서, `scripts/`는 이미지에 없음
- 2절: ARM 점검 결과(아래 9번), 7절: 생성 최대 시간 120초(업체 2곳), 9절: AD-2 구현 반영

## 7. 배포 환경에서 스크립트 돌리는 방법 (B-11, 정해야 함)

backend 이미지에는 `app/`·`alembic.ini`·`migrations/`만 들어갑니다. `scripts/`(`db_roles.sql`, `admin_sql_log`, `purge_pii`, `set_password`, `seed` 등)는 없습니다. 배포 DB에서 필요한 것은 `db_roles.sql`(처음 1회, 테이블이 늘 때), `purge_pii`(주기), `admin_sql_log`·`set_password`(가끔)입니다.

| 안 | 방법 | 좋은 점 | 걱정 |
|---|---|---|---|
| A. 이미지에 `scripts/` 포함 | Dockerfile에 `COPY scripts ./scripts` 한 줄. 마이그레이션 Job과 같은 방식으로 Job·CronJob 실행 | 클러스터 안에서 RDS에 바로 닿음. `purge_pii`를 CronJob으로 | 서버 Pod에도 관리 스크립트가 들어감(소유자 계정 비밀값은 Job에만 주면 서버 Pod에서는 못 씀). 이미지 크기는 몇 KB |
| B. 관리용 이미지를 따로 | 같은 Dockerfile에 대상(`--target admin`)을 하나 더 두고 `scripts/`를 그 이미지에만 넣음 | 서버 이미지는 지금 그대로 | 이미지가 2개, 빌드 워크플로 수정 |
| C. 운영자 PC에서 터널 | SSM 포트 포워딩·배스천으로 RDS에 붙어 로컬 `backend/`에서 실행(`--allow-remote`) | 이미지·클러스터 변경 없음 | 사람이 매번 해야 함. 주기 실행(`purge_pii`)에 안 맞음. 터널 권한 관리 |

- 제 의견은 A + 소유자 계정 비밀값은 Job·CronJob에만 넣기입니다. 다만 Dockerfile 변경이라 인프라 담당 리뷰가 필요하고, 결정 전까지 Dockerfile은 바꾸지 않았습니다.
- 스크립트는 DB 주소가 로컬이 아니면 `--allow-remote` 없이는 멈춥니다. Job 명령에 이 옵션을 명시해야 합니다.

## 8. 질문: Ingress에서 요청 횟수 제한을 할 수 있는지

- 지금 로그인·가입·생성 횟수 제한은 앱이 **파드 메모리**에서 셉니다. 파드가 2개면 제한이 사실상 2배가 되고, 파드가 재시작되면 초기화됩니다.
- Ingress Controller에서 IP별 제한(예: ingress-nginx의 `limit-rps`·`limit-connections` 어노테이션, 또는 쓰는 컨트롤러의 같은 기능)을 `/api/auth/login`, `/api/auth/signup`, `/api/auth/password/forgot`에 걸 수 있는지 알려 주십시오. 된다면 앱 제한은 그대로 두고(이중) 앞단 제한을 더하는 쪽을 생각하고 있습니다.
- 앞단 제한을 걸 때도 앱이 보는 IP(`X-Forwarded-For`의 마지막 값)가 실제 접속 주소여야 합니다.

## 9. CI 변경과 Docker 점검 (2026-12-03)

- `backend-ci.yml`: PostgreSQL 18 서비스 컨테이너를 붙여 **DB 시험까지 CI에서 돕니다**(전에는 DB 시험이 모두 건너뛰어짐). 주소는 `localhost`라 시험의 '로컬 DB만' 안전장치를 통과합니다. 비밀번호는 일회용 컨테이너 전용 값이고 `JWT_SECRET`은 실행할 때마다 만듭니다. 시험이 `data/`·`.env.example`을 읽으므로 이 두 경로가 바뀌어도 돌게 했습니다.
- `frontend-ci.yml`: `npm test`(화면 시험 5개)를 빌드 전에 돌립니다. 워크플로 파일을 바꾸면 main push에서도 돕니다.
- 이미지 빌드·업로드 워크플로는 아직 없습니다(인프라 담당 작업). 로컬에 docker가 없어 이미지는 빌드해 보지 않았습니다.
- Dockerfile 점검(빌드 없이): 지금 의존성·0009·템플릿 경로와 맞아 고칠 것이 없었습니다. `requirements.txt`는 모두 aarch64 휠이 있고, `package-lock.json`에 esbuild·rollup의 linux-arm64-musl이 들어 있습니다. GitHub 기본 실행기는 x86이라 arm64 이미지는 buildx(QEMU) 또는 ARM 실행기가 필요합니다.
