# CS처리 위클리 (존배 CS 주간리포트)

쇼핑몰 CS팀이 상담기록 파일(CSV·엑셀)을 올리면 AI가 요약·분석해 주간리포트를 만들고,
판정 사유가 없고 위험도가 기준 미만이면 자동 게시, 그 밖은 CS팀장이 승인한 뒤 게시하고 수신자에게 링크 메일을 보내는 서비스입니다. (2026-12-15 현재 동작에 맞춤)

3차 합반 프로젝트 · 팀 존배 (2026-11-24 ~ 2026-12-28)

| 이름 | 직군 | 폴더 |
|---|---|---|
| 팀장 | 풀스택(팀장) · 프론트엔드 | `frontend/`, `docs/` |
| 백엔드 담당 | 풀스택 · 백엔드 | `backend/`, `data/` |
| 인프라 담당 | 인프라 | 별도 인프라 저장소 |
| 보안 담당 | 보안 | `security/` |

## 처음 시작하는 팀원

1. `CLAUDE.md`(공통 규칙)와 내 폴더의 `CLAUDE.md`를 읽습니다.
2. `docs/CONTRIBUTING.md`의 순서대로 저장소를 내려받고 브랜치를 만듭니다.
3. 작업 → PR → CI 통과 → 본인 머지 → 시트 「주차별 업무」 갱신.

## 폴더 구조

```
.
├── CLAUDE.md               공통 규칙 (약속값, 금지 사항, Git 규칙)
├── .env.example            환경 변수 키 목록 (값은 각자 .env에, 커밋 금지)
├── .github/                PR·이슈 템플릿, CODEOWNERS, CI 워크플로
├── docs/                   협업 가이드, 약속값(contract.md), 구현 기준(prd.md)
├── data/                   가상 상담 데이터 (시연 표본 W45~W48, 2026년 주별 파일, 정답 파일)
├── backend/                FastAPI 백엔드 (백엔드 담당)
├── frontend/               React + Vite 프론트엔드 (팀장)
└── security/               위협 모델·공격 시나리오·리포트 (보안 담당)
```

이미지 빌드는 이 저장소의 GitHub Actions(인프라 담당 작성)가, 배포 설정(Kubernetes·모니터링)은 인프라 담당이 관리하는 **별도 인프라 저장소**가 맡습니다. 둘 사이의 약속값은 `docs/contract.md`에 있습니다.

## 로컬 실행

필요한 것: Python 3.11, Node 24, PostgreSQL(로컬). 구현 기준 문서는 `docs/prd.md`입니다.

### 1) DB 준비 (처음 한 번)

DB 계정은 2개를 씁니다. 소유자 계정은 마이그레이션·시드에만, 앱 계정 `cs_app`(SELECT·INSERT·UPDATE만)은 서버 실행에 씁니다.

```bash
createdb cs_weekly            # 개발 DB
createdb cs_weekly_test       # pytest 전용 DB (시험할 때마다 비워집니다)
```

빈 DB를 처음 만드는 순서(2026-12-03 임시 DB로 확인, 마이그레이션 0001~0009):

```bash
cd backend
alembic upgrade head                                              # 1) 테이블 (소유자 계정)
python -m scripts.apply_roles --password-env CS_APP_PASSWORD     # 2) 앱 계정 cs_app 권한 (psql 없이. 처음이면 --password-env로 비밀번호)
python -m scripts.seed                                            # 3) 시드 계정 6개·수신자 3개
python -m scripts.load_samples                                    # 4) 가상 상담 데이터 (아직 오지 않은 주는 넣지 않음)
python -m scripts.backfill_reports --approve --mock-only          # 5) (선택) 지난 주 보고서 만들기
```

안전장치: pytest와 `seed`·`load_samples`·`backfill_reports`·`purge_pii`·`admin_sql_log`는 DB 주소가 로컬(localhost)이 아니면 실행되지 않습니다.
로컬이 아닌 DB(배포 DB 등)에서 꼭 돌려야 하면 대상 DB를 확인한 뒤 스크립트에 `--allow-remote`를 붙입니다(pytest는 로컬에서만 돌립니다).
개발·시험은 로컬 PostgreSQL에서 합니다. 배포 DB는 온프레미스 PostgreSQL 18이고 Tailscale 사설망과 TLS로 클러스터에서만 접속합니다(2026-12-07 결정, `docs/prd.md` 11장).

### 2) 환경 변수

```bash
cp .env.example .env          # 값 채우기 (커밋 금지)
```

| 변수 | 로컬 값 |
|---|---|
| `DATABASE_URL` | `postgresql+psycopg://cs_app:<비밀번호>@localhost:5432/cs_weekly` (앱 계정) |
| `MIGRATION_DATABASE_URL` | `postgresql+psycopg://<소유자>@localhost:5432/cs_weekly` |
| `TEST_DATABASE_URL`, `TEST_MIGRATION_DATABASE_URL` | 위와 같되 DB 이름만 `cs_weekly_test` |
| `JWT_SECRET` | `python -c "import secrets; print(secrets.token_hex(32))"` 결과 |
| `SEED_PASSWORD` | 시드 계정 6개의 공통 비밀번호(10자 이상, 영문·숫자·특수문자 중 2종류 이상) |
| `LLM_PROVIDER_ORDER` | 기본 `claude,gemini`(Groq는 2026-12-03 제외). 키가 없으면 `mock` (정해진 문장을 돌려주는 가짜 업체) |
| `MAIL_PROVIDER` | `console` (메일을 보내지 않고 건수만 기록) |

나머지 변수의 뜻과 기본값은 `.env.example`과 `docs/prd.md` 3장, 배포 약속값은 `docs/contract.md` 4절을 봅니다.

### 3) 백엔드 (터미널 1)

```bash
cd backend
python3.11 -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt
alembic upgrade head                                      # 테이블 10개 (소유자 계정으로 실행됨)
CS_APP_PASSWORD=<앱 계정 비밀번호> python -m scripts.apply_roles --password-env CS_APP_PASSWORD   # 앱 계정 권한·비밀번호(처음 한 번, 값은 출력 안 함)
python -m scripts.seed                                    # 계정 6개 + 수신자 3개
python -m scripts.load_samples                            # 가상 상담 데이터(지난 주까지) 넣기
python -m scripts.backfill_reports --approve              # (선택) 지난 주 보고서를 한꺼번에 만들기. 메일은 보내지 않음
uvicorn app.main:app --reload --port 8000
```

- Swagger: http://localhost:8000/docs
- 상태 확인: `/health`(프로세스만), `/health/ready`(DB 연결 포함), 지표: `/metrics`

### 4) 프론트엔드 (터미널 2)

```bash
cd frontend
npm install
npm run dev                 # http://localhost:5173 (/api는 8000으로 프록시)
npm run build               # 배포용 빌드 확인
```

### 5) 로그인

시드 계정은 모두 `SEED_PASSWORD`를 씁니다. 처음 쓰는 방법은 로그인 뒤 왼쪽 사이드바(휴대폰은 [메뉴])의 "사용 방법"에 있습니다.
휴대폰에서 수신자가 로그인하면 열람 화면(`/view`)이 먼저 열립니다. PC는 CS보고게시판입니다.
게시판은 기본으로 최근 3개월만 보이고 '이전 달 더 보기'로 더 엽니다. `LLM_PROVIDER_ORDER=mock`으로 만든 보고서에는 '시험용 문장' 표시가 붙습니다.

| 이메일 | 역할 |
|---|---|
| `uploader1@example.com`, `uploader2@example.com` | 작성자 |
| `reviewer@example.com` | 검토자(팀장) |
| `recipient.cs@example.com` / `recipient.ops@example.com` / `recipient.exec@example.com` | 수신자(CS팀 / 상품·물류 / 경영진) |

### 6) Google 로그인 (선택)

1. Google Cloud 콘솔 → API 및 서비스 → 사용자 인증 정보 → OAuth 클라이언트 ID(웹 애플리케이션)를 만듭니다.
2. "승인된 리디렉션 URI"에 `{APP_BASE_URL}/api/auth/google/callback`을 넣습니다. 로컬은 `http://localhost:5173/api/auth/google/callback`.
3. `.env`에 `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`을 넣고 백엔드를 다시 시작합니다. 특정 도메인만 받으려면 `GOOGLE_ALLOWED_DOMAINS=example.com`.

둘 다 비어 있으면 기능이 꺼지고 로그인 화면에 버튼이 보이지 않습니다. Google로 처음 들어온 계정도 팀장의 열람 승인을 거칩니다.

## 테스트

```bash
cd backend
pytest                      # 시험 DB(TEST_*)에서만 실행. LLM·메일은 가짜로 바뀌어 외부로 나가지 않습니다
ruff check app scripts tests migrations
cd ../frontend
npm test                    # 화면 쪽 시험(돌아갈 주소, 앱 시작 화면). Node 내장 시험 도구
npm run build
```

- V-1(집계·비교 숫자가 정답 파일과 일치): `tests/test_aggregator.py` — 2026년 52주
- 판정 기대값(R2·R3·트랙): `tests/test_review_rules.py`
- `docs/prd.md` 12.2 수동 확인 10개 가운데 7개를 API로 따라가는 시험: `tests/test_scenarios.py`
- 시험 기록(날짜·커밋별 결과, 아직 확인하지 않은 것): `docs/prd.md` 12.4
- 12.2 수동 확인 10개는 2026-12-03에 시연용 DB(`cs_weekly_demo`)에서 1280px·375px로 모두 확인했습니다. 시연용 DB 만드는 순서는 `docs/prd.md` 11장
- 인프라·보안 담당에게 전하는 메모: `docs/memo-infra.md`, `docs/memo-security.md`

## 가상 데이터

`data/README.md`를 봅니다. 다시 만들기: `cd backend && python -m scripts.generate_consults [--year]`
접수일시가 현재보다 미래인 상담은 올릴 수 없습니다(미리 만들어 둔 주는 그 주가 지난 뒤에 넣습니다).

## 환경 변수

이름, 비밀값 여부, 예시는 `docs/contract.md` 4절을 봅니다. 값은 `.env`(개발)와 Kubernetes Secret(배포)에만 넣고 커밋하지 않습니다.

## DB 마이그레이션

```bash
cd backend
alembic upgrade head                    # MIGRATION_DATABASE_URL(없으면 DATABASE_URL)에 연결된 DB에 적용
alembic revision --autogenerate -m "설명"  # 모델을 바꾼 뒤 새 마이그레이션 만들기
```

테이블을 새로 만드는 마이그레이션을 추가하면 `backend/scripts/db_roles.sql`의 목록에도 넣고 다시 실행합니다.

## 소유자 계정 스크립트 (개인정보 정리, DB 직접 수정 기록)

```bash
cd backend
# 보관 기간이 지난 상담 행의 개인정보 정리. 기본은 대상 건수만 보여 줍니다
.venv/bin/python -m scripts.purge_pii --days 365
.venv/bin/python -m scripts.purge_pii --days 365 --apply     # 실제로 정리(되돌릴 수 없습니다. 먼저 pg_dump로 백업)
# DB를 직접 고쳤을 때 보안 기록에 한 줄 남기기(무엇을, 몇 건)
.venv/bin/python -m scripts.admin_sql_log --what "시험 이슈 삭제" --table issues --rows 2
```

- 둘 다 `MIGRATION_DATABASE_URL`(소유자 계정)로 접속합니다. 보관 기간 기본값은 `PII_RETENTION_DAYS`(0이면 정리하지 않음)입니다.
- 정리는 문의내용·처리내용 속 개인정보를 가린 뒤 고객명·전화번호·이메일·주소·주문번호를 비우고 `pii_purged_at`을 기록합니다. 같은 기간이 지난 보안 기록의 접속 IP도 비웁니다.
- 마이그레이션·정리 전 백업은 저장소 밖(`~/cs-weekly-backups/`)에 둡니다. 덤프 파일은 커밋하지 않습니다.

## 비상 복구: 팀장이 아무도 로그인할 수 없을 때

평소에는 로그인 화면의 "비밀번호를 잊으셨나요?"로 메일을 받아 비밀번호를 다시 정합니다.
팀장(검토자) 전원이 비밀번호를 잊었거나 인증 코드 메일을 받을 수 없으면, DB 소유자 계정에 접속할 수 있는 관리자가 아래 스크립트로 복구합니다.

```bash
cd backend
# 비밀번호만 다시 정하기 (화면에 보이지 않게 두 번 입력받음)
.venv/bin/python -m scripts.set_password --account reviewer@example.com
# 인증 코드를 받을 수 있는 주소로 옮기면서 비밀번호도 다시 정하기
.venv/bin/python -m scripts.set_password --account old@example.com --email new@example.com
```

- `MIGRATION_DATABASE_URL`(소유자 계정)로 접속합니다. 앱 계정으로는 실행하지 않습니다.
- 바꾸면 그 계정의 로그인 잠금이 풀리고 이전 토큰이 모두 무효가 됩니다. `security_events`에 `password_reset_admin`으로 남습니다.
- 메일 발송 자체가 막혀 인증 코드를 받을 수 없으면 `.env`의 `MFA_REVIEWER_ENABLED=false`로 잠시 끄고 서버를 다시 시작한 뒤, 복구가 끝나면 다시 켭니다.

