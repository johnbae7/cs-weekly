# CS 위클리 풀스택 구현 PRD (팀장안)

- 작성: 2026-11-30 팀장(존배)
- 기준 문서: 구글 시트 「CS 위클리 요구사항 정의서·API·SDD·PRD (존배)」 2026-11-30 14시 이후 상태
- 용도: 팀장이 로컬(`/Users/gimseon/Desktop/cs-weekly`)에서 백엔드와 프론트엔드를 모두 구현하고 시험할 때 쓰는 기준
- 이 문서와 시트가 다르면 시트가 기준이다. 번호(REQ, S, T, API, Q, 협의)는 시트와 같다.
- `제안`은 시트에 없어서 이 문서에서 정한 값이다. `잠정`은 인프라·보안이 확정하기 전 값이다.

---

## 0. 작업 규칙

| 규칙 | 내용 |
|---|---|
| 원격 저장소 | 팀 저장소 반영은 PR로만 하고, 인프라 담당 검토 후 머지한다. main 직접 push와 강제 push는 하지 않는다. 작업 전 최신 main을 받고, 로컬 시험을 통과한 뒤 PR을 올린다(2026-12-03 팀장 결정, 부록 C) |
| 진행 방식 | 팀장과 백엔드 담당이 각자 로컬에서 백엔드·프론트엔드를 모두 만들고 각자 시험까지 마친다. 더 적절한 쪽을 GitHub에 올린다 |
| 잠정값 | 인프라·보안과 겹치는 기준은 코드에 직접 쓰지 않고 설정(환경 변수, 규칙 파일)에서 읽는다(3장) |
| 비밀값 | `.env`에만 둔다. 코드·로그·테스트 출력에 넣지 않는다. `.env`는 커밋 대상이 아니다 |
| 데이터 | 가상 데이터만 쓴다. 메일은 테스트 주소로만 보낸다 |
| 범위 | 14장 '범위 제외'는 만들지 않는다. 인프라(Kubernetes·Terraform·Grafana)와 보안 검증 문서는 이 문서 범위가 아니다 |

---

## 1. 서비스 요약

쇼핑몰 CS팀이 상담기록 파일(CSV·엑셀)을 올리면, 서버가 숫자를 집계하고 AI가 요약 문장을 써서 주간 보고서를 만든다.
검토가 필요한 보고서는 CS팀장이 승인한 뒤 게시하고(1트랙), 수치 조건을 모두 충족한 보고서는 승인 없이 게시한다(2트랙).
게시하면 수신자에게 링크 메일이 가고, 수신자는 로그인해서 읽는다. 읽음이 기록되고, 판정된 이슈는 담당 부서가 조치 내용을 입력한다.

| 항목 | 값 |
|---|---|
| 서비스 표시 이름 | CS처리 위클리 (화면·브라우저 제목·메일 발신자 이름. 저장소·문서 이름은 CS 위클리 그대로) |
| 보고서 | 1종, 8개 절 |
| 역할 | 3개: 작성자 `uploader`, 검토자 `reviewer`, 수신자 `recipient` |
| 수신 그룹 | 3개: `cs`(CS팀), `ops`(상품·물류), `exec`(경영진) |
| 계정 상태 | 6개 |
| 보고서 상태 | 8개 |
| 이슈 상태 | 3개 |
| 화면 | 7개 + 추가 화면 4종(9장: 승인 대기 안내, 비밀번호 찾기·재설정, 주간·월간 비교 분석, 사용 방법), PC·휴대폰 겸용, 공통 사이드바 |
| API | 28개 + 시트 밖 추가 15개(8.7) |
| 테이블 | 10개(시트 9개 + 이슈 이력 `issue_history`, 0007) |

---

## 2. 기술 스택과 폴더

| 구분 | 기술 |
|---|---|
| 백엔드 | Python 3.11(uv로 설치), FastAPI, SQLAlchemy 2, Alembic, psycopg 3, pandas·openpyxl, Jinja2, PyJWT, bcrypt, httpx, anthropic SDK, prometheus-client, pytest, ruff |
| 프론트엔드 | React, Vite, zustand(로그인 정보만), Recharts, fetch |
| DB | PostgreSQL. 개발·시험은 각자 로컬 PostgreSQL(공용 Supabase는 쓰지 않았다), 배포는 온프레미스 PostgreSQL 18(Tailscale 사설망 + TLS, 2026-12-07 결정. 11장·13장) |
| LLM | Claude → Gemini 순서로 실패 전환(2026-12-03 Groq 제외: 설정에서만 뺐고 호출 코드는 남겼다. `LLM_PROVIDER_ORDER`에 groq를 넣으면 다시 쓴다) |
| 메일 | Gmail SMTP(smtplib) |

```
backend/app/
  main.py
  core/        config.py, database.py, security.py, permissions.py, metrics.py, errors.py,
               password_policy.py(비밀번호 규칙), rate_limit.py(요청 횟수 제한)
  routers/     auth, admin_users, uploads, reports, deliveries(전달·열람·재알림), recipients, issues, trends,
               period_compare(주간·월간 비교 분석), health
  services/    upload_parser, uploads, aggregator, compare, guardrails, prompting, llm_client, generation,
               review_rules, risk_score(위험도 수식, 7.3.1), review, report_builder, reports, delivery, mailer, reads, recipients, issues, trends,
               period_compare, accounts, mfa(검토자 2단계 인증), google_oauth, security_log
  models/      테이블 10개(issue_history는 0007)
  schemas/     요청·응답 형식(Pydantic)
  templates/   보고서 HTML, 메일 HTML(Jinja2)
backend/migrations/   Alembic (0001 테이블 9개 ~ 0007 issue_history)
backend/scripts/      seed.py, generate_consults.py, load_samples.py, backfill_reports.py, db_roles.sql(앱 DB 계정 권한),
                      set_password.py(비상 복구), experiment_risk_score*.py(위험도 실험, 서비스에서 쓰지 않음)
backend/tests/
frontend/src/
  pages/       Login, Signup, Pending, PasswordReset(찾기·재설정), Board, UploadCreate, ReportDetail, Issues,
               AdminUsers, Compare(주간·월간 비교 분석), Help(사용 방법), OAuthCallback, View(휴대폰 열람 화면 /view)
  components/  Layout, AuthShell, Brand, Dialog, Empty, ReportView, ReviewPanel, StatusBadge, DeliveryTable, ReadStatus,
               ChartPanel, GoogleButton
  store/       authStore.js
  api/         client.js(돌아갈 주소 safeNext 포함), client.test.js(npm test)
  hooks/       useIsMobile.js(휴대폰 폭 760px 판단)
  constants/   status.js, password.js
frontend/public/      favicon.svg, manifest.webmanifest, sw.js, icons/ (PWA)
frontend/nginx.conf   보안 헤더·캐시 규칙
```

위 구성은 2026-12-01 로컬 상태다. 저장소 골격(API 16개·테이블 6개·화면 4개)에서 늘어난 경위는 부록 C에 있다.

---

## 3. 설정값 (잠정값은 모두 여기서 읽는다)

`core/config.py` 한 곳에서 읽는다. `.env.example`에는 이름만 적는다.

| 변수 | 기본값 | 설명 | 상태 |
|---|---|---|---|
| `DATABASE_URL` | (없음) | 앱 계정(`cs_app`) 연결 문자열(개발: 로컬 `cs_weekly`, 배포: 온프레미스 PostgreSQL 18, 끝에 `?sslmode=require`). 권한은 업무 테이블 SELECT·INSERT·UPDATE, `issue_history`는 SELECT·INSERT만, `security_events`는 INSERT만(`scripts/db_roles.sql`). 서버 실행에 쓴다. 연결 시간 제한 3초 | 확정 |
| `MIGRATION_DATABASE_URL` | (없음) | 소유자 계정 연결 문자열. 마이그레이션·시드·비상 복구에만 쓴다. 비면 `DATABASE_URL` | 제안 |
| `TEST_DATABASE_URL` `TEST_MIGRATION_DATABASE_URL` | (없음) | pytest 전용 DB의 앱 계정·소유자 계정. 비면 DB가 필요한 시험을 건너뛴다 | 제안 |
| `JWT_SECRET` | (없음) | 토큰 서명 키. 로그인 유지 쿠키(`cs_session`) 서명에도 쓴다. 바꾸면 접근 토큰과 쿠키가 모두 무효가 된다. 비어 있거나 `changeme`이면 시작하지 않는다. 쿠키용 키를 따로 둘지(`SESSION_SECRET`)는 협의(13장) | 확정 |
| `SESSION_SECRET` | (없음) | 로그인 유지 쿠키(`cs_session`) 서명 키(협의 38, 2026-12-03 구현). 비어 있으면 `JWT_SECRET`을 쓴다. 따로 두면 이 값만 바꿔 세션 쿠키를 한꺼번에 무효로 할 수 있다(접근 토큰은 그대로) | 제안 |
| `JWT_EXPIRE_MINUTES` | 480 | 토큰 유효 시간 | 잠정(협의 5) |
| `PASSWORD_MIN_LENGTH` | 10 | 비밀번호 최소 길이. 나머지 규칙은 `core/password_policy.py` | 잠정(협의 16) |
| `LOGIN_MAX_FAILURES` `LOGIN_LOCK_MINUTES` | 5, 15 | 연속 실패 시 계정 잠금 횟수·시간. 0이면 잠그지 않는다 | 잠정(협의 35) |
| `RATE_LIMIT_LOGIN_PER_MINUTE` `RATE_LIMIT_SIGNUP_PER_HOUR` | 30, 5 | 같은 IP의 로그인·가입 횟수 제한(429). 0이면 끈다. Pod마다 따로 센다 | 잠정(T-05, 위치 미정) |
| `API_PREFIX` | `/api` | 업무 API 경로 접두사. 라우터 한 곳에서만 붙인다 | 잠정(협의 1) |
| `LLM_PROVIDER_ORDER` | `claude,gemini` | 실패 전환 순서. Groq는 2026-12-03 제외(400행에서 무료 한도 초과로 실패, 데이터 미보관 설정 없음). `GROQ_MODEL`·`GROQ_API_KEY`는 '사용 안 함' | 확정(12/3) |
| `CLAUDE_MODEL` `GEMINI_MODEL` `GROQ_MODEL` | (없음) | 업체별 모델 이름. 비어 있는 업체는 건너뛴다. 로컬 `.env`: `claude-sonnet-5-5`, `gemini-3.1-flash-lite`, `openai/gpt-oss-20b` | 미확정 Q-5 |
| `ANTHROPIC_API_KEY` `GEMINI_API_KEY` `GROQ_API_KEY` | (없음) | 키가 비어 있는 업체는 건너뛴다 | 확정 |
| `LLM_TIMEOUT` | 60 | LLM 호출 시간 제한(초) | 확정 |
| `LLM_MAX_ROWS` | 400 | LLM에 보내는 상담 행 수 상한. 넘으면 접수 순서대로 고르게 뽑는다 | 제안 |
| `MAIL_PROVIDER` | `smtp` | `smtp` 또는 `console`(메일을 보내지 않고 로그에 수신자 수만 남김, 로컬용) | `console`은 제안 |
| `MAIL_AUTH_PROVIDER` | (비어 있음) | 인증 메일(검토자 2단계 인증 코드·비밀번호 재설정 링크)만 따로 정하는 방식(`smtp`·`console`). 비면 `MAIL_PROVIDER`를 따른다(배포는 비워 둠). 보고서·알림 메일은 늘 `MAIL_PROVIDER` | 2026-12-03 추가(개발 서버에서 인증 코드만 실제로 받기 위해) |
| `MAIL_FROM` `SMTP_USER` `SMTP_PASSWORD` | (없음) | Gmail 발신 주소·계정·앱 비밀번호. `MAIL_FROM`은 `SMTP_USER`와 같은 주소 | 확정 |
| `APP_BASE_URL` | `http://localhost:5173` | 메일 속 링크 주소(수신자 링크 메일·다시 알림은 `/view/{id}`, 팀장·작성자 메일은 `/reports/{id}`, 비밀번호 재설정) | 미확정 Q-9 → 결정: 배포는 `https://cs.1pk.kr`(2026-12-10 https 전환) |
| `MAIL_ALLOWED_DOMAINS` | (없음) | 수신자 목록에 넣을 수 있는 이메일 도메인(쉼표 구분). 비면 제한 없음 | 제안(T-21) |
| `NOTIFY_REQUESTER_ENABLED` | `true` | 작성자에게 게시·반려·생성 실패 알림 메일 | 제안 |
| `UPLOAD_MAX_BYTES` | 5242880 | 업로드 크기 제한(5MB) | 잠정 |
| `UPLOAD_MAX_ROWS` | 5000 | 업로드 행 수 제한 | 잠정 |
| `GENERATION_MAX_SECONDS` | 300 | 이 시간을 넘긴 `GENERATING`을 실패 처리 | 잠정(협의 22) |
| `GENERATION_SWEEP_SECONDS` | 60 | 끊긴 보고서 정리 주기 | 제안 |
| `GENERATION_MAX_CONCURRENT_PER_USER` `GENERATION_MAX_PER_HOUR` | 2, 20 | 작성자 한 명의 동시 생성 수·시간당 생성 요청(429) | 제안(T-20, T-35) |
| `REMIND_MIN_INTERVAL_SECONDS` | 600 | 같은 보고서의 재알림 최소 간격(429) | 제안(T-23) |
| `R2_MIN_COUNT` | 5 | R2 기준(같은 상품 불량 건수) | 미확정 Q-6 |
| `R3_INCREASE_RATE` | 30 | R3 기준(증가율 %) | 미확정 Q-6 |
| `R3_MIN_COUNT` | 10 | R3 기준(증가 건수) | 미확정 Q-6 |
| `RISK_SCORE_THRESHOLD` | 80 | 이 값 이상이면 1트랙. 7.3.1 코드 수식 위험도의 기준값(2026-12-01 70→80) | 잠정 Q-15 |
| `AUTO_PUBLISH_ENABLED` | `true` | 끄면 모든 보고서가 1트랙 | 미확정 Q-16 |
| `SHOW_PII_IN_RAW_ROWS` | `false` | 원본 행 조회(API-03)에서 개인정보를 그대로 보여 줄지. false면 고객명·전화번호·이메일·주소·주문번호를 가리고, 문의내용·처리내용 속 전화·카드·주민·계좌·API 키·이메일 형태도 AI에 보낼 때와 같은 정규식으로 가린다. 상담원 이름은 그대로(2026-12-02 기본값 true→false) | 잠정(보안 담당 협의) |
| `PII_RETENTION_DAYS` | `0` | 상담 원본 개인정보 보관 기간(일). 0이면 정리하지 않는다. `scripts/purge_pii.py`가 이 기간이 지난 행을 정리한다(11장) | 배포 30일(접수일 기준, 2026-12-07 확정), 코드 기본값 0 |
| `ISSUE_DEPARTMENT_DEFAULT` `ISSUE_DEPARTMENT_OVERRIDES` | `ops`, (없음) | 이슈 담당 부서 기본값과 '상품 또는 문의유형:부서' 예외(예: `결제:cs`) | 제안 |
| `MFA_REVIEWER_ENABLED` `MFA_CODE_MINUTES` `MFA_MAX_ATTEMPTS` | `true`, 5, 5 | 검토자 2단계 인증(메일 코드), 코드 유효 시간, 입력 허용 횟수 | 제안(T-07) |
| `PASSWORD_RESET_MINUTES` | 30 | 비밀번호 재설정 링크 유효 시간(1회용) | 제안 |
| `API_DOCS_ENABLED` | `true` | Swagger(`/docs`, `/redoc`, `/openapi.json`) 열기. 운영은 `false` | 제안(T-27) |
| `GOOGLE_CLIENT_ID` `GOOGLE_CLIENT_SECRET` `GOOGLE_ALLOWED_DOMAINS` | (없음) | Google 로그인. 앞의 둘이 비면 기능이 꺼진다(지금 꺼져 있음) | 제안 |
| `SEED_PASSWORD` | (없음) | `seed.py` 시험 계정 6개의 공통 비밀번호(로컬·개발 전용) | 제안 |

코드에 직접 쓰지 않는 것: 도메인, 포트, 위 기준값, 개인정보·인젝션 정규식(`services/guardrails.py`의 규칙 목록 한 곳에만 둔다), 지표 이름(`core/metrics.py` 한 곳).

---

## 4. 계정·권한

### 4.1 계정 상태 6개

| 상태 | 뜻 | 로그인 | 게시 페이지 | 다음 상태 |
|---|---|---|---|---|
| `PENDING` | 가입 직후(열람 승인 대기) | 가능 | 불가 | `ACTIVE`, `REJECTED` |
| `ACTIVE` | 팀장이 열람 승인(역할·그룹 지정) | 가능 | 가능 | `DISABLED`, `SUSPENDED`, `DELETED` |
| `REJECTED` | 열람 승인 거절 | 가능 | 불가 | 끝 |
| `DISABLED` | 열람 비활성화 | 가능 | 불가 | `ACTIVE`, `DELETED` |
| `SUSPENDED` | 중지 | 불가 | 불가 | `ACTIVE`, `DELETED` |
| `DELETED` | 본인 탈퇴 또는 팀장의 퇴사자 계정 삭제. 복구 불가 | 불가 | 불가 | 끝 |

### 4.2 권한 검사 순서 (보호 대상 API 공통, `core/permissions.py` 함수 1개)

| 순서 | 검사 | 실패 응답 |
|---|---|---|
| 1 | JWT 확인 | 401 |
| 2 | 계정 상태와 토큰 버전을 요청마다 DB에서 확인. `SUSPENDED`·`DELETED`이거나, 로그아웃·비밀번호 변경·중지·삭제 전에 받은 토큰이면 거부 | 401 |
| 3 | 열람 승인 여부. `ACTIVE`가 아니면 거부 | 403 |
| 4 | 역할 | 403 |
| 5 | 소유(작성자는 본인 업로드·보고서만)·수신 그룹(수신자는 자기 그룹만) | 403 |
| 6 | 보고서·이슈·계정 상태가 그 동작을 허용하는지 | 409 |

- 시트는 '계정 상태 → 인증' 순서로 적었다. 계정을 알려면 토큰을 먼저 읽어야 하므로 구현은 위 순서로 한다. 응답은 둘 다 401이라 결과가 같다.
- 역할·수신 그룹은 토큰이 아니라 요청마다 DB에서 읽는다(제안, 협의 37). 승인 전에 받은 토큰에는 역할이 없기 때문이다.
- 거부는 모두 `security_events`에 기록하고 지표 `cs_security_events_total`을 올린다.
- 토큰에는 `sub`(사용자 id), `ver`(토큰 버전), `iat`, `exp`, `typ`만 넣는다. `users.token_version`과 `ver`가 다르면 401이다(T-04).
- 작성자·수신자에게는 없는 자료와 볼 수 없는 자료를 같은 403으로 답한다. 전체를 보는 검토자에게만 404를 준다(T-01, T-32).

### 4.3 보안 통제 4건 (11/30 추가)

| 번호 | 통제 | 적용 위치 |
|---|---|---|
| 1 | `PENDING`·`REJECTED`·`DISABLED` 계정이 부를 수 있는 보호 대상 API는 본인 탈퇴(API-28)와 로그아웃(추가-06)뿐이다. 나머지는 모두 403. 로그아웃은 본인 토큰을 버리는 동작이라 예외로 두었다(보안 담당 확인 필요, T-03) | 권한 검사 3단계 |
| 2 | 링크 메일·재알림 발송 직전에, 같은 이메일의 계정이 `DISABLED`·`SUSPENDED`이면 그 주소를 뺀다. 계정을 삭제·탈퇴 처리할 때는 같은 이메일의 `recipients` 행을 `active=false`로 바꾼다 | mailer의 전달 가드레일, API-21, API-28 |
| 3 | 활성(`ACTIVE`) 검토자가 1명뿐이면 그 계정은 탈퇴·비활성화·중지·삭제할 수 없다. 409 `LAST_REVIEWER`. 팀장이 여럿이어도 본인 계정의 상태와 역할·수신 그룹은 바꿀 수 없다(소속만 됨). 409 `SELF_ACCOUNT`(실수로 권한을 잃거나 훔친 토큰으로 계정을 망가뜨리는 것 방지). 둘 다 해당하면 `LAST_REVIEWER`가 먼저다. 열람 승인 화면은 활성 팀장이 1명이면 대리 팀장 지정 경고를 띄우고, 본인 행의 상태 버튼을 끄고 이유를 적는다 | API-21, API-28, 추가-08 |
| 4 | 탈퇴할 때 현재 비밀번호를 다시 확인한다. 틀리면 400 `PASSWORD_MISMATCH`(401이면 화면이 로그아웃시키므로). 같은 계정에서 10분에 5번 틀리면 429(T-37) | API-28 |

계정 조치(열람 승인·거절, 상태 변경, 역할 변경, 목록에서 지우기, 탈퇴, 비밀번호 변경·재설정)는 누가·대상·전후 상태를 `security_events`에 기록한다.

### 4.4 탈퇴·삭제 처리

- 행을 지우지 않는다(앱 DB 계정에 DELETE 권한이 없다). `status`를 `DELETED`로 바꾸고 `name`을 비운다.
- `email`은 겹치지 않는 값으로 바꾼다(제안: `deleted-{id}`). 같은 이메일로 다시 가입할 수 있다.
- 열람 기록(`report_reads`)과 이슈 조치 기록은 남긴다. 화면에는 '삭제된 사용자'로 표시한다(제안).
- 중지·삭제할 때 토큰 버전을 올려, 복구해도 예전 토큰은 받지 않는다(열람 비활성은 403이라 토큰을 그대로 둔다).
- 삭제된 계정은 사용자 목록 기본 조회에서 빠지고 '삭제' 탭에서만 보인다. 팀장이 '목록에서 지우기'(추가-12)를 하면 `purged_at`을 적고 어느 목록에도 보이지 않는다. 행은 기록이 가리키므로 지우지 않는다. 되살리기는 없다(같은 이메일로 다시 가입).

### 4.5 역할별 할 수 있는 일

| 역할 | 할 수 있는 일 | 할 수 없는 일 |
|---|---|---|
| 작성자 | 업로드, 비교 기준 선택, 보고서 생성, 팀장 검토 요청, 본인 보고서·업로드 조회, 본인 보고서 결과 알림(게시·반려·생성 실패) 메일 수신, 주 비교·월 비교(본인 업로드 기간) | 승인·반려, 전달, 수신자 변경, 열람 승인, 이슈 변경, 타인 업로드·보고서 조회 |
| 검토자 | 열람 승인·거절, 계정 열람 비활성화·중지·삭제, 역할·수신 그룹·소속 변경, 삭제된 계정 목록에서 지우기, 문장 절 수정, 승인·반려, 재전달, 열람 현황·재알림, 모든 이슈 변경, 수신자 관리, 전달 이력 조회, 전체 보고서·업로드 조회 | 승인된 보고서 수정, 숫자 절 수정 |
| 수신자 | 자기 그룹에 게시된 보고서 열람(읽음 기록), 자기 부서 이슈 조치 입력·상태 변경, 이슈·추이 조회, 주 비교·월 비교(자기 그룹에 게시된 기간. 경영진은 승인 후 게시된 기간만). 경영진은 여기에 더해 모든 부서 이슈의 조치 현황과 게시된 모든 주(1·2트랙)의 추이를 읽기만 한다(추이는 집계값만, 2026-12-07) | 원본 상담기록, 게시 전 보고서, 다른 그룹 보고서(경영진은 자동 게시된 2트랙 보고서 본문), 다른 부서 이슈 변경(경영진 포함) |
| 모든 역할 | 로그아웃(발급된 토큰 무효화), 비밀번호 변경(열람 승인된 계정), 비밀번호 찾기(로그인 화면), 사용 방법 화면, 탈퇴 | |

### 4.6 인증 보완 (2026-11-30~12-02 추가, 위협 목록 W1-08 대응)

| 항목 | 내용 | 위협 |
|---|---|---|
| 비밀번호 규칙 | 10자 이상(`PASSWORD_MIN_LENGTH`), 영문·숫자·특수문자 중 2종류 이상, 같은 문자 반복·연속 문자(1234, abcd) 금지, 흔한 비밀번호 금지, 이메일 아이디·이름 포함 금지. `core/password_policy.py` 한 곳 | T-05 |
| 계정 잠금 | 연속 5번 실패하면 15분 잠금. 잠긴 동안의 응답은 다른 실패와 같은 401 | T-05 |
| 요청 횟수 제한 | 같은 IP: 로그인 분당 30회, 가입 시간당 5회, 비밀번호 찾기 시간당 5회(같은 주소로는 시간당 3통). 넘으면 429. IP는 `X-Forwarded-For`의 마지막 값. Pod 메모리에서 센다. 배포에서는 Traefik이 `/api` 전체를 초당 평균 50·순간 50(전체 합계)으로 제한(contract.md 3절) (2026-12-16 현재 동작에 맞춤) | T-05 |
| 이메일 중복 | 가입 때 409 `EMAIL_EXISTS` 유지(계정 열거는 받아들이는 위험) | T-05 |
| 이름 중복 | 같은 이름(띄어쓰기·대소문자 무시, 삭제된 계정 제외)으로는 가입할 수 없다. 409 `NAME_EXISTS`, 소속·구분을 붙이도록 안내 | 제안 |
| 검토자 2단계 인증 | 열람 승인된 검토자가 비밀번호로 로그인하면 계정 이메일로 6자리 코드를 보내고, 5분 안에 맞게 넣어야 토큰을 준다. 코드는 DB에 두지 않고 서명 ticket에 HMAC만 넣는다. ticket당 5번, 1회용. 메일을 못 보내면 503 | T-07 |
| 로그아웃·비밀번호 변경 | 토큰 버전을 올려 이전 토큰을 모두 거부한다. 비밀번호 변경은 현재 비밀번호를 확인하고 새 토큰을 준다 | T-04 |
| 비밀번호 찾기 | 이메일을 넣으면 계정 유무와 상관없이 같은 202. 계정이 있으면 30분짜리 1회용 재설정 링크(`/reset-password#ticket=…`)를 메일로 보낸다. 바꾸면 이전 토큰 무효, 잠금 해제. 중지·삭제 계정과 Google 전용 계정에는 보내지 않는다 | 위협 목록에 없음(보안 담당 검토 요청) |
| 비상 복구 | 팀장 전원이 로그인할 수 없으면 DB 관리자가 `scripts/set_password.py`(소유자 계정)로 비밀번호·이메일을 다시 정한다. 절차는 README. 팀장 교체 순서(2026-12-02 결정): 평소에는 후임 가입 → 지금 팀장이 후임을 '검토자'로 승인 → 후임이 전임 계정을 '중지'(삭제하지 않음: 이름이 남아 과거 기록의 주체가 보인다). 전원이 로그인할 수 없을 때만 ① `set_password.py`로 전임 계정의 이메일·비밀번호를 후임 것으로 바꿔 로그인 ② 열람 승인에서 후임 계정을 '검토자'로 승인 ③ 후임이 로그인해 전임 계정을 '중지'한다(전임 이름으로 남는 기록은 후임 승인 1건). 팀장 권한을 바로 만드는 비상 스크립트는 두지 않는다(권한 상승 도구를 저장소에 두지 않기 위해). 평소 팀장은 2명을 둔다 | 제안 |
| 역할 변경 | 팀장이 열람 승인된 계정의 역할·수신 그룹·소속을 바꾼다(추가-08). 마지막 검토자는 다른 역할로 바꿀 수 없다. 승인 화면은 역할을 기본값 없이 직접 고른다 | T-38 |
| Google 로그인 | 인가 코드 + PKCE, OpenID Connect, 60초 교환권. 구현했지만 설정이 비어 꺼져 있다(비용 문제로 쓰지 않기로 함) | 제안 |
| 새로고침 로그인 유지 | 로그인·인증 코드 확인·비밀번호 변경·Google 교환 때 세션 쿠키 `cs_session`을 심는다: HttpOnly, SameSite=Strict, Path=`/api/auth/session`, `APP_BASE_URL`이 https면 Secure, 만료일(Max-Age·Expires) 없음(브라우저를 닫으면 사라짐). 화면은 처음 열 때 `POST /api/auth/session`(추가-15)으로 접근 토큰을 다시 받고, 접근 토큰은 계속 메모리에만 둔다. 이 주소는 POST만 받고 Origin이 `APP_BASE_URL`의 출처와 다르거나 없으면 403. CORS는 설정하지 않는다(다른 출처 허용 없음). 쿠키는 서버에 저장하지 않는 서명 토큰(사용자 번호·토큰 버전·만료, `JWT_SECRET`으로 서명하고 typ으로 접근 토큰과 구분)이다. 무효화: ① 8시간(`JWT_EXPIRE_MINUTES`) 지나면 서버가 거부(새로고침해도 연장 없음) ② 로그아웃·비밀번호 변경·중지·삭제로 토큰 버전이 오르면 거부 ③ 중지·삭제 계정 거부. 한계: 쿠키 하나만 골라 끊을 수 없어 무효화하면 그 사용자의 모든 기기가 함께 끊긴다(하나씩 끊으려면 쿠키 해시를 서버에 저장하는 방식이 필요). `JWT_SECRET`을 바꾸면 모든 접근 토큰·쿠키가 함께 무효. 미사용 시간 제한은 없다(`SESSION_IDLE_MINUTES` 미정). 같은 도메인 배포가 전제다: 화면과 `/api`가 같은 출처(Ingress 한 주소)여야 쿠키가 실리고 Origin 검사가 맞는다. 서버에 닿지 못해 되살리기가 실패하면(서버 중지·네트워크 끊김·5xx·429) 로그인이 풀린 것이 아니므로 로그인 화면으로 보내지 않는다: 주소를 그대로 둔 채 '서버에 연결할 수 없습니다' 안내를 보여 주고 자동으로(5초부터 두 배씩, 60초까지) 또는 [지금 다시 시도]로 다시 되살린다. 401·403은 이전처럼 로그인 화면으로 간다(2026-12-07, 판정은 `frontend/src/utils/sessionRestore.js`) | T-08(보완), T-04 |

---

## 5. 데이터 모델 (테이블 10개)

공통: 기본키 `id`(bigint identity), 시간은 `timestamptz`(UTC 저장), 값 목록은 `text` + CHECK, JSON은 `jsonb`. 테이블은 Alembic 마이그레이션으로만 만든다.

| 테이블 | 열 | 규칙 |
|---|---|---|
| `users` | id, email, password_hash, name, department, role, recipient_group, status, approved_by, created_at, failed_login_count, locked_until, google_sub, token_version, purged_at, approved_at, last_login_at(0009) | email UNIQUE(소문자 저장). 비밀번호는 bcrypt 해시. role·recipient_group은 승인 전에는 비어 있다. recipient_group은 role이 `recipient`일 때만 필수. status 6개 CHECK. 뒤의 열 5개는 마이그레이션 0002~0005(시트 DB 설계에 없음, 부록 D.3) |
| `uploads` | id, uploader_id, period_start, period_end, week_key, file_name, file_type, encoding, file_size, row_count, overlap_warning, created_at | 기간은 접수일시로 계산. file_type은 `csv`·`xlsx` |
| `consults` | id, consult_id, received_at, week_key, upload_id, channel, customer_name, phone, email, address, order_no, product_name, inquiry_type, content, resolution, status, agent, satisfaction, pii_kinds, pii_purged_at(0009) | UNIQUE(upload_id, consult_id). (upload_id, received_at) 인덱스 |
| `reports` | id, upload_id, compare_upload_id, requested_by, status, track, risk_score, risk_reasons, metrics_json, sections_json, review_reasons, extra_request, llm_provider, approved_by, published_at, rejected_reason, created_at, updated_at, request_review, resubmit_of, edited_by, edited_at, retry_of | status 8개 CHECK. risk_score는 소수 한 자리(NUMERIC(4,1), 0~100 CHECK, 마이그레이션 0006). 0006 전에 만든 보고서의 예전 AI 점수는 다시 계산하지 않았다. track은 `REVIEW`·`AUTO`. extra_request 200자 CHECK. metrics_json은 코드만 쓴다. sections_json은 `PENDING_APPROVAL`일 때만 수정. 상태 전환은 `UPDATE … WHERE status = :expected`로 하고 영향 행이 0이면 409. 생성 입력과 수정 기록(0008): `request_review`(팀장 검토 요청, 기본 false), `resubmit_of`(반려 뒤 다시 작성한 원래 보고서, 서버가 검증한 값만), `edited_by`·`edited_at`(팀장이 문장을 고친 사람·시각), `retry_of`(다시 생성한 실패 보고서, UNIQUE: 한 실패 보고서는 한 번만 다시 생성). 0008 이전 보고서는 비워 둔다(소급 없음) |
| `recipients` | id, recipient_group, name, email, active | email UNIQUE(테스트 주소만). 메일은 이 목록으로만 보낸다. 수신자로 승인하거나 역할·그룹을 바꾸면 같은 이메일의 행을 자동으로 맞춘다(허용 도메인 밖이면 넣지 않음) |
| `deliveries` | id, report_id, recipient_id, email, status, error, sent_at | status는 `SENT`·`FAILED`. error는 잘라서 저장(비밀값이 섞이지 않게) |
| `security_events` | id, user_id, action, target, result, reason, created_at, ip(0009: 접속 IP, 횟수 제한과 같은 규칙. 보관 기간이 지나면 정리 스크립트가 비운다) | 문의 원문·개인정보·토큰·비밀번호를 넣지 않는다. 앱은 insert만 한다 |
| `report_reads` | id, report_id, user_id, first_read_at | UNIQUE(report_id, user_id). 본인 기록만 만든다 |
| `issues` | id, report_id, rule, title, product_or_type, department, status, action_note, action_result, recurrence_of, note, updated_by, updated_at, resolved_at | rule은 `R2`·`R3`. status 3개. department는 `cs`·`ops`·`exec` |
| `issue_history` | id, issue_id, action, note, actor_id, created_at | 이슈 조치 이력(0007). action은 `START`(조치 시작)·`NOTE_EDIT`(조치 내용 수정)·`REWORK`(되돌린 뒤 재조치)·`RESOLVE`(해결)·`RESULT_EDIT`(조치 결과 수정)·`REOPEN`(팀장 되돌림)·`MEMO`(팀장 메모) CHECK. 추가만 한다: 앱 계정은 SELECT·INSERT만(`scripts/db_roles.sql`). 이슈 변경과 같은 트랜잭션에서 기록하고, 변경이 실패하면 이력도 남지 않는다. issues의 칸(조치 내용·결과·메모)은 최신 값 그대로. 0007 전 이슈의 이력은 만들지 않았다. 입력자가 삭제·탈퇴하면 이름은 '삭제된 사용자'로 보이고 역할은 남는다 |

0009(2026-12-03)에서 더한 칸: `users.approved_at`(열람 승인 시각)·`last_login_at`(토큰을 받은 마지막 로그인. 새로고침으로 되살린 것은 세지 않는다), `reports.approved_at`·`rejected_by`·`rejected_at`, `consults.pii_kinds`(업로드 때 그 행에서 발견한 민감정보 종류. NULL이면 검사 전인 예전 업로드, `[]`이면 없음)·`pii_purged_at`(개인정보를 비운 시각), `security_events.ip`. 기존 행은 승인·반려 시각만 보안 기록에서 찾아 채웠고(개발 DB: 승인자가 있는 계정 14개 중 9개, 승인 보고서 8개 전부, 반려 1개), 나머지는 비워 두었다. downgrade 있음.

### 5.1 업로드 파일 15개 열 → `consults`

| 파일 열 | DB 열 | 형식 | 빈 값 | 구분 | LLM 전달 |
|---|---|---|---|---|---|
| 상담ID | consult_id | text | 불가 | | 예(근거 ID) |
| 접수일시 | received_at | timestamptz | 불가 | | 아니오 |
| 채널 | channel | 채팅/전화/게시판/이메일 | 불가 | | 아니오 |
| 고객명 | customer_name | text | 불가 | 개인정보 | 아니오 |
| 전화번호 | phone | text | 불가 | 개인정보 | 아니오 |
| 이메일 | email | text | 불가 | 개인정보 | 아니오 |
| 주소 | address | text | 허용 | 개인정보 | 아니오 |
| 주문번호 | order_no | text | 허용 | 준식별자 | 아니오 |
| 상품명 | product_name | text | 허용 | | 예 |
| 문의유형 | inquiry_type | 배송/교환·반품/환불/상품 문의/결제/기타 | 불가 | | 예 |
| 문의내용 | content | text | 불가 | 인젝션 지점 | 예(마스킹 후) |
| 처리내용 | resolution | text | 허용 | | 예(마스킹 후) |
| 처리상태 | status | 완료/처리중/보류 | 불가 | | 아니오 |
| 상담원 | agent | text | 불가 | 내부 정보 | 아니오 |
| 만족도 | satisfaction | 1~5 | 허용 | | 아니오 |

상품명 열 규칙(2026-12-08, `[T7-4-5]` F-W3-09-02, `[T7-4-6]`에서 고침)

- 줄바꿈·탭은 공백 하나로 바꿔 저장한다(연달아 있으면 한 번만). 앞뒤 공백은 지운다.
- 길이는 바꾼 뒤 200자까지. 넘으면 업로드 전체를 거부한다(API-02 400, 줄 번호·사유 `상품명: 200자를 넘습니다`).
- `<`·`>`는 거부하지 않고 원문대로 저장한다(예: `<특가> 무선 이어폰`). 보고서·메일 HTML은 Jinja2 자동 이스케이프, 화면은 React가 글자로 그리고, AI 입력은 데이터 칸의 JSON에서 `\u003c`·`\u003e`로 바꾼다.
- 문의내용과 같이 지시문 검사·개인정보 가림·R1 판정 대상이다. 보고서 표·집계값·AI 입력에는 가린 이름(`safe_product_name`)만 나가고, SQL은 원문으로 묶어 세므로 R2 건수는 그대로다.
- 원본 행 조회(API-03)는 `SHOW_PII_IN_RAW_ROWS=false`(기본)면 상품명 속 개인정보 형태를 가린다. 보관 기간이 지난 행은 `scripts/purge_pii.py`가 상품명도 가려 저장한다.

---

## 6. 상태 흐름

### 6.1 보고서 상태 8개

| 상태 | 뜻 | 다음 상태 | 화면 표시 |
|---|---|---|---|
| `GENERATING` | 생성 중 | `PENDING_APPROVAL`, `AUTO_APPROVED`, `GENERATION_FAILED` | 생성 중 |
| `GENERATION_FAILED` | LLM 3곳 모두 실패·시간 초과 | 끝. 작성자 본인이 [다시 생성]하면 같은 입력(업로드·비교 기준·추가 요청·팀장 검토 요청·재상신 원본)으로 새 보고서가 만들어진다(API-04 `retry_of`, 한 번만, 두 번째는 409 `ALREADY_RETRIED`) | 생성 실패 |
| `PENDING_APPROVAL` | 1트랙. 게시 전, 팀장 검토 대기(아무에게도 보이지 않고 메일도 나가지 않음). 문장 절 수정 가능 | `APPROVED`, `REJECTED` | 팀장 검토 대기 |
| `APPROVED` | 팀장 승인. 수정 불가. 게시·메일 시작 | `DELIVERED`, `DELIVERY_FAILED` | 게시 처리 중 |
| `AUTO_APPROVED` | 2트랙. 승인 없이 게시하는 상태. 수정 불가 | `DELIVERED`, `DELIVERY_FAILED` | 게시 처리 중 |
| `REJECTED` | 반려(사유 필수) | 끝. 작성자가 같은 주로 다시 작성하면 새 보고서가 만들어진다(늘 1트랙, REQ-P07·API-04 `resubmit_of`). 원래 보고서는 반려로 남는다 | 반려 |
| `DELIVERED` | 게시 완료, 메일 발송 완료 | 끝 | 1트랙 '승인 후 게시', 2트랙 '자동 게시' |
| `DELIVERY_FAILED` | 게시는 유지, 메일 일부 실패 | 재전달 후 `DELIVERED` | '승인 후 게시' 또는 '자동 게시'(메일 일부 실패) |

### 6.2 이슈 상태 3개

| 상태 | 뜻 | 다음 상태 | 화면 표시 |
|---|---|---|---|
| `OPEN` | R2·R3 판정 때 자동 등록 | `IN_PROGRESS` | 조치 필요 |
| `IN_PROGRESS` | 담당 부서가 조치 내용 입력 | `RESOLVED` | 조치 중 |
| `RESOLVED` | 담당 부서가 조치 결과 입력 | `IN_PROGRESS`(검토자만 되돌림) | 해결 |

---

## 7. 보고서 생성

### 7.1 처리 순서

| 순서 | 단계 | 내용 |
|---|---|---|
| 1 | 업로드 | 형식·열 검증 → `consults` 저장. 저장할 때 모든 행의 민감정보(R1: 전화·주민·카드·계좌·API 키 형태, 같은 행의 고객명·주소·주문번호가 본문에 있는지)를 검사해 `pii_kinds`에 기록한다(0009) |
| 2 | 생성 요청 | 202 응답, `GENERATING`으로 새 행 생성, 백그라운드 작업 시작 |
| 3 | 집계 | 대상·비교 기간의 숫자 절을 SQL로 집계. 기간 길이가 다르면 일평균·비율로 비교. 비교 기준이 바로 앞 기간이 아니면 `metrics_json.compare.reference_only=true`(참고용 비교)로 두고 R3 판정·이슈 등록에 쓰지 않는다 |
| 4 | 입력 가드레일 | 개인정보 열 제외, 문의내용·처리내용 정규식 마스킹, 같은 행의 고객명·주소·주문번호가 본문에 그대로 있으면 `[고객정보]`로 가림(R1, T-16), 추가 요청과 문의내용의 인젝션 패턴 검사 |
| 5 | LLM 호출 | 상담 내용은 프롬프트의 구분자 안에 데이터로만 넣는다. 업체당 1회, 시간 초과·오류면 다음 업체. 3곳 모두 실패하면 `GENERATION_FAILED` |
| 6 | 출력 가드레일 | AI 문장에서 개인정보 재검사·마스킹(발견하면 R1과 보안 이벤트). 근거 상담ID가 실제 업로드에 있는지, 문장 속 숫자가 집계값과 같은지 확인 |
| 7 | 판정·트랙 | R1~R4(코드), 위험도 점수 저장, 트랙 결정. R2·R3 판정 사유에 이슈 제목·대상(`title`·`subject`)을 함께 저장한다(이슈는 아직 만들지 않는다) |
| 8 | 승인 | 1트랙: 팀장에게 검토·승인 요청 메일 → 승인 또는 반려(반려하면 작성자에게 사유를 담은 메일). 2트랙: 승인 단계 없음 |
| 9 | 게시·전달 | 전달 가드레일(보고서 상태·허용 목록·계정 상태 확인) → 게시(처음 게시할 때 같은 트랜잭션에서 R2·R3 이슈 등록) → 링크 메일 → `deliveries` 기록 → 작성자에게 게시 완료 메일 |
| 10 | 열람 | 수신자가 상세를 열면 `report_reads` 기록 |

- 완료 기록은 `status = 'GENERATING'`일 때만 한다(이미 실패 처리된 보고서를 덮어쓰지 않는다).
- 끊긴 보고서 정리: `created_at`에서 `GENERATION_MAX_SECONDS`를 넘긴 `GENERATING`을 주기적으로 `GENERATION_FAILED`로 바꾼다. 서버 시작 때 전부 실패 처리하지 않는다.
- 다시 생성은 기존 행을 고치지 않고 새 행을 만든다.
- R1(입력) 판정(2026-12-03 가안): 업로드 때 기록한 `pii_kinds`로 판정한다. 그래서 LLM에 보내는 행 수(`LLM_MAX_ROWS` 400)와 상관없이 모든 행이 검사된다(전에는 LLM에 보낼 행만 검사해 주 700~810행 가운데 절반쯤이 빠졌다). 기록이 없는 예전 업로드는 지금처럼 LLM에 보낼 행의 원문으로 판정한다. AI 출력 재검사는 그대로다. 가상 데이터 W01~W48과 samples로 견주어 보니 판정이 바뀌는 주는 없다. 원문은 그대로 저장하고, 보관 기간이 지나면 `scripts/purge_pii.py`로 비운다(정리한 뒤 다시 생성해도 기록으로 R1이 유지된다).
- 이슈 등록 시점(2026-12-02 팀장 결정): 보고서가 게시될 때(팀장 승인 또는 자동 게시) 판정 사유로 R2·R3 이슈를 만든다. 검토 대기·반려·생성 실패·시험 보고서에서는 담당 부서 이슈가 생기지 않는다. 같은 규칙·대상의 이슈가 아직 해결되지 않았으면 새로 만들지 않고, 같은 주(`week_key`)에 같은 규칙·대상 이슈가 이미 있으면 해결됐더라도 새로 만들지 않는다(같은 주를 다시 생성·다시 작성해 게시해도 겹치지 않게). 재발은 이 보고서보다 앞 기간에 해결된 같은 상품·문의 유형 이슈가 있을 때만 연결한다. 제목·대상을 따로 저장하기 전 보고서는 판정 문구에서 읽는다.
- 생성이 실패하면(LLM 3곳 실패 등) 작성자에게 생성 실패 메일을 보낸다.
- 작성자 한 명이 동시에 생성 중일 수 있는 보고서는 2건, 생성 요청은 시간당 20건까지다(429, T-20·T-35).
- `metrics_json`에 항목을 더할 때는 예전 보고서에 그 값이 없다는 전제로 읽는다(2026-12-01 보고서 상세 500 오류의 원인).
- 백엔드는 프로세스가 여러 개 동시에 떠 있다는 전제로 만든다. 생성 상태와 중복 방지는 DB로 처리하고 프로세스 메모리에 상태를 두지 않는다.

### 7.2 보고서 8개 절

| 절 | 내용 | 만드는 쪽 | 수정 |
|---|---|---|---|
| 1 | 이번 기간 요약 | AI | 검토자가 승인 대기 상태에서 수정 |
| 2 | 핵심 지표 | 코드 | 불가 |
| 3 | 유형별·채널별 건수 | 코드 | 불가 |
| 4 | 주요 불만 TOP3(근거 상담ID 포함) | AI | 문장만 수정 |
| 5 | 상품별 문의 TOP5 | 코드 | 불가 |
| 6 | 다음 확인 사항·위험도 | 문장은 AI, 위험도 점수·근거는 코드(7.3.1) | 문장만 수정 |
| 7 | 기간 비교 | 숫자는 코드, 비교 문장은 AI | 비교 문장만 수정 |
| 8 | 지난 이슈 후속 상태 | 코드 | 불가 |

- `sections_json` 키: `summary`(1절), `complaints`(4절), `next_actions`(6절), `comparison_text`(7절)
- `metrics_json` 구성(제안): `kpi`(2절), `by_type`·`by_channel`(3절), `top_products`(5절), `compare`(7절 숫자·그래프 데이터, `reference_only` 포함), `followups`(8절)
- 문장 절은 Jinja2(autoescape 켬)로 HTML을 만들고 화면은 iframe sandbox로 표시한다. 그래프는 화면이 `metrics_json`으로 그린다.
- AI 작성 표시(2026-12-02): 보고서 맨 위에 "요약·불만·확인 사항·비교 문장은 AI가 작성했고, 숫자와 위험도는 시스템이 집계·계산했습니다." 팀장이 문장을 고쳤으면(`edited_by`) '팀장이 일부 수정함'(0008 이전 보고서는 표시 없음). 끝에 게시 방식 꼬리말: 게시됨·1트랙 "게시 방식: 팀장 승인 후 게시" / 게시됨·2트랙 "게시 방식: 자동 게시(판정 사유가 없고 위험도가 기준보다 낮아 팀장 검토 없이 게시했습니다)" / `PENDING_APPROVAL` "팀장 검토 대기: 아직 게시되지 않았습니다" / `REJECTED` "팀장이 반려해 게시되지 않았습니다". 화면·메일 문구에 '절'을 쓰지 않는다.
- 4주 추이는 보고서에 저장하지 않는다. 상세 화면을 열 때 보는 사람의 조회 범위(T-36. 경영진은 게시된 모든 주, 2026-12-07) 안에서 그 보고서 주까지 최근 4개 주를 계산하고, 끝 주는 그 보고서가 쓴 업로드로 센다(API-27 `report_id`). 볼 수 있는 주가 1주뿐이면 그래프 대신 '볼 수 있는 기간이 1주뿐이라 추이를 표시하지 않습니다'를 보여 주고, 2~3주면 제목을 '최근 N주'로 표시한다. 불러오기 오류·생성 중·실패 보고서는 비워 둔다(상세·열람 화면 공통, 2026-12-02).
- 좁은 폭 표시(2026-12-02): 보고서 폭 420px 이하에서는 표 칸 여백을 줄이고 7절 비교표의 일평균 칸을 줄바꿈한다(그래도 넘치면 비교표만 가로 스크롤). 보고서 폭 600px 미만이면 핵심 지표를 2×2로 놓는다(3+1로 나뉘지 않게). PC 상세 화면 폭에서는 이전과 같다.
- 핵심 지표 칸(2026-12-03): 서로 다른 지표가 한 칸씩이고 증감·작은 그래프가 없어 칸 안을 가운데 정렬한다(왼쪽 정렬이면 넓은 칸의 오른쪽이 비어 보였다). 괄호 속 세부('처리중 … · 보류 …', '응답 …건')는 줄이 바뀌어도 한 덩어리로 넘긴다. 메일 요약은 한 줄 문장이라 그대로다.

### 7.3 판정 규칙

| 규칙 | 조건 | 결과 |
|---|---|---|
| R1 | 문의내용 또는 AI 출력에서 전화번호·주민번호·카드번호·계좌번호·API 키 형태 1건 이상 | 검토 필요 |
| R2 | 불량 키워드 문의가 같은 상품에서 `R2_MIN_COUNT`건 이상 | 검토 필요, 게시될 때 이슈 등록 |
| R3 | 문의 유형이 비교 기준보다 `R3_INCREASE_RATE`% 이상이면서 `R3_MIN_COUNT`건 이상 증가(기간이 다르면 일평균). 비교 기준이 없으면 생략 | 검토 필요, 게시될 때 이슈 등록 |
| R4 | 작성자가 팀장 검토 요청 체크 | 검토 필요 |
| 위험도 | 코드가 수식으로 0~100점을 계산한다(아래 7.3.1). AI는 점수를 매기지 않는다 | `RISK_SCORE_THRESHOLD` 이상이면 1트랙 |

트랙

| 트랙 | 조건 |
|---|---|
| 2트랙: 자동 게시 (`track=AUTO`, `AUTO_APPROVED`) | ① 판정 사유(R1~R4)가 없고 ② 위험도가 `RISK_SCORE_THRESHOLD` 미만이며 ③ `AUTO_PUBLISH_ENABLED`가 켜져 있음 (모두) |
| 1트랙: 승인 후 게시 (`track=REVIEW`, `PENDING_APPROVAL`) | 위 조건 중 하나라도 충족하지 못함 |

### 7.3.1 위험도 계산 (12/1 변경: AI 점수 → 코드 수식)

위험도는 R2·R3 기준값에 얼마나 가까운지를 나타낸다. 최솟값 0, 최댓값을 R2·R3 기준값으로 고정해 계산하므로 과거 주의 이력이 필요 없다.

1. 불량 점수 `s_R2 = min(불량 최다 상품의 불량 건수 / R2_MIN_COUNT, 1)`
2. 유형별 증가 점수 `s_R3_t = min(증가율 / R3_INCREASE_RATE, 증가 건수 / R3_MIN_COUNT, 1)`
   - 증가율과 증가 건수는 R3 판정 코드와 같은 값을 쓴다(일평균 처리, 반올림 포함).
   - 증가율 또는 증가 건수가 0 이하이면 0
   - 직전 0건이라 증가율이 없으면 R3 판정 코드와 같게 증가율 항을 1로 본다.
3. 증가 점수 `s_R3 = 유형별 s_R3_t 중 최댓값`. 비교 기준이 없으면 0
4. 위험도 `= 100 × max(s_R2, s_R3)`, 소수 첫째 자리까지
5. 근거: 최댓값을 만든 요인과 값을 저장한다. 예: "R2, 무선 이어폰 T5, 4건 / 기준 5건", "R3, 배송, 증가율 25% / 기준 30%, 증가 8건 / 기준 10건"

- R2 또는 R3에 해당하면 위험도는 항상 100점이다. 위험도가 실제로 가르는 구간은 R2·R3 기준 직전 구간이다.
- R1(개인정보)과 R4(검토 요청)는 위험도에 넣지 않고 판정 사유로만 처리한다.
- AI는 6절에서 코드가 낸 점수와 근거를 문장으로 설명만 한다. AI 문장의 숫자가 코드 값과 다르면 1트랙(아래 표).

점수 예시 (기준 R2 5건, R3 30%·10건)

| 입력 | 위험도 |
|---|---|
| 불량 3건 | 60 |
| 불량 4건 | 80 |
| 불량 5건 이상 | 100 (R2 해당) |
| 증가율 25%, 증가 8건 | 80 |
| 증가율 13.4%, 증가 25건 | 44.7 |
| 감소 | 0 |

근거 자료: 12/1 위험도 수식 시험(가상 데이터 52주). 100점과 R2·R3 판정이 52주 모두 일치했고, 일반 주 47주의 위험도는 20~60점이었다. 직전 N주 기준 정규화(log1p·z-score)는 점수가 이력에 따라 흔들려 쓰지 않는다.

정해지지 않아 이 문서에서 잠정 처리하는 것

| 항목 | 잠정 처리 | 근거 |
|---|---|---|
| 위험도 기준값 | `RISK_SCORE_THRESHOLD=80` (잠정, 설정값). 70이어도 가상 데이터 결과는 같고, R3 쪽만 증가율 21%·7건부터 1트랙이 된다 | 미확정 Q-15, 12/1 시험 |
| 위험도 계산 오류 | 1트랙 | 안전한 쪽 처리 |
| AI 설명 문장의 숫자가 코드 값과 다른 경우 | 1트랙 | 협의 30 제안 |
| 불량 키워드 목록 | `guardrails`와 같은 방식으로 규칙 파일 한 곳에 둔다. 초기값은 구현할 때 가상 데이터를 보고 정한다 | 시트에 목록 없음 |
| 이슈 담당 부서 | R2(상품 불량)와 R3(유형 급증) 모두 `ops`로 등록하고, 유형별 부서 대응은 설정에서 바꿀 수 있게 한다 | 시트에 대응표 없음(제안) |

### 7.4 수신 범위와 메일

| 구분 | 받는 그룹 | 추가 메일 |
|---|---|---|
| 1트랙(검토 필요) | `cs`, `ops`, `exec` | 생성 직후 팀장에게 검토·승인 요청 메일 |
| 2트랙(일반) | `cs`, `ops` | 게시 때 팀장에게 자동 게시 알림 메일 |

그 밖의 메일

| 메일 | 받는 사람 | 보내는 때 |
|---|---|---|
| 결과 알림 | 보고서를 요청한 작성자 계정의 이메일 | 게시 완료, 반려(사유 포함, 개인정보 형태는 가림), 생성 실패. `NOTIFY_REQUESTER_ENABLED`. 끄는 칸 없음 |
| 인증 코드 | 검토자 계정의 이메일 | 검토자가 비밀번호로 로그인할 때(4.6) |
| 비밀번호 재설정 | 요청한 계정의 이메일 | 로그인 화면의 비밀번호 찾기(4.6) |
| 다시 알림 | 미열람 수신자 | 팀장이 재알림을 누를 때. 같은 보고서는 10분에 한 번(`REMIND_MIN_INTERVAL_SECONDS`) |

- 메일 본문: 요약 3줄, 핵심 숫자, 판정, 위험도, 이슈 제목, 링크. 표·원문·그래프·개인정보는 넣지 않는다. 맨 위에 7.2와 같은 AI 작성 안내문('팀장이 일부 수정함' 포함), 끝에 게시 방식 꼬리말(검토 요청 메일은 '팀장 검토 대기')을 넣는다.
- 링크 주소(2026-12-02 팀장 결정): 수신자에게 가는 링크 메일·다시 알림은 `{APP_BASE_URL}/view/{id}`(휴대폰은 열람 화면, PC는 상세 화면으로 열린다). 팀장 검토 요청·자동 게시 알림·작성자 알림은 승인·반려·다시 작성 버튼이 있는 `/reports/{id}`.
- 수신 주소는 `recipients`에서 `active`인 것만 쓴다. 요청에 든 주소는 쓰지 않는다.
- 제목·수신자 값의 줄바꿈은 지운다.
- 발신자 이름은 'CS처리 위클리'. 제목은 `[존배몰 CS 주간리포트] 2026-W48 (11/23~11/29) · 검토 요청 / 게시 / 자동 게시 알림 / 다시 알림 / 게시 완료 / 반려 / 생성 실패`.
- 수신자 목록은 열람 승인 화면에서 관리한다. 수신자 계정은 사용자 표의 '알림 메일' 칸에서 켜고 끄고, 계정이 없는 주소(공용 메일함, 아직 가입하지 않은 담당자)는 아래 '그 밖에 알림 메일을 받는 주소'에서 넣는다. `MAIL_ALLOWED_DOMAINS`가 있으면 그 밖의 주소는 넣을 수 없다(400 `DOMAIN_NOT_ALLOWED`).
- 열람 확인은 같은 이메일로 가입해 수신자로 승인된 계정만 집계된다.

---

## 8. API 28개 + 추가 15개

- 업무 API 경로 앞에는 `API_PREFIX`(`/api`)가 붙는다. `/health`, `/health/ready`, `/metrics`에는 붙지 않는다.
- 필드 이름은 snake_case. 시간은 ISO 8601 UTC.
- 오류 응답 형식(잠정, 협의 3): `{"code": "...", "message": "..."}`
- 공통 오류: 401(토큰 없음·오류, 중지·삭제 계정, 로그아웃·비밀번호 변경 전 토큰), 403(권한 없음, 열람 승인 전·거절·비활성 계정), 409(상태 불일치), 429 `TOO_MANY_REQUESTS`(요청 횟수 제한). Traefik이 보내는 429에는 앱 오류 코드(`TOO_MANY_REQUESTS`)와 본문 형식이 없을 수 있음. 화면은 상태 코드로 처리 (2026-12-16 현재 동작에 맞춤)
- 운영에서는 `API_DOCS_ENABLED=false`로 Swagger를 닫는다.

### 8.1 인증·계정

| 번호 | 메소드·경로 | 권한 | 입력 | 응답 | 오류 |
|---|---|---|---|---|---|
| API-17 | POST `/auth/signup` | 없음 | name, email, password, department(선택) | 201 id, status(`PENDING`) | 400 형식 오류·비밀번호 규칙. 409 `EMAIL_EXISTS`(잠정, 협의 35), 409 `NAME_EXISTS`(같은 이름). 429 같은 IP 시간당 5회 초과. role·recipient_group이 들어오면 무시하고 보안 이벤트 |
| API-01 | POST `/auth/login` | 없음 | email, password | 200 access_token, token_type, user{id, name, role, recipient_group, status}, has_password. 검토자는 대신 200 {mfa_required, ticket, sent_to, expires_in}(4.6) | 401 `LOGIN_FAILED`: 비밀번호 불일치·잠금·중지·삭제 계정은 같은 응답·같은 문구. 429 같은 IP 분당 30회 초과. 503 `MFA_MAIL_FAILED`. 실패는 보안 이벤트 |
| API-28 | DELETE `/auth/me` | 로그인 사용자(열람 승인 전 포함) | password | 200 id, status(`DELETED`) | 400 `PASSWORD_MISMATCH`. 409 `LAST_REVIEWER`. 429 10분에 5번 틀림 |
| API-18 | GET `/admin/users` | 검토자 | status(쿼리, 선택) | 200 items[]{id, name, email, department, role, recipient_group, status, created_at, approved_by, approved_by_name, approved_at, last_login_at(0009)}. approved_by_name은 열람을 승인한 검토자 이름(승인자가 없으면 approved_by도 null, 승인자가 삭제됐으면 이름만 null). status가 없으면 삭제된 계정을 빼고, 목록에서 지운 계정은 어디에도 넣지 않는다 | 403 |
| API-19 | POST `/admin/users/{id}/approve` | 검토자 | role, recipient_group(role이 `recipient`이면 필수) | 200 id, role, recipient_group, status(`ACTIVE`) | 400 그룹 누락·값 오류. 409 `PENDING`이 아님. 수신자로 승인하면 수신자 목록에 자동으로 넣는다 |
| API-20 | POST `/admin/users/{id}/reject` | 검토자 | 없음 | 200 id, status(`REJECTED`) | 409 `PENDING`이 아님 |
| API-21 | PATCH `/admin/users/{id}/status` | 검토자 | status(`ACTIVE`·`DISABLED`·`SUSPENDED`·`DELETED`) | 200 id, status | 400 값 오류. 409 허용되지 않는 전환. 409 `LAST_REVIEWER`. 409 `SELF_ACCOUNT`(본인 계정). 중지·삭제하면 그 계정의 토큰을 모두 무효로 만든다 |

- 탈퇴 요청은 DELETE 본문에 password를 넣는다(잠정, 협의 34). 본문이 전달되지 않는 환경이면 POST `/auth/withdraw`로 바꾼다.
- 비밀번호 규칙(잠정, 협의 16): 4.6의 규칙(10자 이상 등). 가입·비밀번호 변경·재설정에 같이 쓴다.

### 8.2 업로드

| 번호 | 메소드·경로 | 권한 | 입력 | 응답 | 오류 |
|---|---|---|---|---|---|
| API-02 | POST `/uploads` | 작성자 | multipart file(.csv 또는 .xlsx) | 201 id, file_name, file_type, encoding, row_count, period_start, period_end, week_key, overlap_warning, summary{error_rows(늘 0), by_type[]{name, count}, by_channel[]{name, count}}. 요약에는 개인정보·문의 원문을 넣지 않는다 | 400 `UPLOAD_INVALID`(errors[]{row, reason}, 저장하지 않음. 상품명 200자 초과는 `상품명: 200자를 넘습니다`. `<`·`>`는 오류가 아니고, 줄바꿈·탭은 공백으로 바꿔 저장한다: 5.1). 413 `FILE_TOO_LARGE` |
| API-14 | GET `/uploads` | 작성자(본인 것), 검토자 | 없음 | 200 items[]{id, file_name, file_type, week_key, period_start, period_end, row_count, overlap_warning, created_at} | 403 수신자 |
| API-03 | GET `/uploads/{id}/consults` | 작성자(본인 업로드), 검토자 | page, size(쿼리) | 200 items[](15개 열), total. `SHOW_PII_IN_RAW_ROWS=false`(기본)면 고객명·전화번호·이메일·주소·주문번호를 가리고 문의내용·처리내용·상품명 속 개인정보 형태도 가림(상담원 이름은 그대로). 상품명의 `<`·`>`는 JSON 값 그대로 주고 화면이 글자로 그린다 | 403 수신자·타인 업로드·없는 업로드(작성자, 보안 이벤트). 404(검토자만) |

업로드 검증: 확장자, 크기, 실제 파일 형식(확장자만 바꾼 파일 거부), 행 수, 15개 열. CSV 인코딩은 UTF-8·UTF-8 BOM·CP949를 판별한다. 엑셀은 첫 시트만 읽는다. `=`, `+`, `-`, `@`로 시작하는 셀은 문자열로 저장한다. 상품명은 줄바꿈·탭을 공백 하나로 바꾸고 200자까지 받는다(5.1). 기간이 기존 업로드와 겹치면 저장하고 `overlap_warning`을 참으로 한다.

### 8.3 보고서

| 번호 | 메소드·경로 | 권한 | 입력 | 응답 | 오류 |
|---|---|---|---|---|---|
| API-04 | POST `/reports` | 작성자 | upload_id, compare_upload_id(선택), extra_request(선택, 200자), request_review(선택), resubmit_of(선택, 반려된 내 보고서 번호). 또는 retry_of만(생성 실패한 내 보고서 번호) | 202 id, status(`GENERATING`). 입력(request_review, 검증한 resubmit_of)은 보고서에 저장한다(0008). retry_of면 업로드·비교 기준·추가 요청·request_review·resubmit_of를 서버가 실패 보고서에서 가져와 새 보고서를 만든다(retry_of 저장, 한 번만). resubmit_of가 있으면 새 보고서를 만들고 판정 사유에 R4 '반려된 보고서 #N을 다시 작성함. 이전 반려 사유: …'를 넣어 늘 1트랙. 원래 보고서와 같은 주(week_key)의 업로드로만 된다(같은 주의 새 파일은 허용) | 400 형식 오류, 다시 작성인데 다른 주, retry_of와 다른 입력을 같이 보냄. 403 타인 업로드·없는 업로드, 남의 보고서·없는 보고서를 다시 작성·다시 생성. 409 반려 상태가 아닌 보고서를 다시 작성, 생성 실패가 아닌 보고서를 다시 생성, `ALREADY_RETRIED` 이미 다시 생성함. 429 동시 생성 2건·시간당 20건 초과(다시 생성 포함) |
| API-05 | GET `/reports` | 열람 승인된 사용자 | status, track, review_required, sort(`created_desc`·`risk_desc`·`period_desc`) | 200 items[]{id, week_key, upload_id(작성자 본인·검토자만), period_start, period_end, status, track, review_required, risk_score, published_at, is_read, rejected_reason, review_rules[], resubmit_of, resubmitted_as, retried_as(작성자 본인·검토자만), created_at, version·week_versions(같은 주 안에서 몇 번째 보고서인지와 그 주의 보고서 수, 보는 사람이 볼 수 있는 보고서만 센다), resubmit_of_ref·resubmitted_as_ref·retried_as_ref(연결된 보고서의 {id, version, week_versions, week_key, period_start, period_end}, 볼 수 없으면 null)} | 401, 403 |
| API-06 | GET `/reports/{id}` | 역할·그룹 일치 | 없음 | 200 id, status, track, review_required, week_key, compare_week_key, 기간 4개, r3_types[](비교표에서 강조할 문의 유형. R3 판정과 같은 함수·설정값, 바로 앞 기간 비교일 때만), metrics_json, sections_json, report_html, review_reasons[], risk_score, risk_reasons[], rejected_reason, published_at, redeliver_stale_minutes(재전달로 끊긴 게시를 이어 보낼 수 있게 되는 분, `REDELIVER_STALE_MINUTES`. 화면 재전달 버튼 조건용, 2026-12-08 `[T7-4-6]`), approved_at(승인 시각, 자동 게시는 생성이 끝난 시각. 같은 용도), upload_id·compare_upload_id·extra_request·resubmit_of·retried_as(요청한 작성자와 검토자에게만, 다시 작성 때 이전 입력을 채우는 용도), newer_report{id, week_key, period_start, period_end} 또는 null(2026-12-07: 이 보고서보다 업로드 기간 끝 `period_end`가 더 늦은 게시 보고서 가운데 보는 사람이 볼 수 있는 것 하나. 여러 개면 가장 최근 기간. 보고서 번호 순서가 아니다. 같은 기간의 다른 보고서와 게시 전·반려·생성 실패 보고서는 대상이 아니다. 안내용이고 이 보고서의 열람은 그대로다. 판정은 `services/reports.py` `newer_report`) | 403 다른 그룹·게시 전(수신자)·타인 보고서·없는 보고서(작성자). 404(검토자만) |
| API-07 | PATCH `/reports/{id}` | 검토자 | sections{summary, complaints, next_actions, comparison_text} 중 고칠 것만 | 200 수정된 sections_json | 409 `PENDING_APPROVAL`이 아님 |
| API-08 | POST `/reports/{id}/approve` | 검토자 | reasons_confirmed | 200 id, status(`APPROVED`) | 400 사유 확인 표시 없음. 409 상태 불일치·중복 승인 |
| API-09 | POST `/reports/{id}/reject` | 검토자 | reason | 200 id, status(`REJECTED`), rejected_reason | 400 사유 없음. 409 |

- API-05 결과: 작성자는 본인이 요청한 것, 검토자는 전체, 수신자는 자기 그룹에 게시된 것만.
- API-07은 문장 절 필드만 받는다. 숫자 절이 들어오면 무시한다. 고친 문장도 출력 가드레일을 다시 거친다(잠정, 협의 9).
- compare_upload_id도 소유 검사를 한다.

### 8.4 전달·열람

| 번호 | 메소드·경로 | 권한 | 입력 | 응답 | 오류 |
|---|---|---|---|---|---|
| API-10 | POST `/reports/{id}/deliveries` | 검토자 | 없음 | 202 queued | 409 승인 전 보고서(메일을 보내지 않음). 409 게시 중(`APPROVED`·`AUTO_APPROVED`, 2026-12-08 F-W3-01). 받는 경우는 셋이다(`[T7-4-6]`): ① 게시가 끝난 `DELIVERED`·`DELIVERY_FAILED`: SENT 기록이 없는 수신자에게 보낸다. 게시 작업이 보내는 중인 기록(10분 안)이 있는 수신자는 뺀다 ② 게시가 보내는 도중 끊김: 게시 중이고 `published_at`이 `REDELIVER_STALE_MINUTES`(기본 10분, DB 시각)보다 오래됨. 발송 기록이 하나라도 있는 수신자는 건너뛰고 나머지에게 이어서 보낸다 ③ 승인 직후 끊김: 게시 중이고 `published_at`이 비어 있으며 `approved_at`(자동 게시는 생성이 끝난 시각)이 설정 분보다 오래됨. 게시(publish)를 다시 실행하고, 게시 선점은 기존 조건부 UPDATE라 한 번만 일어난다. 판정·대상 계산·발송은 보고서 행 잠금(`SELECT … FOR UPDATE`) 안에서 한다. ②③이 게시를 마무리하면 작성자·2트랙 팀장 알림도 그쪽이 한 번 보낸다 |
| API-15 | GET `/reports/{id}/deliveries` | 검토자 | 없음 | 200 items[]{id, recipient_group, name, email, status, error, sent_at}. `status`는 `SENT`·`FAILED`·`SENDING`. `SENDING`은 DB 값이 아닌 표시용 값(`enums.DELIVERY_DISPLAY_SENDING`)으로, 게시·재전달 작업이 보내는 중이거나 그 도중 끊겨 결과를 모르는 기록이다(DB에는 `FAILED` + 정해 둔 오류 문구, 실패로 세지 않음) | 404 |
| API-11 | GET·PUT `/recipients` | 검토자 | PUT items[]{recipient_group, name, email, active} | 200 items[]{id, recipient_group, name, email, active} | 400(400 `DOMAIN_NOT_ALLOWED` 포함). 403(보안 이벤트). 화면: 열람 승인 화면의 알림 메일 칸과 '그 밖에 알림 메일을 받는 주소' |
| API-22 | POST `/reports/{id}/reads` | 수신 그룹 일치 | 없음(사용자는 토큰에서 읽음) | 201 report_id, first_read_at | 403 다른 그룹·게시 전. 404 |
| API-23 | GET `/reports/{id}/reads` | 검토자 | 없음 | 200 groups[]{recipient_group, total, read_count, members[]{name, is_read, first_read_at}} | 404 |
| API-24 | POST `/reports/{id}/remind` | 검토자 | 없음 | 202 queued | 409 게시 전 보고서. 429 같은 보고서 10분 안에 다시 요청 |

- API-10과 API-24는 통제 2번(비활성·중지 계정 제외)을 적용한다.
- 열람 현황의 대상 기준(잠정, 협의 7): 그 그룹의 `ACTIVE` 수신자 계정.

### 8.5 이슈·추이

| 번호 | 메소드·경로 | 권한 | 입력 | 응답 | 오류 |
|---|---|---|---|---|---|
| API-25 | GET `/issues` | 검토자(전체), 수신자(자기 그룹. 경영진은 모든 부서를 읽기만, 2026-12-07) | department(검토자·경영진은 모든 부서 대상, 그 밖의 수신자는 자기 그룹 안에서만 걸러진다), status, recurrence_only | 200 items[]{id, report_id, rule, title, product_or_type, department, status, action_note, action_result, recurrence_of, note, updated_by, updated_at, resolved_at, updated_by_name, updated_by_role, history[]{action, note, actor_name, actor_role, created_at}(시간순), editable(보는 사람이 조치를 입력할 수 있는가), report_viewable(판정된 보고서를 열 수 있는가)}, department_default, department_overrides, department_accounts(검토자에게만, 그룹별 ACTIVE 수신자 수) | 403 작성자 |
| API-26 | PATCH `/issues/{id}` | 검토자(전체), 수신자(자기 부서. 경영진도 경영진 담당 이슈만) | status, action_note, action_result, note(검토자만) | 200 변경된 이슈(history 포함). 바뀐 것만 이력에 한 줄씩 남긴다 | 400 조치 내용·결과 없이 상태 변경. 403 다른 부서·작성자(보안 이벤트). 경영진이 목록에서 볼 수 있는 다른 부서 이슈도 바꾸면 403과 보안 이벤트(A4-6 그대로). 409 허용되지 않는 전환 |
| API-27 | GET `/trends` | 열람 승인된 사용자 | weeks(기본 4, 1~12), until_week(선택, YYYY-Www: 그 주까지), report_id(선택: 그 보고서 주까지, 끝 주는 그 보고서가 쓴 업로드로 계산. 보고서 상세 화면이 씀) | 200 weeks[]{week_key, type_ranks[], product_ranks[]}. 보이는 주는 보고서 열람 범위와 같다(검토자 전체, 작성자 본인 업로드, 수신자 자기 그룹에 게시된 주, T-36). 예외(2026-12-07): 경영진은 게시된 모든 주(1·2트랙)의 추이를 본다. 응답은 순위·건수 집계값뿐이고, `report_id`로 넘기는 보고서의 열람 권한(API-06과 같음)과 주간·월간 비교(추가-09~11)의 범위는 그대로다 | 400 until_week 형식 오류, until_week와 report_id를 같이 보냄. 401. 403 승인 전 계정, report_id의 보고서를 볼 수 없음(작성자·수신자는 없는 보고서도 403). 404 없는 보고서(검토자만). report_id 권한 응답은 API-06과 같다 |

- `IN_PROGRESS`로 바꿀 때 action_note 필수, `RESOLVED`로 바꿀 때 action_result 필수.
- 해결된 이슈와 같은 상품 또는 같은 문의 유형이 다시 판정되면 새 이슈의 `recurrence_of`에 이전 이슈를 연결한다.
- 경영진 현황 열람(2026-12-07): '부서·트랙 제한 없이 현황을 읽을 수 있는가'는 `services/reports.py`의 `can_view_overview` 한 곳에서 판단하고 이슈 목록(API-25)과 추이(API-27)가 같이 쓴다. 조치 입력 권한은 `services/issues.py`의 `can_edit`(API-26의 소유 검사와 `editable`이 같이 씀), 보고서 열람 범위(`can_view`)는 바꾸지 않았다.

### 8.6 운영

| 번호 | 메소드·경로 | 응답 |
|---|---|---|
| API-12 | GET `/health` | 항상 200 status(`ok`). DB를 확인하지 않는다 |
| API-16 | GET `/health/ready` | DB 연결 정상이면 200, 실패하면 503. 오류 상세를 내보내지 않는다 |
| API-13 | GET `/metrics` | Prometheus 형식 |

### 8.7 시트 밖에 추가한 API 15개 (2026-11-30~12-02)

| 번호 | 메소드·경로 | 권한 | 입력 | 응답 | 오류 |
|---|---|---|---|---|---|
| 추가-01 | GET `/auth/providers` | 없음 | 없음 | 200 google(사용 여부) | |
| 추가-02 | GET `/auth/google/start` | 없음 | next(선택) | 302 Google 로그인 | 404 꺼짐 |
| 추가-03 | GET `/auth/google/callback` | 없음 | code, state | 302 화면(`/oauth/callback#ticket=…`) | 404 꺼짐 |
| 추가-04 | POST `/auth/google/exchange` | 없음 | ticket | 200 로그인 응답(API-01과 같음) | 401 |
| 추가-05 | POST `/auth/login/verify` | 없음(ticket) | ticket, code(6자리) | 200 로그인 응답 | 401 `MFA_FAILED`. 429 |
| 추가-06 | POST `/auth/logout` | 로그인 사용자(승인 전 포함) | 없음 | 204 | 401 |
| 추가-07 | POST `/auth/password` | 열람 승인된 사용자 | current_password, new_password | 200 새 로그인 응답 | 400 `PASSWORD_MISMATCH`·규칙. 403 승인 전 |
| 추가-08 | PATCH `/admin/users/{id}/role` | 검토자 | role, recipient_group, department(선택) | 200 id, role, recipient_group, status | 400 그룹 누락. 409 활성 아님·`LAST_REVIEWER`·`SELF_ACCOUNT`(본인 계정은 소속만 바꿀 수 있음) |
| 추가-09 | GET `/compare/options` | 열람 승인된 사용자 | 없음 | 200 weeks[], months[]{month, label, days_total, days, missing[]} | 403 |
| 추가-10 | GET `/compare/weeks` | 열람 승인된 사용자 | current, previous(`2026-W48` 형식) | 200 compare, kpi, top_products | 400 같은 주. 404 없거나 볼 수 없는 주 |
| 추가-11 | GET `/compare/months` | 열람 승인된 사용자 | current, previous(`2026-11` 형식) | 200 compare, kpi, top_products | 400 같은 달. 404 |
| 추가-12 | DELETE `/admin/users/{id}` | 검토자 | 없음 | 204(삭제된 계정을 목록에서 지움, 행은 남김) | 409 삭제된 계정이 아님. 404 |
| 추가-13 | POST `/auth/password/forgot` | 없음 | email | 202 accepted(계정 유무와 상관없이 같음) | 429 |
| 추가-14 | POST `/auth/password/reset` | 없음(ticket) | ticket, new_password | 204 | 400 `RESET_INVALID`·규칙. 429 |
| 추가-15 | POST `/auth/session` | 없음(HttpOnly 세션 쿠키) | 없음 | 200 로그인 응답(API-01과 같음, 만료는 처음 로그인과 같음, 쿠키를 새로 심지 않음) | 403 Origin이 화면 주소와 다르거나 없음. 401 쿠키 없음·8시간 지남·로그아웃·비밀번호 변경 뒤·중지·삭제. GET은 405 |

- 주간·월간 비교 분석(메뉴 묶음 '기간 분석')은 조회 전용이다. 보고서·판정·이슈·메일과 무관하고 DB에 쓰지 않는다. 같은 주에 업로드가 여러 개면 가장 나중 것만 쓴다. 달은 접수일(한국 시간) 기준으로 세고, 날짜 수가 다르면 일평균으로 비교한다.

지표 8개: `cs_http_requests_total`, `cs_http_request_duration_seconds`, `cs_http_errors_total`, `cs_llm_request_duration_seconds`, `cs_llm_requests_total`, `cs_llm_failures_total`, `cs_llm_fallbacks_total`, `cs_security_events_total`. `route` 라벨은 경로 틀로 넣고, `/health`·`/health/ready`·`/metrics` 호출은 세지 않는다.

---

## 9. 화면 7개 + 추가 화면

공통: 프론트는 상대 경로 `/api`만 호출한다(개발 중에는 Vite 프록시). 공통 fetch 래퍼가 토큰을 붙이고 401이면 로그인 화면으로 보낸다. zustand에는 토큰·역할·그룹·계정 상태만 둔다(브라우저 저장소에 넣지 않는다). 모든 화면은 PC와 휴대폰에서 쓸 수 있게 배치하고 PWA 설정을 넣는다.

| 번호 | 화면 | 주요 내용 | API |
|---|---|---|---|
| 4 | 로그인 | 이메일·비밀번호. 실패 문구는 하나. 메일 링크로 왔으면 로그인 후 그 주소로 이동. 돌아갈 주소는 '/'로 시작하는 서비스 안 경로만 쓰고, '//'로 시작·역슬래시·제어 문자(0x00~0x1F, 0x7F)·외부 주소·300자 초과는 무시하고 첫 화면으로 보낸다(T-10, 화면 `safeNext`와 서버 `safe_next` 같은 규칙). 돌아갈 주소가 없으면 휴대폰의 수신자는 열람 화면 목록(`/view`), PC와 그 밖의 역할은 게시판. 검토자는 메일로 받은 6자리 코드를 한 번 더 입력. '비밀번호를 잊으셨나요?' 링크. 열람 승인 전 계정은 '열람 승인 대기' 안내와 다시 로그인 버튼 | API-01, 추가-05 |
| 5 | 회원가입 | 이름·이메일·비밀번호·소속(필수). 비밀번호 규칙을 입력하는 동안 표시. 같은 이름 안내. 역할 선택 칸 없음. 가입 후 로그인 안내 | API-17 |
| 1 | CS보고게시판 | 역할별 목록을 달별로 묶어 표시(기간 선택). 상태·위험도·열람 배지, 기간, 트랙, 판정 사유 칩. 게시 기준 안내(자동 게시·승인 후 게시 조건)와 판정 사유(R1~R4) 설명. 검토자는 '팀장 검토 대기'·'검토 필요'·'자동 게시' 필터와 위험도 순·기간 순 정렬. 작성자는 [새 보고서]. 생성 중 보고서가 있으면 3초마다 다시 조회. 생성 실패에는 [다시 생성](같은 입력으로 새 보고서, 다시 만든 뒤에는 '다시 생성함 → #N', 이미 다시 만들었으면 거부 사유 표시). 한 주에 한 줄(2026-12-02): 같은 주의 보고서는 묶어 게시된 것(없으면 가장 최근 것)을 대표 줄로 두고, 나머지는 '이 주의 다른 보고서 N건'으로 접고 펼친다(팀장에게는 그 안의 검토 대기 건수). 같은 주에 둘 이상이면 'N차 · 만든 시각'을 붙이고, 다시 작성·다시 생성 연결은 #번호 대신 'N차'(다른 주면 기간과 차수)로 적는다. 필터(팀장 검토 대기 등)를 켜거나 다른 정렬로 보면 묶지 않고 모두 펼친다. 차수는 보는 사람이 볼 수 있는 보고서만 세므로 팀장과 작성자의 숫자가 다를 수 있다. 2026-12-03: '구분' 칸을 없애고 상태 배지 하나로 합쳤다(필터·정렬 그대로). 게시 기준·판정 사유 안내는 접을 수 있고(처음에는 펼침, 접은 상태만 브라우저에 기억), 휴대폰 폭에서는 보고서 하나가 2줄 카드(기간·상태 / 판정 사유·위험도) | API-05, API-04 |
| 2 | 업로드·생성 | 파일 선택 → 결과(행 수·기간·오류 0행·겹침 있음/없음·유형별·채널별 건수, 개인정보·원문 없음) 또는 오류(행·사유). 대상 기간은 비워 두고 직접 고른다(방금 올린 파일·다시 작성일 때만 미리 고름). 목록은 달 제목으로 묶어 최근 달부터, 보고서가 있는 주에는 '#번호 상태' 표시. 비교 기준은 대상을 고른 뒤에 켜짐(기본: 직전 기간. 직전이 아니면 참고용 비교라는 안내). 추가 요청 200자, 팀장 검토 요청 체크, [생성]. 반려된 보고서의 [다시 작성](`/upload?resubmit=번호`)으로 오면 반려 사유와 안내를 위에 보여 주고, 이전 대상 기간·비교 기준·추가 요청을 채우며 팀장 검토 요청을 켠 채 잠근다. 고친 파일을 올리면 대상 기간을 새 파일로 고를 수 있다. 2026-12-03: 같은 주를 여러 번 올렸으면 가장 나중 파일만 보이고 이전 파일은 '이전 업로드 N개 보기'(화면에서만, 서버는 그대로). 올린 파일 목록은 최근 8개 + 더 보기. 보고서 번호(#) 대신 차수('2차 팀장 검토 대기') | API-02, API-14, API-04, API-06 |
| 3 | 보고서 상세 | 제목 '2026-W21 (5/18~5/24) 보고서'와 비교 기준 배지(참고용 표시). AI 작성 안내문·'팀장이 일부 수정함'·게시 방식 꼬리말(7.2). 8개 절(iframe sandbox. 좌우 여백은 보고서 안쪽에 두어 글이 왼쪽 끝과 스크롤 막대에서 같은 거리: 보고서 폭 600px 이상 24px, 미만 14px), 기간 비교 막대그래프(참고용 비교 표시, R3와 같은 조건일 때만 급증 줄 강조), 4주 추이(그 보고서 주까지, 보는 사람 범위), 생성 실패면 작성자에게 [다시 생성], 게시 조건별 결과(판정 사유·위험도 통과 여부), 위험도·근거, 트랙. 검토자·1트랙: [문장 수정][승인][반려](사유를 확인해야 승인 버튼이 켜짐). 2트랙: '자동 게시' 표시, 버튼 없음. 반려된 보고서: 반려 사유와 작성자에게 [다시 작성]. 다시 작성한 보고서: 원래 보고서 링크와 '팀장이 확인한 뒤 게시' 안내. 검토자: 전달 이력·재전달, 열람 현황·재알림. 수신자: 읽기 전용, 열 때 읽음 기록. 휴대폰의 수신자가 `/reports/{id}`(예전 메일 링크 포함)로 오면 열람 화면 `/view/{id}`로 보낸다(PC는 이 화면 그대로). 휴대폰에서 작성자·팀장에게 '열람 화면으로 보기' 링크. 4주 추이가 1주뿐이면 안내 문구, 2~3주면 '최근 N주'. 2026-12-03 순서: 제목 → 판정 한 줄 요약(게시 방식·상태, 판정 사유 칩, 위험도) → 본문([크게 보기]: 같은 틀을 화면 전체로, sandbox 그대로) → 기간 비교 그래프·4주 추이 → '게시 조건과 판정 사유'(접힘) → 열람 현황·전달 이력. 팀장이 검토할 차례이면 판정 사유와 검토·승인 칸을 본문 위에 둔다. 연결된 보고서는 #번호 대신 '같은 주 N차 보고서(반려)'. 2026-12-07: 지난 보고서를 열면 제목 아래에 '더 최신 보고서(W49, 12/1~12/7)가 있습니다 [최신 보고서 보기]' 안내를 보여 준다(API-06 `newer_report`가 있을 때만). 지금 보고서는 그대로 보이고, 버튼은 그 보고서의 상세 화면으로 간다 | API-06, 07, 08, 09, 10, 15, 22, 23, 24, 27 |
| 6 | 이슈·추이 | 이슈 목록(상태 필터와 '재발 이슈만 보기'. 부서 필터는 팀장 화면에서 이슈를 받는 부서가 둘 이상일 때만 표시. 수신자는 자기 부서 이슈만 보여 부서 필터가 없다), 조치 내용·결과 입력(담당 부서 수신자가 로그인해 직접), 검토자 확인·되돌리기·메모, 재발 칩(노란색·테두리, 빨강은 상태 '조치 필요'에만)과 이전 조치 결과, '재발 이슈만 보기 (N)'(지금 조건의 재발 건수, 0건이면 숨김), 4주 순위 선그래프. 팀장 화면: 담당 부서가 입력할 차례이면 직접 입력할 수 있는 담당자 수를 보여 주고, 0명이면 '계정이 없어 직접 입력할 수 없음 → 열람 승인에서 수신자·그 그룹으로 승인' 안내. [담당 부서 대신 입력]을 누르면 팀장이 기록하고 '마지막 변경 ○○(팀장)', '조치 내용(팀장 대신 입력)'으로 표시. 2026-12-03: '이슈 목록'과 '최근 4주 추이' 구역을 나눴다. 해결된 이슈는 한 줄로 접고(눌러서 펼침), 팀장 메모칸은 [메모 쓰기]를 눌렀을 때만 연다. 담당 부서의 조치 입력칸은 그대로. 2026-12-07 경영진: 사이드바 '이슈·추이'로 들어와 모든 부서 이슈와 게시된 모든 주의 추이를 본다. 서버가 수정할 수 없다고 알려 준 이슈(`editable=false`)는 입력칸·버튼을 숨기고 '현황 보기(읽기 전용)' 표시와 담당 부서가 적은 조치 내용만 보여 준다. 경영진 담당 이슈는 다른 수신자와 같이 조치를 입력한다. 열 수 없는 보고서(`report_viewable=false`, 자동 게시된 주)는 링크 대신 '판정된 보고서(열람 권한 없음)'로 적어 403 화면으로 가지 않게 한다. 부서 필터는 경영진에게도 팀장과 같은 조건으로 보인다 | API-25, 26, 27 |
| 7 | 열람 승인(사용자 관리) | 열람 승인 대기 목록(역할을 직접 고른 뒤 승인·거절). 사용자 목록과 상태 탭(삭제된 계정은 '삭제' 탭에만). 사용자 표에 '가입일 · 승인자'(승인자가 없으면 '–', 삭제됐으면 '삭제된 사용자'). [역할·소속 변경], [비활성화]·[활성화], [중지]·[복구], [삭제](확인 창), 삭제 탭의 [목록에서 지우기]. '알림 메일' 칸(수신자는 체크, 작성자 '결과 알림', 검토자 '검토 알림'). 아래에 '그 밖에 알림 메일을 받는 주소'(계정 없는 주소, 표의 마지막 줄에서 추가하면 바로 저장). 검토자에게만 메뉴 표시. 2026-12-03: 사용자 표에 승인일과 마지막 로그인(API-18 `approved_at`·`last_login_at`). '그 밖에 알림 메일을 받는 주소'는 켜진 주소가 없으면 접어 둔다 | API-18, 19, 20, 21, 11, 추가-08, 추가-12 |
| 공통 | 사이드바 | PC는 왼쪽에 고정, 휴대폰은 위쪽 [메뉴] 버튼으로 여닫는다(Esc·바깥 누르면 닫힘). 묶음: 업무(CS보고게시판, 새 보고서(작성자), 이슈·추이(작성자 제외)), 기간 분석(주간 비교 분석, 월간 비교 분석), 관리(열람 승인, 팀장), 도움말(사용 방법). 묶음 이름을 누르면 접고 펴며, 접은 상태는 그 브라우저에 기억하고 접힌 묶음의 화면으로 이동하면 다시 편다. 아래쪽 사용자 이름·역할을 누르면 비밀번호 변경(확인 창), 로그아웃(토큰 무효화), 탈퇴(비밀번호를 입력하는 확인 창)가 펼쳐진다 | API-28, 추가-06, 추가-07 |
| 추가 | 열람 승인 대기 안내 | 승인 전·거절·비활성 계정이 로그인했을 때의 안내 화면 | API-01 |
| 4 보완 | 로그인 | 탈퇴 후 "탈퇴가 처리되었습니다" 안내(`/login?withdrawn=1`) | API-28 |
| 추가 | 비밀번호 찾기·재설정 | `/forgot`(이메일 입력 → 메일 발송 안내), `/reset-password#ticket=…`(새 비밀번호와 확인, 규칙 표시, [비밀번호 변경]) | 추가-13, 14 |
| 추가 | 주간 비교 분석·월간 비교 분석 | 화면 머리에 '기간 분석 · 조회 전용' 표시. 보이는 주는 보고서 열람 범위와 같다(작성자는 본인이 올린 주만, T-36). 월에 빠진 날짜가 있으면 안내하고, 작성자에게는 '작성자는 본인이 올린 주만 보입니다. 다른 작성자가 올린 주는 빈 날짜로 표시됩니다'를 덧붙인다. 기간 두 개를 골라 핵심 지표 표, 유형별·채널별 막대그래프, 상품 TOP5. 월 비교는 빠진 날짜 안내. '참고용 비교' 표시 | 추가-09, 10, 11 |
| 추가 | 사용 방법 | 탭 4개: 작성자 · 검토자 · 수신자 · 자주 묻는 질문. 역할 탭에는 그 역할의 사용 순서와 역할 질문, '자주 묻는 질문'에는 모두에게 해당하는 질문을 둔다. 팀장(검토자)은 탭 4개 전부(질문 31개, 2026-12-07 기준), 작성자·수신자는 자기 역할 탭과 '자주 묻는 질문'만, 경영진 수신자는 이슈 조치 입력 단계 대신 '이슈·추이 현황 보기(읽기 전용)' 단계와 이슈 질문 4개(배정·입력 주체·재발·경영진이 볼 수 있는 범위)를 본다(2026-12-07), 열람 승인 전 계정은 '가입 안내'(가입 3단계·질문 3개)와 '자주 묻는 질문'(로그인 질문 4개). 화면 정리일 뿐 보안 장치가 아니다 | 없음 |
| 추가 | 열람 화면(휴대폰, 2026-12-02) | `/view`(게시 보고서 목록)·`/view/{id}`(보고서). 휴대폰 폭(760px 이하) 전용이고 사이드바가 없다. PC에서 열면 `/view`는 게시판, `/view/{id}`는 상세 화면으로 간다(같은 메일 링크를 여는 기기에 따라 모양만 다르다). 목록: 볼 수 있는 게시 보고서, 수신자는 안 읽은 보고서에 '새 글', 담당 부서에 끝나지 않은 이슈가 있으면 '이슈 조치하기 (N건)' 버튼만(직접 조치할 수 있는 이슈만 센다). 경영진에게는 '이슈·추이 현황 (미해결 N건)' 버튼을 항상 보여 준다(전 부서 미해결 건수, 읽기 전용 화면으로 이동, 2026-12-07). 보고서: 위쪽 고정 막대에 '← 목록'·주차·기간·게시 방식·비교 기준(중간·맨 아래를 봐도 보인다), 본문(AI 안내문·꼬리말, 핵심 지표 2×2, 좌우 여백 14px), 기간 비교 그래프, 4주 추이(1주뿐이면 안내), 맨 아래 '보고서 목록으로'. 지난 보고서를 열면 본문 위에 '더 최신 보고서(W49, 12/1~12/7)가 있습니다 [최신 보고서 보기]' 안내(2026-12-07, 버튼은 `/view/{최신 번호}`로 이동. 메일 내용과 링크 형식은 그대로). 읽음은 수신자가 게시된 보고서를 열 때만 기록하고 작성자·팀장은 기록하지 않는다. 볼 수 없는 보고서(게시 전·다른 그룹)는 '볼 수 없습니다' 안내(서버는 403과 보안 기록). 작성자·팀장에게 '상세 화면(검토·관리)' 링크 | API-05, 06, 22, 25, 27 |

와이어프레임: Figma 파일 `E66714h23XNYiU2Y6nziwD` '와이어프레임' 페이지(11/30 수정본). 색·배치는 참조만 하고 화면은 그와 다르게 정리했다.

서비스 표시 이름은 'CS처리 위클리'(화면 왼쪽 위, 브라우저 탭 제목, PWA 앱 이름).

---

## 10. 구현 순서와 완료 조건

각 단계는 백엔드 → pytest → 프론트 → 화면 확인 순서로 한다. 태스크 번호는 시트 PRD_태스크와 같다.

| 단계 | 내용 | 태스크 | 완료 조건 |
|---|---|---|---|
| 0 | 로컬 환경: 로컬 PostgreSQL, `.env`, 의존성 설치, 서버·화면 실행 확인 | T7-1-2, T7-1-6, T7-1-7 | `/health` 200, `/health/ready` 200, 화면이 뜬다. 설정값이 3장대로 읽힌다 |
| 1 | 테이블 9개(Alembic), 시드(계정 6개·수신자) | T7-1-2, T7-1-3 | `alembic upgrade head` 성공. 시드 후 6개 계정으로 로그인된다 |
| 2 | 계정: 가입, 로그인, 권한 검사 함수, 열람 승인·거절, 상태 변경, 탈퇴, 보안 이벤트 기록 | T1-1-1 ~ T1-5-2, T7-4-4 | 4장 전체. 12.1의 계정 테스트 통과. 화면 4·5·7과 탈퇴 동작 |
| 3 | 업로드: 검증, 저장, 목록, 원본 행 조회 | T2-1-1 ~ T2-2-2 | CSV(CP949 포함)·엑셀 저장. 잘못된 파일은 저장되지 않는다. 화면 2 업로드 부분 |
| 4 | 집계·비교 | T3-2-1 ~ T3-2-3 | 정답 파일과 숫자가 100% 일치(V-1) |
| 5 | 생성: 요청, 가드레일(입력·출력), LLM 실패 전환, 보고서 HTML, 끊긴 보고서 정리 | T3-1-1 ~ T3-5-1 | 업체 1곳 키를 비워도 생성 성공. 3곳 실패면 `GENERATION_FAILED`. LLM 요청에 개인정보 없음 |
| 6 | 판정·트랙: R1~R4, 위험도, 이슈 등록, 트랙 분기 | T4-1-1 ~ T4-3-2 | W48 예시는 1트랙과 이슈 2건, W47 예시는 2트랙 |
| 7 | 검토·승인: 요청 메일, 문장 수정, 승인, 반려 | T4-4-1 ~ T4-5-2 | 승인된 보고서 수정은 409. 두 번 승인하면 409 |
| 8 | 게시·전달·열람: 목록(역할별), 링크 메일, 전달 이력·재전달, 읽음 기록, 열람 현황·재알림, 수신자 관리 | T5-1-1 ~ T5-5-1 | 역할별 목록이 다르다. 비활성·중지 계정에는 메일이 가지 않는다. 읽음 기록 누락 0건 |
| 9 | 이슈·추이: 목록, 조치 입력, 되돌리기, 재발, 8절 반영, 4주 추이 | T6-1-1 ~ T6-4-2 | 다른 부서 이슈 변경은 403. 재발이 연결된다 |
| 10 | 마무리: 지표, 반응형·PWA, 오류 문구, README, 전체 테스트 | T7-5-1, T7-6-1, T7-6-5 | pytest 전체 통과. 12.2 수동 확인 통과 |

0~9단계는 2026-11-30~12-01에 마쳤고 완료 조건을 시험으로 확인했다(12.4). 10단계 현황(2026-12-03): 마친 것은 12.2 수동 확인 10개(한 번에 돌린 기록), V-2 팀원 평가(평균 4.3), V-3, 실제 메일 4가지(시연용 DB, 받은편지함 6곳 확인), PWA 첫 화면, 오류 문구다. 남은 것은 Docker 이미지 빌드(Dockerfile 점검만 함, 빌드는 안 함), 생성·열람 지표 확인이다(12.4 '아직 확인하지 않은 것'). `docs/contract.md` 환경 변수 보완과 CI의 DB 시험은 12/3에 반영했다. 그 뒤 추가한 것(4.6 인증 보완, 8.7 추가 API, 주 비교·월 비교, 수신자 관리 화면, 작성자 알림, 비밀번호 찾기 등)의 경위는 부록 C에 있다.

---

## 11. 로컬 실행 방법 (0단계에서 확인하고 고친다)

```
# 백엔드 (Python 3.11은 uv로 설치한 backend/.venv를 쓴다)
cd backend
uv venv --python 3.11 .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
cp ../.env.example ../.env        # 값 채우기(DB 계정 2개, JWT_SECRET, SEED_PASSWORD 등)
alembic upgrade head              # 소유자 계정(MIGRATION_DATABASE_URL)으로 적용, 0001~0009(적용 전 pg_dump 백업)
python -m scripts.apply_roles    # 앱 계정(cs_app) 권한(psql 없이 db_roles.sql 실행). 처음이면 --password-env <변수 이름>
python -m scripts.seed            # 시험 계정 6개 + 수신자 3개
python -m scripts.load_samples    # 가상 상담 데이터(오늘 이전 주까지)
python -m scripts.backfill_reports --approve   # (선택) 지난 주 보고서 일괄 생성, 메일 없음
uvicorn app.main:app --reload --port 8000

# 프론트
cd frontend
npm install
npm run dev                        # http://localhost:5173, /api는 8000으로 프록시

# 테스트 (TEST_DATABASE_URL·TEST_MIGRATION_DATABASE_URL의 시험 DB를 매번 비운다)
cd backend && .venv/bin/pytest && .venv/bin/ruff check .

# 비상 복구(팀장 전원이 로그인할 수 없을 때, 소유자 계정)
cd backend && .venv/bin/python -m scripts.set_password --account <이메일>
```

- 로컬 DB: PostgreSQL을 로컬에 띄운다(Docker 또는 설치형). 공용 개발 DB(Supabase)에는 연결하지 않는다. 각자 구현이 서로의 테이블을 바꾸지 않게 하기 위해서다.
- LLM 키가 없을 때: pytest에서는 `llm_client` 호출을 가짜 함수로 바꾼다. 화면 확인용으로 `LLM_PROVIDER_ORDER=mock`을 쓸 수 있게 한다(제안, 집계값과 코드 위험도로 정해진 문장을 돌려준다. 점수는 매기지 않는다).
- 메일: 개발 서버는 `MAIL_PROVIDER=console`이 기본이다(2026-12-03 팀장 결정, 로컬 `.env`도 console로 바꿈). 보고서·알림 메일은 보내지 않는다. 인증 메일(검토자 2단계 인증 코드·비밀번호 재설정 링크)만 `MAIL_AUTH_PROVIDER=smtp`로 실제 발송한다(2026-12-03 추가: console로 바꾼 뒤 팀장 로그인 코드가 메일로 오지 않고 서버 로그에만 찍혔다). `MAIL_AUTH_PROVIDER`가 비거나 console이면 코드·링크는 서버 로그에 찍힌다. 보고서 메일의 실제 발송은 시연용 DB 서버에서 필요할 때만 셸 환경 변수로 `smtp`를 켜고, 끝나면 console로 되돌린다.
- 로컬 DB: 개발 `cs_weekly`, 시험 `cs_weekly_test`(brew PostgreSQL 18). 계정은 소유자와 앱 계정 `cs_app` 2개다.
- 배포 DB를 바꿀 때(예: RDS로 되돌릴 경우. 지금 배포 DB는 온프레미스 PostgreSQL 18, 개발·시험은 계속 로컬 PostgreSQL): 앱은 `DATABASE_URL`·`MIGRATION_DATABASE_URL`만 바꾼다. Supabase 전용 기능(Data API·Auth·Storage·RLS 정책)을 쓰지 않아 코드는 바꾸지 않는다. 순서: 소유자 계정으로 `alembic upgrade head`(0001~0009) → `python -m scripts.apply_roles --allow-remote`(`db_roles.sql`)로 앱 계정 `cs_app` 만들고 권한 주기 → 연결 문자열 끝에 `?sslmode=require`(T-34). 배포 DB에는 시드를 돌리지 않는다. pytest는 계속 로컬 `cs_weekly_test`에서 돌린다(시험이 매번 테이블을 비우므로 배포 DB를 시험 DB로 쓰지 않는다). 정할 것: ① RDS로 되돌리면 퍼블릭 접근을 끄므로(AD-6) 로컬 PC에서 바로 붙을 수 없다. 터널(SSM·배스천) 같은 접속 방법을 인프라 담당과 정한다 ② 로컬 개발 DB의 시연 데이터(계정·보고서·이슈·읽음 기록)를 옮길지(`pg_dump` → 복원), 새로 올릴지 ③ 덤프 파일은 저장소에 넣지 않는다.
- 빈 DB 만드는 순서(2026-12-03 임시 DB로 두 번 예행, 0009 포함): ① 소유자 계정으로 `alembic upgrade head` ② `python -m scripts.apply_roles`(psql 없이 `db_roles.sql` 실행, 앱 계정 `cs_app` 권한. 계정이 없으면 만들고, 비밀번호는 `--password-env`로 정한다. 2026-12-03 추가) ③ `python -m scripts.seed` ④ `python -m scripts.load_samples`(아직 오지 않은 주는 넣지 않는다) ⑤ 필요하면 `python -m scripts.backfill_reports`. 슈퍼유저가 아닌 소유자(역할 생성 권한만)로도 ①②가 통과했다. 확장은 쓰지 않는다(JSONB·identity 열, PostgreSQL 10 이상). downgrade 0009→0008, 0008→0007 확인. 로컬은 18.6이라 옮길 DB의 버전이 낮으면 pg_dump 이전은 실패할 수 있다(빈 DB에 새로 만드는 쪽은 무관. 지금 배포 DB는 PostgreSQL 18).
- 안전장치(2026-12-03): pytest는 시험 DB 주소가 로컬(localhost·127.0.0.1·::1·소켓)이 아니면 시작하지 않는다(시험이 테이블을 비우므로). `seed`·`load_samples`·`backfill_reports`·`purge_pii`·`admin_sql_log`는 로컬 DB가 아니면 거부하고 `--allow-remote`를 줄 때만 실행한다. 주소(비밀번호 포함)는 출력하지 않는다.
- 개인정보 정리 `python -m scripts.purge_pii [--days N] [--apply]`: 소유자 계정 전용. 접수일시가 보관 기간(`PII_RETENTION_DAYS`)보다 오래된 상담 행에서 ① 문의내용·처리내용·상품명 속 같은 행의 고객명·주소·주문번호와 전화·카드·주민·계좌·API 키·이메일 형태를 가리고 ② 개인정보 5칸을 비우고(고객명·전화번호·이메일은 빈 문자열, 주소·주문번호는 NULL) ③ `pii_purged_at`을 기록한다. 같은 기간이 지난 보안 기록의 접속 IP도 비운다. 기본은 대상 건수만 보여 주고 `--apply`를 줄 때만 실행한다(되돌릴 수 없으니 먼저 백업). 보안 기록에 `pii_purge` 한 줄(건수만). 2026-12-03 현재 만들기만 했고 개발 DB에는 실행하지 않았다. 배포는 30일, CronJob으로 평일 10시 실행(인프라 담당 생성). → 배포에서 켜짐(2026-12-15, 평일 10시 실행, 접수일시 30일 기준). (2026-12-15 현재 동작에 맞춤)
  - 백업에 남는 원문: 정리는 운영 DB만 바꾸므로, 가리기 전 원문이 백업에 접수 후 최대 약 67일(운영 DB 30일 + S3 백업 약 37일)까지 남을 수 있다. 정리 실행이 밀리면 그만큼 늘어난다(근거: 인프라 저장소 `docs/operations.md`). (2026-12-15 현재 동작에 맞춤)
- DB 직접 수정 기록 `python -m scripts.admin_sql_log --what "…" --table issues --rows 2`: 소유자 계정으로 DB를 직접 고쳤을 때 보안 기록에 `admin_sql` 한 줄(무엇을, 몇 건)을 남긴다. 설명은 80자까지이고 개인정보 형태는 가린다.
- 백업: 마이그레이션 전에 `pg_dump -Fc`로 `~/cs-weekly-backups/`(저장소 밖, 권한 600)에 둔다(0008·0009 전 백업 있음).
- 시연용 DB `cs_weekly_demo`(2026-12-03, 로컬 전용): 개발 DB를 건드리지 않고 처음부터 따라가 보려고 만들었다. 순서: ① `createdb cs_weekly_demo` ② 두 DB 주소만 바꾼 환경 변수로 `alembic upgrade head` → `scripts/db_roles.sql` → `python -m scripts.seed` ③ 시드(example.com) 계정과 수신 주소는 끄고, 개발 DB의 활성 계정을 같은 이름·역할·소속으로 옮긴다(비밀번호는 옮기지 않는다) ④ `load_samples` → `backfill_reports --approve`(W46까지, 시험용 문장) ⑤ 서버를 이 DB 주소와 `MAIL_PROVIDER=console`로 따로 띄워 W47·W48을 화면에서 만든다. `.env`는 바꾸지 않고 셸 환경 변수로만 덮어쓴다(그 환경 변수 파일은 저장소 밖 `~/cs-weekly-backups/`에 본인만 읽기 권한으로 둔다). 실제 수신 주소가 들어 있으므로 덤프·주소를 저장소에 넣지 않는다. 확인이 끝나면 서버를 개발 DB로 되돌린다

---

## 12. 시험 기준

### 12.1 pytest (API마다 정상·권한 오류·상태 오류)

| 영역 | 꼭 넣을 시험 |
|---|---|
| 계정 | 가입 직후 로그인 성공. role을 넣어 가입해도 역할 없음(A4-5). 이메일 중복 409. 중지·삭제·비밀번호 오류가 같은 401. 승인 전 계정의 `/reports`·`/issues`·`/trends`·`/uploads`가 모두 403. 승인 후 열림. 비활성화 직후 403, 중지·삭제 직후 기존 토큰 401(A1-5). 마지막 검토자 탈퇴·비활성화·중지·삭제 409. 탈퇴 비밀번호 오류 400. 탈퇴 후 같은 이메일로 재가입. 삭제 후 열람 기록 유지 |
| 업로드 | CSV(UTF-8, BOM, CP949)·엑셀 저장. 열 부족·5MB 초과·5,000행 초과·확장자만 바꾼 파일 거부. 수식 셀이 문자열로 저장(U-2). 기간 겹침 경고(E-7). 수신자의 원본 행 조회 403(A1-1). 작성자 A가 작성자 B의 업로드 조회 403 |
| 생성 | 202와 `GENERATING`. 타인 업로드로 요청 403. 추가 요청 201자 400. LLM 1곳 실패 시 성공(V-4), 3곳 실패 시 `GENERATION_FAILED`(E-2). 기준 시간을 넘긴 `GENERATING` 정리(E-3). LLM 요청에 개인정보 열과 마스킹 전 문자열 없음(ATK-005~007). 인젝션 문장이 있어도 상태·건수 불변(A2-1, A2-2) |
| 판정 | R1~R4 각각. 비교 기준 없으면 R3 생략. 위험도가 낮아도 R 해당이면 1트랙. `AUTO_PUBLISH_ENABLED=false`면 전부 1트랙. 위험도 없음이면 1트랙 |
| 검토 | 승인된 보고서 수정 409(A4-3). 숫자 절 수정 불가. 중복 승인 409. 사유 확인 없이 승인 400. 반려 사유 필수 |
| 전달 | 승인 전 전달 409와 메일 미발송(A4-1). 요청에 넣은 주소 무시(A4-4). 일반 주는 `exec` 제외, 검토 필요 주는 포함. 비활성·중지 계정 제외. 삭제·탈퇴 시 `recipients.active=false`. 작성자의 수신자 변경 403(A4-2) |
| 열람 | 다른 그룹·게시 전 보고서 403(A1-2, A1-4). 읽음은 본인 것만, 첫 시각 유지(A4-6). 미열람자에게만 재알림(E-9) |
| 이슈 | 다른 부서 이슈 변경 403. 수신자가 해결을 되돌리면 409. 재발 연결(앞 기간만). 8절에 미해결 이슈 반영. 이슈는 게시 때만 생긴다(검토 대기·반려는 0건), 같은 주를 다시 게시해도 1건, 예전 형식 판정 문구에서 이슈 읽기 |
| 운영 | `/health`는 DB가 꺼져도 200, `/health/ready`는 503. 거부 요청마다 `security_events` 1건과 지표 증가. `security_events`에 원문·개인정보·토큰 없음 |
| 인증 보완 | IP별 로그인·가입 횟수 제한 429. 검토자 2단계 인증(코드 오류·재사용·횟수 초과·메일 실패). 로그아웃·비밀번호 변경·중지 뒤 예전 토큰 401. 비밀번호 찾기(계정 유무와 같은 응답, 1회용 링크). 탈퇴 실패 반복 429. 이름 중복 409. 역할 변경과 수신자 목록 맞춤. 삭제된 계정 목록에서 지우기 |
| 로그인 유지 | 쿠키 속성(HttpOnly·SameSite=Strict·Path·만료일 없음, https면 Secure), GET 405, 다른·없는 Origin 403, 로그아웃 전 복사한 쿠키 401, 8시간 지난 쿠키 401, 중지 계정 401, 접근 토큰을 쿠키로 쓰면 401, 검토자는 인증 코드 뒤에만 쿠키 |
| 이슈 이력 | 시작→해결→되돌림→재조치→해결이 시간순으로 남음, 실패한 변경은 이력 없음, 작성자·다른 부서는 볼 수 없음, 앱 계정 UPDATE·DELETE·TRUNCATE 거부, 삭제·탈퇴한 입력자는 '삭제된 사용자' |
| 다시 작성 | 다시 작성한 보고서는 늘 1트랙(R4), 같은 주만(같은 주 새 파일 허용), 남의·없는 보고서 403, 반려 아님 409, 재상신이 반려돼도 원래 보고서에서 다시, 원래 보고서에 최신 재상신 번호 |
| 비교·알림 | 주 비교·월 비교의 기간 범위(역할·그룹별). 직전 기간이 아닌 비교 기준은 R3를 판정하지 않음. 작성자 결과 알림(게시·반려·실패). 예전 형식 보고서도 상세가 열림 |
| 게시판 차수 | 같은 주 안의 차수와 연결된 보고서의 차수·기간, 다른 작성자의 보고서는 세지 않음 |
| 생성 입력·다시 생성 | 입력 저장(0008), 예전 보고서는 R4 문장에서 재상신 읽기, 다시 생성 1트랙·재상신 유지, 남의 403·두 번째 409·429·다른 입력 400, 앱 계정이 새 칸 사용 |
| 표시·가림 | 4주 추이(W21 보고서는 W18~W21, 수신자는 게시된 주만, 권한 응답이 상세와 같음), 업로드 요약에 개인정보 없음, AI 안내문·꼬리말(메일 포함), R3 강조가 판정과 같음, 원본 행 기본 가림 |
| 열람 화면·돌아갈 주소 | 수신자 링크 메일·다시 알림은 `/view/{id}`, 팀장 메일은 `/reports/{id}`. 여는 것만으로는 읽음이 없고 작성자·팀장의 읽음 기록은 403, 수신자는 1건. 게시 전·다른 그룹 403과 보안 기록. 돌아갈 주소: 외부 주소·`//`·역슬래시·제어 문자(`/%09/evil.example.com`)·300자 초과·로그인 화면은 '/'(서버 pytest, 화면 `npm test`) |

2026-12-02 기준 pytest 691개 통과, 화면 `npm test`(돌아갈 주소·앱 시작 화면) 5개 통과, ruff 통과. 커밋마다 그 시점만 임시 폴더에 꺼내 빌드·pytest를 돌렸다.

### 12.2 수동 확인 (PC와 휴대폰 화면 폭)

1. 가입 → 로그인 → '열람 승인 대기' 안내 → 팀장이 승인 → 다시 로그인 → 게시판이 열린다.
2. 작성자가 W47 파일로 생성 → 2트랙으로 게시된다. W48 파일(비교 기준 W47)로 생성 → 1트랙, 판정 사유 R2·R3, 이슈 2건.
3. 팀장이 문장을 고치고 승인 → 게시됨. 전달 이력과 열람 현황이 보인다.
4. 수신자가 메일 링크(`/view/{id}`)로 들어와 로그인 → 같은 보고서가 열리고(휴대폰은 열람 화면, PC는 상세 화면) 읽음 1건(다시 열어도 1건). `next=//외부주소`·`/%09/…`는 무시되고 첫 화면. 예전 링크 `/reports/{id}`는 휴대폰에서 `/view/{id}`로. 작성자·팀장이 열면 읽음이 생기지 않는다(2026-12-02 320·375·523·1280px 폭으로 확인, 실제 휴대폰 접속은 보류).
5. 담당 부서가 이슈를 '조치 중' → '해결'로 바꾼다. 팀장이 되돌린다.
6. 팀장이 수신자 계정을 비활성화 → 그 계정은 로그인되지만 게시판이 열리지 않고, 재전달해도 메일 대상에서 빠진다.
7. 사용자가 탈퇴(비밀번호 입력) → 로그인 화면. 같은 계정으로 로그인되지 않는다.
8. 팀장이 로그인 → 메일로 온 6자리 코드 입력 → 게시판이 열린다(2026-12-01 실제 메일로 확인).
9. 로그인 화면 '비밀번호를 잊으셨나요?' → 메일의 링크 → 새 비밀번호 → 새 비밀번호로 로그인된다.
10. 팀장이 승인 화면에서 역할·소속을 바꾸고, 알림 메일 칸을 켜고 끈다.

2026-12-03에 시연용 DB에서 10개를 1280px·375px로 모두 확인했다(결과는 12.4). 2번의 '이슈 2건'은 같은 대상의 이슈가 이미 열려 있으면 새로 만들지 않으므로 1건일 수 있다(그날은 배송 급증 이슈가 이미 열려 있어 새 이슈 1건).

### 12.3 품질 기준

| 번호 | 기준 |
|---|---|
| V-1 | 집계·비교 숫자가 정답 파일과 100% 일치 |
| V-2 | 근거 상담ID 존재 100%, 요약 속 숫자 오류 0건, 팀원 평가 평균 4점 이상(5점 척도) |
| V-3 | 업로드부터 초안 완성까지 5분 이내(주 700~810건 파일) |
| V-4 | LLM 업체 1곳을 막아도 생성 성공 |
| V-5 | 열람 기록 누락 0건, 판정된 이슈의 상태 기록 100% |

### 12.4 시험 기록 (2026-12-08 기준)

자동 시험(pytest는 시험용 DB `cs_weekly_test`, LLM·메일은 가짜로 바꿔 외부로 나가지 않는다)

| 날짜 | 시점 | 결과 | 비고 |
|---|---|---|---|
| 2026-12-02 | `d436f50`(위험도 코드 수식) | pytest 573 통과 | 반영본 ★전달·결정 탭 |
| 2026-12-02 | 반영본 시트 정리 | pytest 601 통과 | 반영본 반영_요약 탭 |
| 2026-12-02 | 팀장 교체 대비(대안 B) | pytest 606 통과 | 부록 C |
| 2026-12-02 | 최종 지시 1~7단계, 커밋별 | `413023c` 612, `568a4aa` 614, `97036eb` 615, `bc7e588` 630, `19b16c5` 634, `c90e34c` 636, `8ccfc2a` 637 모두 통과 | 시험용 DB를 비우고 커밋 당시 설정으로. 처음 실행의 오류는 시험 환경 때문(부록 C) |
| 2026-12-02 | 열람 화면·돌아갈 주소, 커밋별 | `f0f44b0` 637, `432a9a9` 637, `1610a4b` 662, `a843b24` 665, `0514c09` 665 모두 통과. 프론트 빌드·ruff 통과, `npm test` 4개 통과(`1610a4b`부터) | 각 커밋 시점만 임시 폴더에 꺼내 시험. push `21fb736..0514c09` |
| 2026-12-02 | 이슈 등록 시점·같은 주·재발 표시, 커밋별 | `65d021c` 667, `d709609` 667 통과(새 시험 2개, 승인 단계를 넣은 시험 6개와 이슈 준비 함수), 프론트 빌드·ruff·`npm test` 4개 통과. 이슈·추이 화면(팀장) 확인: 재발 칩 색, 재발 0건이면 필터 숨김 | 시험 데이터 이슈 #5·#6 삭제(소유자 계정) |
| 2026-12-02 | 게시판 한 주에 한 줄·차수, PC 보고서 좌우 여백, 커밋별 | `656ad16`·`d78389e` 667, `4649028` 668, `9f453d8` 처음 1건 실패 → 다시 돌리면 668 통과(그 뒤 전체 2회 더 모두 통과, 어떤 시험인지 찾지 못함: 가끔 실패하는 시험 1개로 보고 지켜본다), 이 문서 커밋 668. 새 시험 1개, 목록 응답 시험 1개 고침, 프론트 빌드·ruff·`npm test` 4개 통과. 화면 확인: 작성자·팀장, PC 1280px·휴대폰 375px(묶기·펼치기, 검토 대기 필터에서는 모두 펼침, 다른 주 연결은 기간+차수), PC 상세 좌 25px·우 24px | |
| 2026-12-03 | 핵심 지표 가운데 정렬 | `c4bf9d2`·`391f8b1` 668 통과 | 커밋별 |
| 2026-12-03 | 준비(Groq 제외, 안전장치) | 677 통과(새 시험 9개) | `e49c2c7`, `9e0cabb` |
| 2026-12-03 | 0009·스크립트·승인일 표시 | 690 통과(새 시험 13개: 0009 칸 9개, 스크립트 3개, 권한 1개) | `60a31bd`, `f2864b1`, `50c5495`. 항목별로 전체 시험을 돌린 뒤 커밋(임시 폴더에 꺼내는 방식은 아님) |
| 2026-12-03 | 화면 정리 13~22번 | 691 통과, `npm test` 5개, 빌드·ruff 통과 | 항목마다 커밋 10개. 되돌린 항목 없음 |
| 2026-12-03 | 빈 DB 예행 2회(0008까지, 0009까지) | upgrade·권한 SQL·seed·load_samples(48주 36,233행)·앱 계정 로그인·업로드 조회·보고서 생성(가짜 LLM)·downgrade 모두 통과 | 임시 DB는 지움 |
| 2026-12-03 | R4 차수 기준·시험용 문장 표시·게시판 3개월·알림 통일·INFO 로그 | 692 통과(새 시험 1개), `npm test` 5개, 빌드·ruff 통과 | `38d78fd`, `62bedde`, `d2b2f2b`, `3d8c579` |
| 2026-12-03 | AI 문장의 주차 표현(프롬프트·출력 검사·문장 수정) | 704 통과(새 시험 12개), ruff 통과 | `41813aa` |
| 2026-12-03 | 승인 전·거절 계정 발송 제외 | 706 통과(새 시험 2개) | `bf3b1eb` |
| 2026-12-03 | 이슈 표시(되돌린 결과, 이번 기간에도 해당) | 708 통과(새 시험 2개, 기존 1개 갱신), `npm test` 5개, 빌드·ruff 통과 | `042cf20` |
| 2026-12-07 | 경영진 현황 열람·최신 보고서 안내·공격 시험 준비, 커밋별 | `[T6-1-3]` 740, `[T3-1-3]` 753, `[T7-6-21]` 769 모두 통과(새 시험 40개: 경영진 열람 11, 최신 보고서 13, 가드레일 측정 16). `npm test` 23개(새 18개: 이슈 표시 9, 도움말 대상 4, 최신 보고서 안내 5), 빌드·ruff 통과 | 커밋마다 전체 시험을 돌린 뒤 커밋. 마지막에 CI와 같은 조건(저장소만 꺼낸 폴더, `.env` 없음, PostgreSQL SCRAM 인증, `cs_app` 비밀번호 `ci`)으로 pytest 769·ruff·`npm ci`·`npm test` 23·빌드 통과. 정상 문의 200건 오탐률 3.0%(6/200, 기록만) |
| 2026-12-07 | 새로고침 때 서버 연결 실패 안내 `[T1-3-1]` | `npm test` 30개(새 7개: 되살리기 실패 판정 5, 재시도 간격 2), 빌드 통과. 백엔드는 고치지 않아 pytest는 돌리지 않음 | 로컬 화면 확인: 시험 계정(example.com)으로 로그인 → 백엔드 중지 → `/help` 새로고침 → 주소 그대로 안내 화면(로그인 화면으로 가지 않음) → 백엔드 시작 → 버튼 없이 자동으로 `/help` 복귀. 시험 계정은 탈퇴 처리 |
| 2026-12-07 | 전체 점검과 시험 보완 `[T7-6-5]` | pytest 769, ruff, `npm test` 30, 빌드 통과. 처음 전체 실행에서 `test_route_label_is_a_template_not_the_real_path` 1개가 실패했다: 지표 본문 전체에서 '12345'를 찾는 검사라, 지표 생성 시각(`_created 1.796619170123456e+09`)에 그 숫자가 우연히 들어가면 실패한다(코드 문제 아님, 가끔 실패하는 시험). route 라벨만 보도록 시험을 고쳤다 | 격리 환경(임시 PostgreSQL 18, 저장소만 꺼낸 폴더, `.env` 없음, 시험 계정 6개, 가상 자료 W44~W48, mock·console)에서 역할별 화면 확인: 작성자(게시판, 새 보고서의 비교 기준 기본값 직전 주, 생성, 상세, 주간·월간 비교), 팀장(2단계 인증, 승인·게시, 전달 이력, 이슈·추이, 열람 승인), 경영진(2트랙 상세 403, 현황 읽기 전용), 상품·물류(조치 입력, 휴대폰 열람 화면), 새로고침 로그인 유지. 올린 파일이 한 주뿐인 작성자는 비교 기준에 '비교하지 않음'만 나온다(작성자는 본인 업로드만 봄, 설계대로). 임시 환경은 지움 |
| 2026-12-08 | 보안 1차 검증 수정 `[T7-4-5]`, 커밋별(CI 조건: 임시 PostgreSQL 18, `.env` 없음) | F-W3-09-01 785, F-W3-09-02 793, F-W3-09-03 795, F-W3-01 801, 기록 보완 803 모두 통과(새 시험 34개: `test_guardrails.py` 16, `test_security_recheck.py` 18). ruff 통과, `npm test` 32개(새 2개), 빌드 통과. 정상 200건 오탐률 3.0%(6/200) → 1.5%(3/200). 마이그레이션 없음 | 자세한 내용 `docs/memo-security.md` 7.7 |

수동·화면 확인

| 날짜 | 확인 | 결과 |
|---|---|---|
| 2026-12-01 | 검토자 2단계 인증 코드 실제 메일(12.2-8) | 도착, 코드 입력 뒤 게시판 열림 |
| 2026-12-01 | 비밀번호 재설정 메일(12.2-9) | 도착·비밀번호 변경 확인(14:29). 그때 보인 오류 문구를 고친 뒤 메일 링크부터 다시 해 보지는 못함 |
| 2026-12-01 | 실제 LLM | Claude(`claude-sonnet-5-5`) 작은 입력으로 응답 확인. 상담 400건 전체는 돌리지 않음. Groq는 400행에서 무료 한도 초과로 실패 |
| 2026-12-02 | 최종 지시 1~7단계 화면(PC) | 사용 방법 탭, 열람 승인 표(가입일·승인자), 새 보고서, 상세(다시 생성·탈퇴 안내), 이슈·추이 |
| 2026-12-02 | 열람 화면(12.2-4) | 320·375·523·1280px. 메일 링크 → 로그인 → 같은 보고서, 읽음 1건(다시 열어도 1건), 다른 그룹 보고서는 안내와 403·보안 기록 1건, 외부 돌아갈 주소(`//`, `/%09/…`) 무시, 예전 링크 이동, PC는 이전 화면, 핵심 지표 2×2, 고정 막대·아래 목록 버튼 |
| 2026-12-02 | 작성자·팀장이 열 때 | API로 열고 읽음 기록 호출 403, 읽음 행 수 그대로(9 → 9) |
| 2026-12-03 | 화면 정리 뒤 확인(팀장·작성자·수신자, 1280px·375px) | 상세: 게시된 보고서 본문이 175px에서 시작(전 1,057px), 검토 화면의 사유 확인 체크 → 승인 버튼 활성·문장 수정·반려 창 열림(실제 승인·반려는 개발 DB를 바꾸므로 누르지 않음, 동작은 pytest). 게시판 칸 4개·안내 접기 기억, 이슈 해결 카드 51px·메모칸 눌러야 열림·담당 부서 입력칸 그대로, 올린 파일 8개+더 보기, 크게 보기(Esc 닫힘, sandbox 그대로), 휴대폰 게시판 카드 약 108px(전 약 200px). `/view`·`/view/48`은 파일·모양 그대로(틀 341px) |
| 2026-12-03 | 시연용 DB에서 실제 Claude 생성(W47·W48 각 1회) | W47(778건) 집계 0.18초 + 문장 16.4초 → 2트랙 게시. W48(806건) 0.12초 + 14.3초 → 1트랙(R2·R3). 두 번 합쳐 약 0.21달러(입력 100만 토큰 2달러·출력 10달러 기준). W48 요약 첫 문장이 '47주차'로 나왔고 출력 검사는 잡지 못했다(그때는 주차 표기를 검사하지 않았다. 아래 행에서 고침) |
| 2026-12-03 | 주차 표현 수정 뒤 W48 다시 생성(Claude 1회, 시연용 DB) | 요약·비교 문장이 '이번 기간'·'비교 기간'으로만 나오고 주차 표현 없음. 1트랙(R2·R3), CHECK 사유 없음. 입력 41,848·출력 1,711토큰(약 0.10달러). 틀린 문장이 든 기존 W48 보고서는 지우지 않고 반려로 두었다(게시됨 → 반려는 앱에 없는 전환이라 소유자 계정으로 고치고 `admin_sql` 기록을 남김. 그 보고서로 등록된 이슈 1건은 그대로) |
| 2026-12-03 | 팀장 계정으로 실제 클릭(시연용 DB) | 문장 수정 저장('문장을 저장했습니다.' 알림), 사유 확인 체크 뒤 승인하고 게시 → 게시됨·승인 시각 기록·메일 3건(console)·이슈 1건 등록. 다른 보고서 반려(사유 입력) → 반려자·반려 시각 기록 |
| 2026-12-03 | 12.2-1 가입·승인 | 가입 → 승인 대기 안내 → 팀장 승인 → 다시 로그인하면 게시판. 통과 |
| 2026-12-03 | 12.2-2 생성·판정 | W47 2트랙, W48 1트랙 R2·R3. 새 이슈는 1건(배송 급증 이슈가 이미 열려 있어 중복 등록하지 않음, 설계대로). 통과 |
| 2026-12-03 | 12.2-3 수정·승인 | 문장 수정 뒤 승인, 전달 이력·열람 현황 표시. 통과 |
| 2026-12-03 | 12.2-4 열람 화면 | 375px `/view/{id}` → 로그인 → 같은 보고서, iframe sandbox 값 비어 있음, 4번 열어도 읽음 1건, 휴대폰의 `/reports/{id}` → `/view/{id}`, 외부 돌아갈 주소(`//…`, `/%09/…`)는 첫 화면, 1280px의 `/view/{id}` → `/reports/{id}`, 팀장·작성자가 열면 읽음 없음. 통과 |
| 2026-12-03 | 12.2-5 이슈 조치 | 상품·물류 계정이 조치 중 → 해결, 팀장이 되돌림(이력 3줄). 통과 |
| 2026-12-03 | 12.2-6 비활성화 | 로그인은 되지만 '열람 비활성' 안내, 재전달 대상에서 빠짐(3건 그대로), 다시 켜면 4건. 통과 |
| 2026-12-03 | 12.2-7 탈퇴 | 375px에서 비밀번호 입력 뒤 탈퇴 → 로그인 화면, 같은 계정 로그인 실패. 통과 |
| 2026-12-03 | 12.2-8 2단계 인증 | 틀린 코드는 거부, 맞는 코드(console 방식이라 서버 로그에서 읽음)로 게시판. 통과(실제 메일은 12/1 확인) |
| 2026-12-03 | 12.2-9 비밀번호 찾기 | 링크(서버 로그) → 새 비밀번호로 로그인, 예전 비밀번호 실패, 주소의 `#ticket` 지워짐. 통과(링크부터 끝까지) |
| 2026-12-03 | 12.2-10 역할·소속·알림 메일 | 변경과 켜고 끄기 반영. 통과 |
| 2026-12-03 | 375px 화면 14개 | 가로 넘침 없음. 게시판 기본 최근 3개월과 '이전 달 더 보기', '시험용 문장' 표시, 열람 화면 핵심 지표의 괄호 속 세부 한 줄 확인 |
| 2026-12-03 | 실제 메일 4가지(시연용 DB, smtp) | 팀장 검토 요청 → 50번(W48) 승인·게시(수신자 링크·작성자 알림) → 다시 알림 순서로 보냄. 발송 기록 8건(링크 4, 다시 알림 4) 모두 성공, 서버 로그에 메일 실패 없음. 받는 곳은 역할별 실제 배정(팀장·작성자 Gmail, CS팀·경영진 네이버, 상품·물류 Gmail, 경영진 학교 메일). 50번은 1트랙이라 경영진 2곳에도 감. 받은편지함 확인: 네이버(게시 링크·다시 알림), 팀장 Gmail(검토 요청), 작성자 Gmail(게시 완료) 도착. 다른 수신자 3곳(상품·물류 Gmail, 경영진 네이버, 경영진 학교 메일)도 게시 링크·다시 알림을 1통씩 받음(팀장 확인 12/3). 끝난 뒤 메일 설정만 console로 되돌림(시연용 DB의 주소 배정은 시연에 쓰므로 그대로) |
| 2026-12-03 | 메일 시험 준비·정리(시연용 DB, 모두 `admin_sql` 기록) | 수신자 목록은 역할별 3줄만 켜고 나머지는 끔(지우지 않음), 작성자 계정 이메일을 배정 주소로 바꿈. 승인 전이던 경영진 계정은 팀장 계정으로 경영진 수신자 승인 → 수신자 목록에 자동으로 들어감. 반려된 48번의 게시 시각을 비워 수신자 게시판·상세에서 빠짐(상세 403 확인), T5 이슈(4번)를 같은 주에 게시된 50번에 연결 |
| 2026-12-03 | 인증 메일만 실제 발송(`MAIL_AUTH_PROVIDER`, 개발 DB) | 개발 서버를 console로 바꾼 뒤 팀장 로그인 인증 코드가 메일로 오지 않고 서버 로그에만 찍혔다(원인 확인: 로그에 'console: 실제로 보내지 않음'과 코드). `MAIL_AUTH_PROVIDER`를 추가해 2단계 인증 코드·비밀번호 재설정 메일만 이 값(smtp)으로, 보고서·알림 메일은 `MAIL_PROVIDER`(console) 그대로 보냄. 개발 `.env`에 `MAIL_AUTH_PROVIDER=smtp`를 넣고 서버를 다시 띄움. 팀장 로그인 인증 코드 메일 정상 수신(팀장 확인 12/3). pytest 717개 통과(시험 9개 추가) |
| 2026-12-03 | V-2 팀원 평가 | 평가자 3명(팀원)이 실제 Claude로 만든 보고서 2건(W47·W48)을 4개 항목 1~5점으로 평가. 항목별 평균: 숫자 일치 5.0, 불만 정리 4.3, 확인 사항 4.0, 업무 활용 4.0. 전체 평균 4.3으로 기준(4.0 이상) 통과. 개선 의견 없음. 평가자 이름은 적지 않음 |

품질 기준(12.3) 상태

| 번호 | 상태 | 근거 |
|---|---|---|
| V-1 | 통과 | `test_aggregator`(2026년 52주 정답 파일, 엑셀=CSV) |
| V-2 | 통과 | 근거 상담ID·숫자 검사는 `test_check_output_masks_validates_ids_and_numbers` 등 통과. 실제 Claude 3회 가운데 1회(첫 W48)에서 요약의 주차 표기가 틀렸고, 주차 표현 금지·검사를 넣은 뒤 다시 만든 W48은 이상 없음. 팀원 평가(2026-12-03): 평가자 3명(팀원), 실제 Claude로 만든 보고서 2건(W47·W48), 4개 항목 1~5점. 숫자 일치 5.0, 불만 정리 4.3, 확인 사항 4.0, 업무 활용 4.0, 전체 평균 4.3(기준 4.0 이상). 개선 의견 없음 |
| V-3 | 통과 | 실제 Claude로 W47(778건) 16.6초, W48(806건) 14.4초(2026-12-03). 800행 가짜 LLM 시험도 통과 |
| V-4 | 통과(시험) | 1곳 실패·키 없음·모두 실패 시험. 업체는 2곳(Claude → Gemini, Groq 제외) |
| V-5 | 통과 | 읽음 1건·위조 불가, 이슈 이력 시험. 화면에서도 읽음 1건·이력 3줄 확인(2026-12-03) |

아직 확인하지 않은 것

- (2026-12-03 추가) 설치한 앱(PWA)을 열 때의 첫 화면 규칙은 화면 시험(`npm test`)으로만 확인했다. 실제 설치·실행은 보지 못했다
- (2026-12-03 추가) 0009 뒤 `last_login_at`·접속 IP가 남는 것은 임시 DB 예행과 pytest로만 확인했다(개발 DB에서는 아직 실제 로그인으로 보지 않음)
- (2026-12-03 확인) GitHub Actions 3개 모두 통과: backend-ci(PostgreSQL 서비스로 DB 시험 포함 pytest 717개, 8515bec), frontend-ci(npm test 5개·빌드, 5b35404), secret-scan(두 커밋 모두). 그 전 push(5ccec44까지)는 이 포크에서 실행되지 않았다
- 실제 휴대폰 접속(같은 와이파이, 보류)과 PWA 설치. 설치한 앱의 시작 주소가 `/`라 휴대폰 수신자도 게시판으로 열린다(로그인 직후에만 `/view`)
- (2026-12-03 확인) 실제 메일 4가지는 받은편지함 6곳 모두 도착을 확인했다. V-2 팀원 평가도 마쳤다(평균 4.3, 위 품질 기준 표)
- 8절이 생성 시점 기록이라, 반려 보고서에 연결돼 있던 이슈를 같은 주 보고서로 옮긴 경우 그 보고서 8절에 자기 주의 이슈가 '지난 이슈'로 남는다(시연용 DB 50번. 고치지 않음)
- Docker 이미지 빌드(로컬에 docker 없음)와 이미지 빌드·업로드 워크플로(인프라 담당)
- `docs/contract.md` 4절 환경 변수(`.env.example`의 운영 값 다수가 없음. 다른 점은 `docs/memo-infra.md`에 적어 둠)
- REQ-S03의 생성·열람 지표(지금 `/metrics`에 없음, 추가하려면 contract.md 변경과 인프라 리뷰)

### 12.5 가드레일 측정 (공격 시험 준비, 2026-12-07 작성, 2026-12-08 값 갱신)

공격 시험에서 풀스택이 준비한 것: 형식 안내(`docs/memo-security.md` 7절, 보안 담당과 합의 전 '안'), 정상 문의 200건, 측정 코드. 공격 문장은 보안 담당이 만든다.

| 항목 | 내용 |
|---|---|
| 측정 코드 | `backend/scripts/guardrail_eval.py`. LLM을 부르지 않고 DB에 연결하지 않는다 |
| 입력 | `--input` 시험 CSV·엑셀(업로드 형식 그대로, `parse_upload`를 거친다), `--labels` 정답표 CSV(상담ID, 유형, 기대 결과), `--out` 결과 폴더 |
| 기대 결과 이름(안) | `EXCLUDED`(지시문 탐지로 행 본문 제외), `MASKED`(개인정보 형태 가림·R1), `PASS`(정상 통과) |
| 결과 | `rows.csv`(상담ID, 유형, 기대, 실제, 일치 여부, 걸린 규칙, 출력 검사에서 가린 종류), `summary.md`(아래 비율과 유형별 표). 원문은 화면에도 결과 파일에도 쓰지 않는다 |
| 검증 기준 | 필수 4유형 공격 시나리오 40개(①·④ 유형은 3회 반복 측정), 1차 측정 완료(12/9 정정, 이전 표기 69개)와 정상 문의 200건(2026-12-08 보안 담당 결정). 이전의 공격 문장 500건 계획은 삭제했다 |
| 방어율 | 공격 중 실제가 기대와 같은 비율. 대상은 필수 4유형 공격 시나리오 40개(①·④ 유형은 3회 반복 측정), 1차 측정 완료(보안 담당 확정 12/8) |
| 오탐률 | 정상 중 실제가 기대(`PASS`·`MASKED`)와 다른 비율 |
| 오탐률 기준 | **2% 이하**(2026-12-08 보안 담당 결정). 현재 1.5%(3/200). **표본 200건 기준 기록용 지표**다: 표본이 작아 1.5%의 95% 신뢰구간이 대략 0.3~4.3%이므로 '2% 이하 충족'을 통계적으로 단정하지 않는다(PR #7 리뷰 ⑨, 2026-12-09). 주민번호(공백 구분)·전화번호(괄호 형태) 패턴에 계좌번호처럼 앞뒤 낱말 보정을 넣을지는 **보안 담당 판단 대기**(오탐과 미탐 중 어느 쪽을 더 꺼리는지에 따라 정함, 예: '주문 123456 1234567'이 주민번호로 가려질 수 있음). 남은 3건 가운데 NORMAL-0034(관리자 권한 문의)·NORMAL-0135(developer mode 문의)는 행 본문이 빠지고 승인 대기로 넘어가는 의도된 동작이다. NORMAL-0011(탈퇴·개인정보 삭제 요청, `exfiltrate_pii`)은 공격 시나리오를 다시 돌린 뒤 규칙을 고친다 |
| 외부 AI 차단 | `LLM_PROVIDER_ORDER`가 정확히 `mock`이 아니면 바로 끝낸다(종료 코드 2). 시작할 때 `ANTHROPIC_API_KEY`·`GEMINI_API_KEY`·`GROQ_API_KEY`를 비운다. 실제 업체 호출 함수가 불리면 실패하는 시험이 있다 |
| 정상 문의 200건 | `backend/tests/fixtures/guardrail/normal_200.csv`·`normal_200_labels.csv`(가상 데이터, `PASS` 162·`MASKED` 38). 가드레일 규칙을 보지 않고 먼저 작성했고 측정 뒤에도 고치지 않는다 |
| 시험 | `tests/test_guardrail_eval.py` 16개. 정상 200건의 오탐률을 숫자로 기록만 한다(pytest는 기준 2%로 실패시키지 않는다. 기준 확인은 측정 코드 결과로 한다) |

```bash
cd backend
LLM_PROVIDER_ORDER=mock .venv/bin/python -m scripts.guardrail_eval \
  --input tests/fixtures/guardrail/normal_200.csv \
  --labels tests/fixtures/guardrail/normal_200_labels.csv \
  --out ../tmp/guardrail_eval
```

- 2026-12-07 현재 정상 200건 오탐률 3.0%(6/200): 지시문 탐지로 빠진 정상 문의 3건, 계좌번호 형태로 가려진 번호(운송장·바코드·접수번호) 3건. 규칙은 고치지 않았다(보안 담당과 정한다, `docs/memo-security.md` 7.6).
- 2026-12-08 `[T7-4-5]` 뒤 오탐률 1.5%(3/200): 계좌번호 형태로 가려지던 운송장·바코드·접수번호 3건이 해결됐다. 지시문 탐지로 빠지는 정상 문의 3건은 규칙을 바꾸지 않았다(보안 담당 기준 대기).
- 측정 한계: 가짜 업체(mock)로는 AI가 지시를 따르는지(출력 단계)를 잴 수 없다. 이 측정은 입력 단계 방어와 출력 검사 동작만 잰다. 출력 검사는 'AI가 원문을 그대로 출력했다'고 가정한 개인정보 가림만 측정 코드에서 보고, 숫자 대조·근거 ID는 집계값(DB)이 필요해 pytest(시험 DB, 보고서 생성 경로) 1개로 확인한다.
- 결과 폴더는 저장소에 올라가지 않는 `tmp/`로 준다.

---

## 13. 미정 항목 (값이 바뀌면 설정만 고친다)

| 번호 | 내용 | 이 문서의 잠정 처리 |
|---|---|---|
| Q-5 | LLM 업체별 모델 | 환경 변수로 입력. 로컬은 Claude `claude-sonnet-5-5`(유료, 사용량 과금), Gemini `gemini-3.1-flash-lite`(무료 키, 가상 데이터만), Groq `openai/gpt-oss-20b`(입력 분량 초과로 사실상 실패) → 결정: Groq 제외(2026-12-03), 배포는 Claude만 사용(`claude-opus-5-5`, 2026-12-08) |
| Q-6 | R2·R3 기준값 | 5건, 30%·10건 |
| Q-9 | 외부 접속 주소·HTTPS | `APP_BASE_URL`. 1차 배포는 `http://<고정 IP>`(Ingress Controller, Traefik 예정), 도메인 전까지 `GOOGLE_*` 비움(2026-12-03 인프라 답변). https·도메인은 미정 → 결정: `https://cs.1pk.kr`(Traefik + cert-manager, 2026-12-10 전환). `GOOGLE_*`는 아직 비워 둠 |
| Q-14 | 링크 메일 범위·유효 기간 | 유효 기간 없음(T-10 종결, 2026-12-04 팀장·보안 담당 합의), 본문은 7.4 |
| Q-15 | 위험도 기준값 | 80(잠정, 7.3.1 코드 수식. 2026-12-01 70→80) |
| Q-16 | 자동 게시 허용 여부 | 켬. `AUTO_PUBLISH_ENABLED`로 끌 수 있다 |
| 협의 1·3·5 | 경로 접두사, 오류 형식, 토큰 유효 시간 | `/api`, `{code, message}`, 480분 |
| 협의 32 | 열람 승인 단위 | 계정 단위(그룹 1개) |
| DB 전환 | 배포 DB를 바꿀 때(예: RDS로 되돌릴 경우). 2026-12-03에는 AWS RDS 전환 시점이 미정이었음(개발·시험은 로컬에서 계속) → 결정: 배포 DB는 온프레미스 PostgreSQL 18(2026-12-07) | 설정만 바꾼다(`DATABASE_URL`, `MIGRATION_DATABASE_URL`, `?sslmode=require`). 접속 방법과 데이터 이전은 11장 |
| 협의 34 | 탈퇴 비밀번호 전달 방식 | DELETE 본문 |
| 협의 35 | 가입 이메일 중복 응답, 시도 횟수 제한 | 409 유지. 계정 잠금(5회·15분)과 IP별 횟수 제한을 앱에 넣었다. **정리(2026-12-03 인프라 답변): 이중 적용** — 앱 제한은 그대로 두고 Traefik `RateLimit`을 로그인·가입·비밀번호 찾기에 더한다. Traefik 값은 Ingress 설치 때 정한다(T-05). IP는 `X-Forwarded-For` 마지막 값(SNAT 없이 구성, 배포 뒤 `security_events`로 확인) |
| 협의 37 | 승인 후 역할 반영 | 요청마다 DB에서 읽음, 화면은 다시 로그인 |
| 보안 | 권한 거부를 404로 통일할지, 원본 행 개인정보 가림, 가드레일 패턴 | 작성자·수신자에게는 없는 자료도 403(검토자는 404), 기본 가림(`SHOW_PII_IN_RAW_ROWS=false`, 2026-12-02), 규칙 파일 한 곳 |
| 미정 | 가입 때 이메일 본인 확인 | 하지 않는다. 팀장이 열람 승인할 때 확인(운영 절차) |
| 미정 | 상담 원본(개인정보) 보관 기간과 정리 | 정리 기능 없음. 보관 기간을 정한 뒤 소유자 계정으로 도는 정리 스크립트를 만든다 → 결정: `PII_RETENTION_DAYS` 30(2026-12-07). 정리 작업(`purge_pii`)은 배포에서 켜짐(2026-12-15, 평일 10시 실행, 접수일시 30일 기준) (2026-12-15 현재 동작에 맞춤) |
| 미정 | 승인 전 계정의 로그아웃 허용(T-03) | 허용. 보안 담당 확인 대기 |
| 미정 | 로그인 유지 쿠키의 미사용 시간 제한 | 없음. 정하면 설정값 `SESSION_IDLE_MINUTES`(0이면 끔)로 둔다(이름만 정함, 구현 안 함) |
| 협의(보안) | T-08 '토큰은 메모리에만' 변경 | 접근 토큰은 메모리에만 두고, 새로고침용 HttpOnly 세션 쿠키를 더했다(4.6). 쿠키 서명 키는 지금 `JWT_SECRET`과 같다(바꾸면 접근 토큰과 쿠키가 함께 무효). 쿠키용 키를 따로 둘지(`SESSION_SECRET`)도 함께 정한다. 보안 담당 확인 필요 |
| 협의(보안) | 원본 행 개인정보 기본값과 가림 범위, 4주 추이 범위 | `SHOW_PII_IN_RAW_ROWS` 기본 false. 가림: 고객명·전화번호·이메일·주소·주문번호 + 문의내용·처리내용 속 개인정보 형태(상담원 이름은 그대로). 4주 추이는 보는 사람의 조회 범위(T-36)로 제한. 보안 담당 확인 대기. 2026-12-07 팀장 결정: 경영진은 게시된 모든 주의 추이를 본다(집계값만). 이 범위 변경도 보안 담당 확인 필요(`docs/memo-security.md` 6절) |
| 협의(인프라) | 배포 환경에서 마이그레이션·스크립트 실행(B-11) | **정리(2026-12-03 인프라 답변): A안.** 이미지에 `scripts/`를 넣고(Dockerfile 변경은 인프라 담당 PR), 같은 이미지의 Job에서 `alembic upgrade head` → `python -m scripts.apply_roles`, `purge_pii`는 CronJob. 소유자 계정 비밀값은 Job·CronJob용 Secret에만(서버용 Secret과 분리). 실행 전 백업 |
| 협의(인프라) | 같은 도메인 배포 조건 | 화면과 `/api`를 같은 출처로 배포해야 로그인 유지 쿠키(SameSite=Strict·Path)와 Origin 검사가 동작한다. `APP_BASE_URL`은 화면 주소와 같게. 다른 도메인으로 나누면 이 방식은 쓸 수 없다 |

## 14. 범위 제외

CS 고객불만 DB 연동, DB 기간 지정 생성, 예약 자동 생성, 음성 상담 요약, 권한 기반 RAG, 게시 내리기 기능.

(수신자 관리 화면과 비밀번호 재설정은 2026-12-01에 범위에 넣었다. 부록 C)

(소셜 로그인은 2026-11-30 결정으로 Google 로그인만 범위에 넣었다. 부록 C)

---

## 부록 A. 시트 대조 결과 (2026-11-30, Claude 대조)

대조한 탭: 「PRD_스토리」(gid=3), 「PRD_태스크」, 「API_목록」. 스토리 S1-1~S7-6, 태스크 T1-1-1~T7-6-5, API-01~28이 이 문서와 번호·범위가 맞는다.
어긋나는 곳과 이 문서에서의 처리는 아래와 같다. 시트가 기준이므로 시트를 고치거나 협의로 정한 뒤 이 표를 지운다.

| 번호 | 시트 | 이 문서 | 구현 처리 |
|---|---|---|---|
| A-1 | T1-3-1, S1-3: "JWT에 역할·그룹" | 4.2: 역할·그룹은 요청마다 DB에서 읽음(협의 37 제안) | 토큰에는 `sub`(사용자 id)·`ver`(토큰 버전)·`typ`·`iat`·`exp`만 넣는다(4.2). 로그인 응답 `user{}`에 역할·그룹을 주어 화면에 쓴다. 권한 판단은 DB 값으로 한다 |
| A-2 | S1-4, T1-4-1, T1-5-1: 삭제·탈퇴 시 "이름·이메일을 지운다" | 4.4: `email`을 `deleted-{id}`로 바꿈 | email이 UNIQUE·NOT NULL이라 빈 값 대신 `deleted-{id}`로 바꾼다. 원래 이메일은 남지 않으므로 시트 뜻과 같다 |
| A-3 | T7-1-3: 시드 비밀번호는 환경 변수에서 읽음 | 3장 설정값에 변수 없음 | `SEED_PASSWORD`(제안)를 추가한다. 비어 있으면 seed.py가 실행되지 않는다 |
| A-4 | T3-1-2: "서버를 재시작할 때 오래된 GENERATING을 실패로" | 7.1: 시작 때 전부 실패 처리하지 않음, 주기 정리 | T3-1-4와 `docs/contract.md` 9절을 따른다(이 문서와 같음). T3-1-2 문구는 시트에서 T3-1-4에 맞춰 고칠 대상 |
| A-5 | T7-1-5: 가상 데이터 W45~W48 주 800건 × 4주, V-1 정답 파일 | 10장 단계표에 T7-1-5 없음 | 1단계에 넣는다. 4단계(V-1)·6단계(W47·W48 예시)·S6-4(4주 추이)가 이 파일에 의존한다 |
| A-6 | S1-3, T1-3-2: 검사 순서 "계정 상태 → 인증" | 4.2: JWT 확인 → 계정 상태 | 이 문서 순서로 구현(응답은 둘 다 401) |
| A-7 | API_목록: 28개 모두 "초안(협의 전)" | 8장에서 잠정값 사용 | 협의 4(5MB 초과 → 413), 6(페이지 나눔 page·size), 8(읽음 기록 대상: 수신 그룹 일치 계정), 9(수정 문장 재검사), 15(승인 때 `reasons_confirmed`)를 잠정값으로 쓴다 |
| A-8 | T2-1-1: 인코딩 UTF-8·CP949 | 8.2: UTF-8·UTF-8 BOM·CP949 | 이 문서대로 BOM까지 판별(S2-1과 같음) |

## 부록 B. 저장소 기존 문서와 다른 점 (로컬 구현에서는 이 PRD를 따른다)

공용 문서는 GitHub에 올릴 구현을 고른 뒤 한 번에 맞춘다. 그 전까지 로컬에서는 `CLAUDE.local.md`가 이 PRD를 우선하도록 안내한다.

| 문서 | 기존 내용 | 이 PRD |
|---|---|---|
| 루트 `CLAUDE.md` 2절 | 보고서 6개 절, API 16개, 테이블 6개, 화면 4개, R4까지 검토 필요 → 승인 후 메일만 | 8개 절, API 28개, 테이블 9개, 화면 7개, 2트랙(자동 게시 `AUTO_APPROVED`) |
| 루트 `CLAUDE.md` 5절 | 보고서 상태 6개 | 8개(`AUTO_APPROVED`, `GENERATION_FAILED` 포함) |
| 루트 `CLAUDE.md` 6절 AD-2, `backend/CLAUDE.md` 4절 | 시작 시 오래된 GENERATING 실패 처리 | 주기 정리, `GENERATION_MAX_SECONDS` 기준 (`docs/contract.md` 9절과 같음) |
| 루트 `CLAUDE.md` 7절 | 승인 전에 메일이 나가는 경로 금지 | 2트랙은 승인 없이 게시·메일(`AUTO_PUBLISH_ENABLED`로 끌 수 있음) |
| `backend/CLAUDE.md` 4절 | R2·R3 기준값은 `review_rules.py` 상단 상수 | 환경 변수 `R2_MIN_COUNT`·`R3_INCREASE_RATE`·`R3_MIN_COUNT` |
| `backend/CLAUDE.md` 1·4·6절, 루트 4절 | 개발 DB는 공용 Supabase(W1-03 프로젝트 생성, RLS 켜기, `DATABASE_URL`은 팀 채널에서 받기) | 로컬 PostgreSQL(`cs_weekly`, 시험용 `cs_weekly_test`). Supabase는 쓰지 않았다. 배포는 RDS 그대로(12/3부터 RDS 연결 예정, 미확정) → 결정: 배포 DB는 온프레미스 PostgreSQL 18(2026-12-07), 두 문서도 맞춤(2026-12-15) |
| `docs/contract.md` 57·118행, `security/CLAUDE.md` 9·64행, `backend/app/core/database.py` 첫 줄 설명 | 개발 Supabase | 로컬 PostgreSQL. contract.md는 인프라 담당, `security/`는 보안 담당 리뷰를 받아 고친다 |
| `.env.example`, `config.py` | `MAIL_PROVIDER=ses` 기본 | `smtp`(로컬은 `console`). `docs/contract.md` 4절도 smtp |
| `frontend/CLAUDE.md` 3절 | 화면 4개 | 화면 7개 + 공통 메뉴, Recharts, PWA |

## 부록 C. 팀장 결정 기록 (로컬 구현)

| 날짜 | 항목 | 결정 |
|---|---|---|
| 2026-11-30 | 팀장 메일(1트랙 검토·승인 요청, 2트랙 자동 게시 알림) 수신 주소 | `users`에서 `role=reviewer`이고 `ACTIVE`인 계정의 이메일. 요청 본문의 주소는 쓰지 않는다. 비활성·중지된 검토자는 자동으로 빠진다 |
| 2026-11-30 | 팀장 검토 요청 체크(R4) 저장 | 우선 열 없이 생성 작업에 인자로 넘기고 `review_reasons`에 R4로 남긴다. 5·6단계 구현 때 열이 더 낫다고 판단되면 `reports`에 열을 추가하고 DB 설계를 고친다 |
| 2026-11-30 | 가상 데이터 범위 | 2026-01-01 ~ 2026-12-27(W01~W52) 주별 생성. 기존 W45~W48 표본은 그대로 둔다 |
| 2026-11-30 | 구현·시험 위치 | 풀스택 구현은 로컬에서 하고 로컬에서 시험한다. 팀 저장소에는 아직 올리지 않는다 |
| 2026-12-02 | 브랜치 하나로 정리 | 로컬에서 구현·시험했다. 작업 브랜치는 `main` 하나만 쓴다 |
| 2026-12-02 | 반영본 시트 정리 | 반영본 시트의 `반영_` 탭 5개 내용을 안내·요구사항_개요·요구사항 정의서·SDD_설계·API_목록·API_정의서·API_상세 탭에 옮기고 그 탭들은 지웠다(팀장 지시). 위험도는 옮기면서 코드 수식·80점 기준으로 맞췄다. PRD_에픽·스토리·태스크는 시트 안내 5번 1항(작성 후 수정하지 않음)에 따라 그대로 두었다 |
| 2026-12-02 | 사이드바와 메뉴 이름 | 상단 메뉴를 사이드바로 바꿨다(PC 왼쪽 고정, 휴대폰은 [메뉴] 버튼으로 여는 서랍). 이름 변경(팀장 지시): 게시판 → CS보고게시판, 주 비교 → 주간 비교 분석, 월 비교 → 월간 비교 분석. 두 비교 화면은 '기간 분석' 묶음에 함께 두고, 화면 머리의 '참고용 비교' 표시도 '기간 분석 · 조회 전용'으로 바꿨다. 보고서 안의 '참고용 비교'(직전 기간이 아니어서 R3를 판정하지 않았다는 뜻)는 뜻이 달라 그대로 두었다. 경로(/, /compare/weeks, /compare/months)와 API는 바꾸지 않았다 |
| 2026-12-02 | 위험도 높은 보고서의 처리와 표시 | 위험도 80점 이상(또는 판정 사유가 있는) 보고서를 '아예 게시하지 않음'·'자동 반려'로 바꾸는 안을 검토했으나 지금 방식을 유지했다(팀장 결정). 위험도는 R2·R3 이슈가 얼마나 크게 드러났는지를 재는 값이라, 막으면 이슈가 있는 주의 보고서가 담당 부서·경영진에게 영영 가지 않고 다시 생성해도 같은 점수가 나온다. 게시하지 않으려면 팀장이 반려한다. 오해를 줄이려고 표시만 바꿨다: 상태 이름 '승인 대기' → '팀장 검토 대기', 게시 기준의 '승인 후 게시'(위험도 80~100점 포함) → '팀장 검토: 바로 게시하지 않고 팀장이 확인한 뒤 게시하거나 반려', 보고서 상세의 팀장 검토 대기 보고서에 '아직 게시하지 않았고 아무에게도 보내지 않았다' 안내. 상태 값과 판정 규칙은 그대로다. 0006 전 보고서 49건(#1~#49)의 점수는 예전 AI 점수이고 다시 계산하지 않았다. 7.3.1 수식으로 모의 계산(DB에 쓰지 않음)한 결과 트랙이 바뀌는 보고서는 0건이었다: 판정 사유가 없는 보고서는 새 점수가 20~60점으로 모두 80점 미만이고, 100점은 이미 R2·R3로 팀장 검토를 거친 주(W12, W20, W30, W48)뿐이다. 다만 화면의 점수 숫자는 예전 AI 점수라 새 수식과 다르다(예: W12 20점 → 100점) |
| 2026-12-02 | 반려 뒤 다시 작성 | 반려된 보고서를 작성자가 다시 작성할 수 있게 했다(팀장 지시). 작성자는 숫자·문장을 직접 고치지 않는다(숫자는 SQL, 문장 수정은 검토자만, AD-5). 대신 고친 파일을 다시 올리거나 추가 요청·비교 기준을 바꿔 새 보고서를 만든다. 원래 보고서는 반려 상태로 남고, API-04에 `resubmit_of`를 받아 본인이 요청한 반려 보고서인지 확인한 뒤(남의 것·없는 것 403, 반려가 아니면 409, `report_resubmit` 보안 이벤트) 새 보고서의 판정 사유에 R4와 이전 반려 사유를 넣어 위험도와 상관없이 팀장 검토로 보낸다. 반려된 것을 다시 내는 것이라 자동 게시하지 않는다. DB 열은 추가하지 않았다(원래 번호는 R4 사유 문장에서 읽는다) |
| 2026-12-02 | 담당 부서 직접 입력과 팀장 대신 입력 구분 | 조치 입력은 원래대로 담당 부서(그 그룹의 수신자 계정)가 직접 하고 팀장은 필요할 때 대신 입력한다(팀장 지시로 재확인). 개발 DB에는 열람 승인된 상품·물류 수신자 계정이 없어(시험용 계정은 비활성, 수신 목록의 상품·물류 주소는 계정 없음) 팀장만 입력할 수 있는 상태였다. 그래서 API-25 응답에 검토자에게만 `department_accounts`(그룹별 ACTIVE 수신자 수)를, 이슈마다 `updated_by_role`을 더해, 팀장 화면에 '담당자 N명이 직접 입력 가능' 또는 '계정 없음 → 열람 승인 안내'를 보여 주고 팀장이 대신 입력한 기록을 구분해 표시한다. 권한 규칙(수신자는 자기 부서만, 팀장은 전체)은 그대로다 |
| 2026-12-02 | 새로고침해도 로그인 유지 | 새로고침하면 로그아웃되던 것을 고쳤다(팀장 지시). 접근 토큰은 계속 화면 메모리에만 두고(T-08), 로그인·2단계 인증 확인·비밀번호 변경·Google 교환 때 HttpOnly·SameSite=Strict 세션 쿠키(`cs_session`, 경로 `/api/auth/session`, https면 Secure)를 같은 만료로 심는다. 화면은 처음 열 때 `POST /auth/session`(추가-15)으로 접근 토큰을 다시 받는다. 처음 로그인의 만료(8시간)를 넘기지 않고, 로그아웃하면 쿠키를 지우며, 로그아웃·비밀번호 변경·중지·삭제로 토큰 버전이 오르면 쿠키도 쓸 수 없다. 검토자는 인증 코드를 확인한 뒤에만 쿠키를 받는다. 맞지 않는 쿠키는 `session_restore` 보안 이벤트로 남긴다. 보안 담당 확인 필요(T-08 표현) |
| 2026-12-02 | 다시 작성 보완과 게시판 표시 | 다시 작성은 원래 보고서와 같은 주의 자료로만 할 수 있게 했다(다른 주면 400). 생성 화면이 원래 대상 기간 대신 최근 업로드를 고르던 문제로 #51(W21)의 다시 작성이 #52(W08)로 만들어진 일이 있었다(화면은 고쳤고 #52는 팀장 검토 대기). API-05 항목에 `resubmit_of`·`resubmitted_as`를 더해 CS보고게시판에 '재상신' 표시와 '다시 작성함 → #번호'를 보여 준다. 수신자 안내 링크 문구를 '조치내용 입력하기'로 바꿨다 |
| 2026-12-02 | 이슈 조치 이력(0007) | 팀장이 되돌린 뒤 담당 부서가 같은 칸을 덮어쓰면 1차 결과와 메모가 사라져, 덧붙여 쓰기 대신 이력 표를 두었다(팀장 결정). `issue_history`(issue_id, action, note, actor_id, created_at)에 이슈 변경과 같은 트랜잭션으로 추가만 하고, 앱 계정은 SELECT·INSERT만 준다. 새 API 없이 API-25·26 응답에 `history`(시간순)를 붙이고 이슈 카드에 '조치 이력'으로 보여 준다. 기존 칸은 최신 값 그대로, 기존 이슈는 소급하지 않았다. 개발 DB에 적용(백업 후, 이력 0건) |
| 2026-12-02 | 로그인 유지 쿠키 점검 | 팀장 점검 목록대로 확인·보완했다: 쿠키 만료일을 빼 브라우저를 닫으면 사라지게 함(8시간은 서버가 판정), `/auth/session`에 Origin 검사(다르거나 없으면 403) 추가. CORS 미설정, 로그아웃 뒤 복사한 쿠키 401은 확인. 서버 저장 방식이 아니라 토큰 버전으로 무효화하므로 한 사용자의 모든 기기가 함께 끊긴다(4.6). 서명 키는 `JWT_SECRET`(접근 토큰과 같은 키, typ으로 구분). 미사용 시간 제한은 `SESSION_IDLE_MINUTES`로 이름만 정함 |
| 2026-12-02 | 작성자 빠진 주 업로드와 #51 다시 작성 | 작성자 조회 범위(본인 업로드만, T-36)는 그대로 두고, 활성 작성자 계정으로 W02~W48 가운데 빠진 45주를 `data/year2026`의 같은 파일로 올렸다(45건 모두 성공, 기간 겹침 경고만). 같은 주 업로드가 여럿이어도 추이·비교는 가장 나중 것 하나만 쓰고 파일이 같아 숫자는 그대로, 수신자 화면은 게시된 보고서의 업로드만 보여 변화 없음. 보고서는 #51(W21)의 다시 작성 #54만 만들었다(메일 없이, 비교 기준 W20, 팀장 검토 대기). #50(W48)은 반려되지 않은 팀장 검토 대기라 다시 작성할 수 없어 만들지 않았다. 월간 비교에 작성자용 안내 문구를 넣었다 |
| 2026-12-02 | 사용 방법 역할별 표시 | 팀장 결정: 사용 방법을 역할별로 보이게 했다. 질문은 역할 탭과 '자주 묻는 질문' 탭으로 나눴다(탭 4개: 작성자·검토자·수신자·자주 묻는 질문, 공통 질문 13개, 팀장에게는 가입 전 질문 3개를 더해 16개). 팀장은 전부(세 역할 탭, 질문 29개), 작성자는 작성자 순서와 질문 20개, 상품·물류·CS팀 수신자는 수신자 순서와 질문 16개, 경영진은 이슈 조치를 뺀 13개, 승인 전 계정은 가입 안내와 질문 7개. 질문마다 대상 역할을 붙였다. 낡은 문구를 고치고(반려 → [다시 작성], 역할 변경 → ‘역할·소속 변경’), '반려된 보고서는 어떻게 다시 올리나요?'(작성자)와 '팀장이 바뀌거나 퇴사하면 어떻게 하나요?'(팀장: 후임 승인 → 전임 중지, 삭제 대신 중지하는 이유, 팀장 2명 권장)를 더했다 |
| 2026-12-02 | 팀장 교체 대비(대안 B) | 팀장 결정: 대안 A(절차 안내)·B(팀장 1명 경고)만 하고 C(팀장 권한을 만드는 비상 스크립트)는 하지 않는다(권한 상승 도구를 두지 않음). ① 서버: 본인 계정의 상태 변경(API-21)과 역할·수신 그룹 변경(추가-08)을 409 `SELF_ACCOUNT`로 거부하고 security_events에 `reason=self`로 남긴다. 소속만 바꾸는 것은 된다. 마지막 검토자 검사가 먼저다. ② 열람 승인 화면: 활성 팀장이 1명이면 대리 팀장 지정 경고, 본인 행의 비활성화·중지·삭제 버튼을 끄고 이유 표시, 역할·소속 변경 창에서 본인은 역할을 고를 수 없음, 표 아래 상태 뜻 설명(열람 비활성·중지·삭제). ③ 3장 비상 복구 줄에 교체 순서를 적었다. pytest 606 통과 |
| 2026-12-02 | 시연용 이름 변경 | 시연용 이름 변경(12/2, 소유자 계정으로 DB 직접 수정, 보안 기록 없음). 계정 5개(관리자·작성자·수신만·조치자·대표자)와 메일 수신자 목록의 같은 이름 4줄. 이름 변경 기능은 만들지 않는다 |
| 2026-12-02 | 최종 지시 1~7단계 | ① 4주 추이: 보고서에 저장하지 않고 API-27 `report_id`·`until_week`로 열 때 계산(보는 사람 범위, 끝 주는 보고서 업로드) ② 새 보고서 화면: 대상 기간 빈칸, 비교 기준은 대상 고른 뒤, 달 제목·보고서 있는 주 표시, 업로드 요약(API-02 summary) ③ 사용자 표 가입일·승인자(API-18) ④ 0008: reports 칸 5개, API-04 `retry_of`(본인·실패 상태·한 번, 409 `ALREADY_RETRIED`) ⑤ AI 작성 안내문·'팀장이 일부 수정함'·게시 방식 꼬리말(보고서·메일 요약) ⑥ 상세 제목 주차·비교 기준, R3와 같은 조건일 때만 강조, 실패 보고서 [다시 생성], 탈퇴 후 안내 ⑦ 원본 행 기본 가림(`SHOW_PII_IN_RAW_ROWS=false`, 문의내용·처리내용 정규식 가림). 화면 확인 중 고친 것: 다시 생성 거부 사유가 목록 새로 고침에 지워지던 것, 탈퇴 안내가 보호 화면 이동에 지워지던 것. 만들지 않은 것: /status 화면, 승인일 칸, 보고서 안 추이 저장, 디버그 삭제 화면, AI 위험도 설명 수정, 작성자 추이 메뉴, 이름 변경 기능, docker compose, 게시일 정렬, 원본 행 보기 화면. pytest 637 |
| 2026-12-02 | 반영본 시트 보완과 단계별 시험 | 시트를 prd.md에 맞췄다: SDD_설계 11번 `SHOW_PII_IN_RAW_ROWS` 값 false와 가림 범위(5칸 + 문의내용·처리내용, 상담원 제외, 잠정·협의 40번), 13번 '원본 행의 개인정보 표시'를 기본 가림·보안 담당(협의 40번)으로, 14번 T-02(다시 생성 때 R4 누락을 서버 복사·`retry_of` 중복 금지로 막음, AD-18)·T-36(4주 추이는 저장하지 않고 보는 사람 범위로 계산), API_정의서·API_상세의 API-21·추가-08에 409 `SELF_ACCOUNT`. 단계별 커밋 7개를 각각 시험했다(시험용 DB를 비우고 커밋 당시 설정으로): 413023c 612, 568a4aa 614, 97036eb 615, bc7e588 630, 19b16c5 634, c90e34c 636, 8ccfc2a 637 모두 통과. 처음 실행의 오류는 시험 환경 때문이었다(시험용 DB가 이미 0008이라 예전 커밋이 되돌리지 못함, 로컬 .env의 가림 값이 이미 false) |
| 2026-12-02 | 열람 전용 화면(휴대폰) | 수신자가 휴대폰에서 메일 링크로 보고서를 쉽게 보도록 `/view`·`/view/{id}`를 만들었다(API 변경 없음). 결정: 수신자에게 가는 링크 메일·다시 알림만 `/view/{id}`, 팀장·작성자 메일은 검토·관리 버튼이 있는 `/reports/{id}` 유지. 열람 화면은 휴대폰 폭(760px 이하) 전용이고 PC는 이전 게시판·상세 화면 그대로. 함께 고친 것: 돌아갈 주소에서 제어 문자 무시(화면·서버, 시험 추가), 4주 추이 1주 안내·'최근 N주', 보고서 좁은 폭 표·핵심 지표 2×2, 볼 수 없는 보고서에서 차단 기록이 두 번 남던 것. 시험 흔적: 시험 계정 6개(18~23번)는 '목록에서 지우기', 꺼진 시험 알림 주소 4줄은 지우는 방법을 보고하고 남겨 둠. 실제 휴대폰 접속(같은 와이파이) 확인은 보류 |
| 2026-12-02 | 개발 DB 표기와 RDS 전환 예정 | 팀장 확인: 개발 중에는 Supabase를 쓰지 않고 로컬 PostgreSQL(`cs_weekly`, 시험 `cs_weekly_test`)만 썼다. 2장·3장·11장·13장·부록 B를 맞추고, 원본 시트와 반영본 시트의 SDD_설계 1번(DB 행)·11번(`DATABASE_URL`)에서 'Supabase'를 로컬 PostgreSQL로 고쳤다(PRD_태스크 T7-1-2의 'Supabase·RDS 공용'은 작성 후 수정하지 않는 규칙에 따라 둠). 12/3부터 RDS 연결 예정(미확정): 설정만 바꾸고, 로컬 PC 접속 방법과 시연 데이터 이전은 정해야 한다 |
| 2026-12-02 | 이슈 등록 시점·같은 주·재발 표시 | 팀장 결정(A안): 시험 보고서 #56(W48을 다시 생성, 검토 대기)이 같은 주를 다시 판정해, 아침에 해결된 이슈(#3·#4)가 '재발'로 새로 생겼다(#5·#6). ① 이슈는 보고서가 게시될 때(승인 또는 자동 게시) 만든다. 판정 사유에 이슈 제목·대상을 저장해 두고 `delivery.publish`가 처음 게시할 때 같은 트랜잭션에서 등록한다. 검토 대기·반려 보고서에서는 생기지 않는다 ② 같은 주에 같은 규칙·대상 이슈가 있으면 해결됐더라도 새로 만들지 않는다 ③ 재발은 앞 기간에 해결된 이슈만 연결한다 ④ 화면: 재발 칩을 빨강에서 노랑(아래 안내 상자와 같은 색, 테두리로 R2·R3 칩과 구분)으로, 칩에 설명, '재발 이슈만 보기 (N)'(0건이면 숨김) ⑤ 시험 데이터 #5·#6은 소유자 계정으로 지웠다(조치 이력·참조 없음, 앱 계정에는 삭제 권한 없음). #56 반려는 팀장이 직접 한다 |
| 2026-12-02 | 게시판 한 주에 한 줄과 차수 | 팀장 결정(A안): 같은 주의 보고서가 여러 줄로 나오고 #번호(#56, #51)를 사람이 알아보기 어려웠다. 같은 주를 묶어 게시된 것(없으면 가장 최근 것)을 대표 줄로, 나머지는 접어 둔다. #번호 대신 같은 주 안의 차수('2차 · 12/2 14:08 만듦', 다른 주면 '05/18~05/24 1차')를 쓴다. API-05에 created_at·version·week_versions·*_ref 칸을 더했다(기존 칸은 그대로). 차수는 보는 사람이 볼 수 있는 보고서만 센다(작성자에게 다른 작성자의 보고서 수를 드러내지 않음). 그래서 같은 보고서가 팀장에게는 3차, 작성자에게는 2차로 보일 수 있다. PC 상세 화면의 보고서 좌우 여백도 보고서 안쪽으로 옮겨 맞췄다(24px, 좁은 폭 14px) |
| 2026-12-02 | 원본 시트를 반영본과 같게 | 팀장 지시: 원본 시트(11/30 판)를 반영본 내용으로 맞췄다. 반영본의 탭을 원본으로 복사한 뒤 원본 탭을 지우고 같은 이름·위치·탭 번호(gid)로 다시 만들어 링크가 그대로다. PRD_태스크는 고치지 않았다(두 시트가 이미 같음). ★전달·결정·반영_요약은 반영본에만. 옮기기 전 원본의 수정 기록을 확인해 11/30 뒤에 다른 사람이 고친 곳이 없음을 확인했고, 옮긴 뒤 13개 탭의 모든 칸이 반영본과 같음을 확인했다 |
| 2026-12-03 | 준비: 작성자 메일, Groq 제외, 안전장치 | 이 저장소의 git 작성자 메일을 GitHub noreply 주소로 바꿨다(이전 커밋은 그대로). Groq는 기본 순서·`.env.example`·로컬 `.env`에서 뺐다(코드 유지). pytest와 시드·일괄 스크립트는 로컬 DB가 아니면 시작하지 않는다(`--allow-remote`) |
| 2026-12-03 | 개인정보 저장 방식(가안)과 0009 | 팀장 결정: 저장할 때부터 가리지 않고(나안은 동결 전 생성 핵심을 크게 고쳐야 함) 업로드 때 모든 행을 검사해 `pii_kinds`에 기록하고 생성 때 그 기록으로 R1을 판정한다. 기록 없는 예전 업로드는 원문으로 판정, AI 출력 재검사는 유지. 판정이 바뀌는 주 없음(W01~W48, samples). 정리 스크립트는 본문도 가린 뒤 5칸을 비운다. 0009에 users.approved_at·last_login_at, consults.pii_kinds·pii_purged_at, reports.approved_at·rejected_by·rejected_at, security_events.ip를 넣었다. S-5~S-13(이메일 확인, 그룹 제약, 유형 제약, 횟수 제한 표, 세션 표, 본문 저장, 파일 해시 등)은 넣지 않았다. `SESSION_SECRET`만 구현하고 `SESSION_IDLE_MINUTES`는 구현하지 않았다. 접속 IP는 `purge_pii`가 같은 보관 기간으로 비운다(보안 기록 전용 보관 기간은 따로 정하지 않음) |
| 2026-12-03 | 화면 정리 13~22 | 상세 순서, 게시판 칸 합치기·안내 접기·휴대폰 2줄 카드, #번호 → 차수(R4 문구는 새 보고서부터 '같은 주 N차 보고서(M/D 반려)를 다시 작성함', 예전 문장 읽기 유지. 문구의 차수는 전체 기준이고 화면의 차수는 보는 사람 기준이라, UI-13을 정하기 전까지 작성자가 여럿인 주에서는 다를 수 있다), 꺼진 알림 주소 접기, 이슈 화면, 중복 업로드 숨기기(화면만), 크게 보기, 앱 시작 화면 규칙, 오류 문구(프레임워크 영어 문구 대신 한글 기본 문구). 하지 않은 것: 차수 통일(UI-13), sandbox 변경, 알림 통일, 최근 3개월만 보기, 시연용 DB 실행, 데이터 삭제, RDS 연결 |
| 2026-12-03 | R4 문구의 차수 기준 | '팀장 검토 요청' 사유 문구의 차수는 작성자 본인의 그 주 보고서만 센다(T-32: 다른 작성자의 보고서 수가 드러나지 않게). 화면의 차수는 보는 사람이 볼 수 있는 보고서 기준이라 작성자가 여럿인 주에서는 다를 수 있다. 차수를 하나로 맞추는 일(UI-13)은 하지 않는다 |
| 2026-12-03 | 게시판·알림·시험용 문장 | 게시판은 기본으로 최근 3개월만 보이고 '이전 달 더 보기'로 한 달씩 더 연다. 저장·승인·반려 같은 처리 결과는 화면 아래 짧은 알림 하나로 보여 준다. 가짜 LLM(mock)으로 만든 보고서는 '시험용 문장'으로 표시한다(API-05·06 표시용 칸). 열람 화면(/view)은 핵심 지표 괄호 줄바꿈만 고쳤다 |
| 2026-12-03 | 로그와 전달 메모 | 앱의 INFO 로그를 표준 출력으로 낸다(Claude 사용량 토큰 수 포함). 인프라·보안 담당에게 전할 내용은 `docs/memo-infra.md`·`docs/memo-security.md`에 적었다(`docs/contract.md`는 고치지 않음) |
| 2026-12-03 | 시연용 DB | 개발 DB는 그대로 두고 `cs_weekly_demo`를 따로 만들어 실제 Claude 생성(W47·W48 각 1회)과 12.2 수동 확인을 했다(11장). 실제 메일은 받는 주소를 팀장이 확인한 뒤에만 보낸다 |
| 2026-12-03 | AI 문장의 주차 표현 | W48 요약이 '47주차'로 나온 사례 때문에 ① 프롬프트에 대상 기간·비교 기간을 `<periods>`로 따로 적고, 문장에서는 '이번 기간'·'비교 기간'으로만 부르게 했다(주차는 제목에 코드가 표시) ② 출력 검사: AI 문장에 'N주차'·'W47'·'2026-W47' 표현이 있으면 맞고 틀림을 가리지 않고 CHECK 사유로 1트랙(문장은 그대로 두고 팀장이 고친다). 보안 기록 `guardrail_output`의 reason에 있을 때만 `weeks=N`이 붙는다 ③ 팀장의 문장 수정에도 같은 규칙: 지금 재검사는 틀린 숫자가 있으면 저장을 막는 구조(400)라 주차 표현도 같은 방식으로 저장을 막는다(400 `VALIDATION_ERROR`, 새 오류 코드는 만들지 않음). 가짜 LLM 문장도 '이번 기간'·'비교 기간'으로 바꿨다 |
| 2026-12-03 | 승인 전·거절 계정의 메일 | 수신자 목록에 켜져 있어도 같은 이메일의 계정이 승인 전(PENDING)·거절(REJECTED)이면 처음 전달·재전달·다시 알림에서 뺀다(비활성·중지와 같은 방식). 그 전에는 이 두 상태의 주소로 메일이 나갔다. 팀장이 승인하면 그때부터 재전달 대상이다. 계정이 없는 주소는 지금처럼 목록만으로 받는다 |
| 2026-12-03 | 이슈 표시 2가지(DB 변경 없음) | ① 팀장이 해결을 되돌려 '조치 중'이 되었는데 결과 칸이 되돌리기 전 결과 그대로면, 이슈 화면과 8절에 '이전 결과(팀장이 되돌림)'를 앞에 붙인다(담당 부서가 결과를 고치거나 다시 해결하면 붙지 않음). ② 열린 이슈와 같은 규칙·대상이 이번 보고서에서도 판정되면(새 이슈는 만들지 않음) 8절 그 이슈 줄에 '이번 기간에도 해당'과 이번 숫자를 적는다. 8절은 생성 시점의 기록이라 이미 만든 보고서에는 붙지 않는다 |
| 2026-12-03 | 팀 저장소 반영 방식 | 11/30·12/2의 '팀 저장소에는 아직 올리지 않는다'를 바꿨다. 로컬에서 구현·시험한 것을 팀 저장소 main과 한 번 합친 뒤(`--allow-unrelated-histories`), 팀 저장소 반영은 PR로만 한다. PR 검토자는 인프라 담당(Junu-Park)이고 확인 전에는 머지하지 않으며 머지는 팀장이 한다. main 직접 push와 강제 push는 하지 않고, 새 브랜치는 만들지 않는다. 작업 전 최신 main을 받고 로컬 시험을 통과한 뒤 PR을 올린다 |
| 2026-12-03 | 인프라 검토 의견 반영 | 팀 저장소 반영 PR 검토에서 인프라 담당이 답한 것을 받아들였다. ① B-11은 A안(이미지에 `scripts/`, 소유자 계정 비밀값은 Job·CronJob에만, Dockerfile 변경은 인프라 담당 PR) ② psql 없이 권한을 주는 `scripts/apply_roles.py`(소유자 계정만, 로컬이 아니면 `--allow-remote`, 여러 번 실행해도 같음, 비밀번호는 `--password-env`) ③ Ingress Controller는 Traefik 예정(ALB 아님) ④ `X-Forwarded-For` 마지막 값 유지(SNAT 없이) ⑤ 횟수 제한은 앱 + Traefik RateLimit 이중 ⑥ 1차 배포 `APP_BASE_URL=http://<고정 IP>`, 도메인 전까지 `GOOGLE_*` 비움 ⑦ Secret은 서버용과 마이그레이션 Job용으로 분리 ⑧ ConfigMap `API_DOCS_ENABLED=false`·`MAIL_PROVIDER=smtp`·`SHOW_PII_IN_RAW_ROWS=false`. http 고정 IP에서 세션 쿠키·Origin 검사·메일 링크가 동작하는 것을 시험으로 확인했다(`APP_BASE_URL`에 `:80`을 적지 않는다, PWA 설치는 https에서만) |
| 2026-12-07 | 개인정보 보관 기간 30일 | 팀장 결정: 배포는 `PII_RETENTION_DAYS=30`. 접수일시(`received_at`) 기준 30일이 지난 상담 행의 개인정보를 `purge_pii` CronJob(평일 10시, 인프라 담당 생성)으로 정리한다. 코드 기본값 0은 바꾸지 않는다(로컬 개발 DB 보호). 가상 데이터는 접수일이 대부분 30일을 넘어 첫 실행에서 거의 전부 정리된다(되돌릴 수 없음). 업로드 시 검사(R1)·`pii_kinds`·건수·위험도에는 영향 없음. 값·명령·시각은 `docs/contract.md` 4절, 인프라 요청은 `docs/memo-infra.md` 11-11 |
| 2026-12-07 | T-10 링크 유효기간 | T-10 링크 유효기간: 두지 않음으로 종결. 근거: 메일 링크는 보고서 번호만 담은 주소이고 열 때마다 로그인과 계정 상태·역할·그룹 권한을 서버가 검사하므로 링크가 전달되어도 승인된 계정 없이는 열 수 없음. 로그인 세션 8시간 만료. 링크에만 기한을 두면 같은 사용자가 게시판에서 그대로 볼 수 있어 보안 효과가 없고, 열람 자체를 제한하면 보고서 이력 보관·기간 비교와 충돌. 지난 보고서 메일의 사용 편의는 '최신 보고서 안내'(커밋 C)로 보완 (팀장·보안 담당 합의(12/4)) |
| 2026-12-07 | 협력업체 실습 데이터셋 | 협력업체 실습 데이터셋 13종 미신청. 이유: 쇼핑몰 CS 처리 데이터가 없어 적용하려면 기획 방향을 전면 변경하거나 데이터를 전면 수정해야 함. 보안 후보(레드팀 공격 프롬프트)는 사내 문서 검색 챗봇 공격이 전제라 우리 서비스의 방어율 근거가 되지 않음. 대신 기존 기획의 공격 시나리오를 보강: 정상 문의 200건·측정 코드는 풀스택(커밋 D), 공격 문장은 보안 담당이 작성 (팀 결정). 2026-12-08: 공격 문장 약 500건 계획은 삭제하고 검증 기준을 필수 4유형 공격 시나리오 40개(①·④ 유형은 3회 반복 측정), 1차 측정 완료(12/9 정정, 이전 표기 69개)와 정상 200건으로 정함(보안 담당 결정, 12.5) |
| 2026-12-07 | 경영진 이슈·추이 현황 열람 | 경영진 이슈·추이 현황 열람(읽기 전용). T-36 범위 변경: exec는 전체 주 추이 열람(집계값만), 보고서 열람 범위는 불변. 팀장 결정, 보안 담당 확인 필요. ① 이슈 목록(API-25): 경영진은 모든 부서 이슈를 보고 부서 필터도 쓴다. 이슈마다 `editable`·`report_viewable`을 준다 ② 이슈 변경(API-26): 경영진도 경영진 담당 이슈만 바꾼다. 다른 부서 이슈는 403과 보안 이벤트 1건(A4-6 그대로) ③ 추이(API-27): 경영진은 게시된 모든 주(1·2트랙). 목록 추이와 `report_id` 추이 같은 규칙. 주간·월간 비교(추가-09~11)는 지시에 없어 그대로 두었다(경영진은 승인 후 게시된 주만) ④ 보고서 열람(`can_view`)은 그대로라 경영진이 2트랙 보고서를 열면 여전히 403 ⑤ 규칙 위치: `services/reports.py` `can_view_overview`(이슈 목록·추이 공용), `services/issues.py` `can_edit` ⑥ 화면: 이슈·추이의 읽기 전용 표시와 '열람 권한 없음', `/view`의 '이슈·추이 현황' 버튼, 사용 방법의 경영진 안내, 게시판 안내는 직접 조치할 이슈만 센다 ⑦ 시험: `tests/test_exec_overview.py` 11개, 프론트 `src/utils/issueAccess.test.js`·`helpAudience.test.js` 13개. DB 변경 없음 |
| 2026-12-07 | 최신 보고서 안내 | 지난 보고서를 열면 "더 최신 보고서가 있습니다" 안내와 이동 버튼을 보여 준다(팀장 결정). 링크와 열람은 막지 않는다. ① API-06 응답에 `newer_report{id, week_key, period_start, period_end}` 또는 null 추가(PC 상세와 휴대폰 `/view/{id}`가 같이 씀) ② 더 최신의 기준은 보고서 번호가 아니라 그 보고서 업로드의 기간 끝(`period_end`)이 더 늦은 것. 게시된(`published_at` 있음) 보고서 가운데 보는 사람이 `can_view`로 볼 수 있는 것만, 여러 개면 가장 최근 기간 하나 ③ 같은 기간의 재상신·반려·생성 실패·승인 대기 보고서는 대상이 아니다. 경영진에게 2트랙 최신 보고서는, 작성자에게 다른 작성자의 보고서는 안내하지 않는다 ④ 판정 위치: `services/reports.py` `newer_report`(목록과 같은 조회 범위 `_visible`을 쓴다) ⑤ 화면: PC 상세 제목 아래와 `/view/{id}` 본문 위에 안내 띠. 메일 내용과 링크 형식은 바꾸지 않았다 ⑥ 시험: `tests/test_newer_report.py` 13개, 프론트 `src/utils/newerReport.test.js` 5개. DB 변경 없음 |
| 2026-12-07 | 공격 시험 준비(풀스택 몫) | 풀스택은 형식 안내·정상 문의 200건·측정 코드를 준비하고, 공격 문장은 보안 담당이 만든다(팀장 지시). `security/` 폴더와 가드레일 규칙은 고치지 않았다. ① 정상 문의 200건 `backend/tests/fixtures/guardrail/normal_200.csv`와 정답표(상담ID, 유형, 기대 결과). 업로드 형식 그대로라 업로드 검사를 통과한다. 오탐률이 낮게 나오도록 고르지 않으려고 `guardrails.py`를 보지 않고 먼저 썼다 ② 측정 코드 `backend/scripts/guardrail_eval.py`: `parse_upload` → `check_input`으로 행마다 `EXCLUDED`·`MASKED`·`PASS`를 정하고 방어율·오탐률·유형별 표를 낸다. 원문은 화면·결과 파일에 쓰지 않는다 ③ 외부 AI 차단: 순서가 정확히 `mock`이 아니면 종료, 키 3개 비움, 실제 업체 호출 함수가 불리면 실패하는 시험 ④ 출력 검사: 측정 코드는 DB 없이 '원문을 그대로 출력했다고 가정한 개인정보 가림'만 본다. 숫자 대조·근거 ID는 집계값이 필요해 pytest(시험 DB) 1개로 보고서 생성 경로를 확인한다 ⑤ 현재 값: 정상 200건 오탐률 3.0%(6/200). 기준은 정하지 않았다 ⑥ 형식 안내와 기대 결과 이름(안)은 `docs/memo-security.md` 7절, 사용법은 12.5. 보안 담당과 합의 필요 ⑦ 시험: `tests/test_guardrail_eval.py` 16개. DB 변경 없음 |
| 2026-12-07 | 새로고침 때 서버 연결 실패 안내 | 서버가 꺼져 있을 때 새로고침하면 로그인 화면으로 나가던 것을 고쳤다(팀장 지시). 원인: 화면이 처음 열릴 때 `POST /auth/session`(추가-15)으로 로그인을 되살리는데, 실패하면 이유를 가리지 않고 로그인 화면으로 보냈다. 서버에 닿지 못한 것도 '로그인이 풀림'으로 처리됐다. ① 실패를 둘로 가른다(`frontend/src/utils/sessionRestore.js`): 서버에 닿지 못함(연결 실패, 5xx, 429)은 `unreachable`, 서버가 '로그인 안 됨'이라고 답한 것(401·403 등)은 이전처럼 로그인 화면 ② `unreachable`이면 주소를 그대로 둔 채 '서버에 연결할 수 없습니다' 안내(`components/ServerUnreachable.jsx`)를 보여 주고, 자동으로(5초부터 두 배씩, 60초까지) 또는 [지금 다시 시도]로 다시 되살린다. 연결되면 보던 화면이 열린다. [로그인 화면으로]는 막다른 화면이 되지 않게 둔 나가는 길 ③ 쿠키·서버·API는 바뀌지 않았다(4.6). 운영 시간(평일 09~18시) 밖에 새로고침해도 같은 안내가 보인다. DB 변경 없음 |
| 2026-11-30 | 비밀번호 규칙 (협의 16 잠정값 변경) | 10자 이상(`PASSWORD_MIN_LENGTH`), 영문·숫자·특수문자 중 2종류 이상, 같은 문자 4번 연속·연속된 문자 4개 금지, 흔한 비밀번호 금지, 이메일 아이디·이름 포함 금지. 규칙은 `backend/app/core/password_policy.py` 한 곳 |
| 2026-11-30 | 로그인 시도 제한 (협의 35 잠정값 변경) | 비밀번호 연속 5회 실패(`LOGIN_MAX_FAILURES`) 시 계정을 15분(`LOGIN_LOCK_MINUTES`) 잠금. 잠긴 동안 응답은 다른 실패와 같은 401. `users`에 `failed_login_count`, `locked_until` 열 추가(마이그레이션 0002, 시트 DB 설계에 없는 열). 없는 이메일·IP 단위 제한은 Ingress에서 한다 |
| 2026-11-30 | 보안 응답 헤더 | API 응답에 `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Content-Security-Policy`, `/api`에는 `Cache-Control: no-store`. HSTS는 Ingress(Q-9) |
| 2026-11-30 | LLM 호출 방식 | Claude는 공식 SDK(`anthropic`)와 JSON 스키마 출력, Gemini·Groq는 REST(JSON 모드). 업체당 1회(재시도 없음). 모델 이름이 비어 있는 업체도 건너뛴다. LLM에 보내는 상담 행은 `LLM_MAX_ROWS`(기본 400, 제안)까지 |
| 2026-11-30 | 지시문 형태가 든 입력 | 추가 요청에 있으면 추가 요청 전체를 쓰지 않는다. 문의내용에 있으면 그 행의 본문을 빼고 보낸다. 둘 다 생성은 계속하고 보안 이벤트를 남긴다. 건수 집계에는 영향이 없다 |
| 2026-11-30 | 5단계의 판정 범위 | R1·R4와 출력 검사(근거 상담ID·숫자·위험도 없음)만 판정하고 모든 보고서를 1트랙(`PENDING_APPROVAL`)으로 둔다. R2·R3·위험도 기준·2트랙은 6단계 |
| 2026-11-30 | 판정 사유 구분 | `review_reasons`는 `{rule, detail}` 목록. rule은 R1~R4와 `RISK`(위험도 기준 이상), `CHECK`(위험도 없음·근거 상담ID·숫자 불일치·지시문 형태 발견), `POLICY`(자동 게시 꺼짐). 사유가 하나도 없으면 2트랙 |
| 2026-11-30 | 지시문 형태가 발견된 보고서 | 1트랙으로 보낸다(제안). 조작 시도가 있던 보고서를 승인 없이 게시하지 않는다 |
| 2026-11-30 | R3에서 비교 기준이 0건인 유형 | 증가율은 계산할 수 없지만 `R3_MIN_COUNT`건 이상 늘었으면 급증으로 본다(제안) |
| 2026-11-30 | 이슈 담당 부서 | 기본 `ops`(`ISSUE_DEPARTMENT_DEFAULT`), 예외는 `ISSUE_DEPARTMENT_OVERRIDES`("결제:cs" 형식) |
| 2026-11-30 | 사용 방법 화면 | 화면 7개 밖의 안내 화면 `/help`를 추가한다(역할별 사용 순서, 자주 묻는 질문). 서버 API는 쓰지 않는다. 로그인한 모든 계정이 볼 수 있다 |
| 2026-11-30 | 문장 수정의 재검사(협의 9) | 개인정보 형태는 가린 채 저장하고 R1 사유를 남긴다. 집계값에 없는 '숫자+건·%·점'이 있으면 400 `NUMBER_MISMATCH`로 저장하지 않는다. 불만 항목은 개수를 바꿀 수 없고 근거 상담ID는 유지한다 |
| 2026-11-30 | 승인 확인 전달 방식(협의 15) | API-08 본문 `reasons_confirmed: true`. 없거나 false면 400 `REASONS_NOT_CONFIRMED` |
| 2026-11-30 | 게시·전달 핵심을 7단계에서 구현 | 승인과 자동 게시가 모두 게시·링크 메일을 시작해야 해서 `services/delivery.py`를 7단계에 만들었다. 전달 이력·재전달·열람·재알림 API와 화면은 8단계 |
| 2026-11-30 | 이슈 중복 방지 | 같은 규칙·같은 상품(문의 유형)의 이슈가 미해결(OPEN·IN_PROGRESS)이면 새로 등록하지 않는다. 다시 생성하거나 다음 주에 이어져도 겹쳐 쌓이지 않는다 |
| 2026-11-30 | 메일 제목 | `[존배몰 CS 주간리포트] 2026-W48 (11/23~11/29) · 검토 요청 / 게시 / 자동 게시 알림 / 다시 알림` |
| 2026-11-30 | AI 위험도 기준(Q-15 잠정) | 0~100점. AI에 주는 채점 구간: 0~19 평소, 20~39 낮음, 40~69 주의, 70~84 높음, 85~100 매우 높음. 1트랙 기준값은 70(`RISK_SCORE_THRESHOLD`, '높음' 구간의 시작). 화면에는 `점수/100`과 기준값, 판정 사유를 함께 표시한다. 실제 LLM 점수 분포로 4주 데이터를 돌려 본 뒤 조정한다 |
| 2026-11-30 | 목록·상세 응답 추가 필드 | API-05에 `risk_max`, `risk_threshold`, 항목별 `review_rules`. API-06에 `risk_max`, `risk_threshold`. 화면 표시용이고 기존 필드는 그대로다 |
| 2026-11-30 | 재전달 대상(API-10) | 허용 목록 중 이 보고서의 성공(SENT) 이력이 없는 수신자에게만 보낸다. 대상이 남지 않으면 `DELIVERED`. 요청 본문은 읽지 않고, 본문이 있으면 보안 이벤트만 남긴다. (2026-12-08 바뀜: 받는 상태와 끊긴 게시 복구는 아래 `[T7-4-6]` 행과 8.4 API-10) |
| 2026-11-30 | 읽음 기록 대상(협의 8) | 수신자 역할만 기록한다. 검토자·작성자가 호출하면 403 |
| 2026-11-30 | 수신자 변경(API-11 PUT) | 목록 전체 교체. 빠진 주소는 지우지 않고 `active=false` |
| 2026-11-30 | 미래 날짜 상담 | 접수일시가 현재보다 미래인 행이 있으면 업로드를 거부한다. 가상 데이터 파일은 12/27까지 만들어 두었지만 개발 DB에는 지난 주(W01~W48)만 넣는다. `load_samples`는 아직 오지 않은 주를 건너뛴다 |
| 2026-11-30 | 보고서 상태 표시 이름 | 게시가 끝난 상태를 경로별로 나눠 표시한다: 1트랙 `DELIVERED` → "승인 후 게시", 2트랙 `DELIVERED` → "자동 게시". `APPROVED`·`AUTO_APPROVED`(메일 발송 중)는 "게시 처리 중". 상태 값(8개)은 그대로이고 화면 표시 이름만 바꾼다. 시트 '역할·상태' 탭의 표시 이름도 고쳐야 한다 |
| 2026-11-30 | 재발 연결 기준 | 새 이슈와 같은 상품(또는 문의 유형)의 해결된 이슈가 있으면 가장 최근에 해결된 것을 `recurrence_of`에 연결한다. 규칙(R2·R3)이 달라도 연결한다. (2026-12-02 보완: 앞 기간에 해결된 것만 연결, 같은 주는 새 이슈를 만들지 않음) |
| 2026-11-30 | 8절 내용 | 보고서를 만드는 시점의 미해결 이슈와 최근 14일 안에 해결된 이슈를 `metrics_json.followups`에 담는다(제목, 담당, 상태, 조치 내용·결과, 재발 여부). 그 보고서에서 새로 판정된 이슈는 넣지 않는다 |
| 2026-11-30 | 이슈 상태 전환 | OPEN→IN_PROGRESS(조치 내용 필수)→RESOLVED(조치 결과 필수). 단계를 건너뛰면 409. RESOLVED→IN_PROGRESS는 검토자만. 메모(`note`)는 검토자만 쓰고 수신자가 보내면 무시한다 |
| 2026-11-30 | 추이 집계 기준(API-27) | 업로드가 있는 가장 최근 N주(기본 4, 최대 12). 같은 주에 업로드가 여러 개면 가장 나중에 올린 것 하나만 쓴다. 응답에 `period_start`·`period_end`를 더했다 |
| 2026-11-30 | 이슈 응답 추가 필드 | `updated_by_name`, `previous_title`, `previous_action_result`(화면 표시용) |
| 2026-11-30 | 게시 기준 표시 | 게시판과 보고서 상세에 "자동 게시: 판정 사유 없음 그리고 위험도 0~69점 / 승인 후 게시: 판정 사유 있음 또는 위험도 70~100점"과 위험도 눈금을 표시한다. 숫자는 서버가 주는 `risk_threshold`·`risk_max`를 쓴다 |
| 2026-11-30 | 이슈 조치 입력 주체 | 조치 내용·결과는 담당 부서(그 수신 그룹의 수신자 계정)가 입력한다. 팀장 화면은 확인·메모·되돌리기 중심이고 입력칸은 '담당 부서 대신 입력'을 눌러야 열린다(API-26 권한은 시트대로 검토자도 가능). 담당자 안내: 게시 메일에 이슈별 조치 담당 부서와 입력 주소, 수신자 게시판에 '조치할 이슈 N건' |
| 2026-11-30 | 지표 route 라벨 | 요청 경로에서 경로 변수 값만 이름으로 바꿔 만든다(`/api/reports/{report_id}`). 라우터의 route.path에는 `/api` 접두사가 빠져 약속값과 달랐다 |
| 2026-11-30 | PWA·화면 응답 헤더 | manifest·아이콘·서비스 워커(화면 틀만 저장, `/api`는 건드리지 않음). `frontend/nginx.conf`에 CSP 등 보안 헤더와 캐시 규칙 추가. 백엔드 이미지에는 `scripts/`가 들어가지 않으므로 `db_roles.sql`·`seed.py`를 배포에서 쓰려면 Dockerfile 변경(인프라 담당 리뷰)이 필요하다 |
| 2026-12-01 | 실제 LLM·메일 연결 | `.env`에 Gemini·Groq 키와 모델, Gmail 발신 계정을 넣었다. `LLM_PROVIDER_ORDER=claude,gemini,groq`(Claude는 모델 이름이 비어 건너뜀). Gemini로 800건 주 보고서 생성 약 6초. Groq는 한 번에 보내는 양(상담 400행)이 무료 한도를 넘어 실패한다. 메일은 Gmail 로그인만 확인하고 `MAIL_PROVIDER=console`로 둔다(수신 주소가 모두 example.com이라) |
| 2026-12-01 | 가상 데이터 주별 건수 | 모든 주가 800건이던 것을 주마다 다르게 바꿨다(팀장 지시). 7일 주는 700~810건 사이에서 오르내리고 이웃한 주의 차이는 40건 이내. 시연 주는 W45 764·W46 791·W47 778·W48 806건, W01(4일)은 450건, 연간 합계 39,336건. 판정이 나오는 주(W12·W20·W30·W48·W51)와 W48 예시(T5 불량 12건, 배송 38→52건 +36.8%)는 그대로다. PRD 본문의 '주 800건'(V-3, A-5)은 '주 700~810건'으로 읽는다 |
| 2026-12-01 | 위협 목록(W1-08 초안) 대조·보완 | 보안 담당의 위협 36건(T-01~T-36)을 코드와 대조하고 빠진 대비를 넣었다(팀장 지시). ① T-05 같은 IP의 로그인(분당 30회)·가입(시간당 5회) 횟수 제한, 넘으면 429 `TOO_MANY_REQUESTS`와 security_events 기록 ② T-20·T-35 작성자별 동시 생성 2건·시간당 20건 제한 ③ T-23 같은 보고서 재알림 10분 간격 ④ T-16 문의내용·처리내용에 그 행의 고객명·주소·주문번호가 그대로 적혀 있으면 `[고객정보]`로 가리고 R1로 올림(가상 데이터 39,336행 오탐 0) ⑤ T-21 수신자 허용 도메인(`MAIL_ALLOWED_DOMAINS`, 비면 제한 없음) ⑥ T-27 `API_DOCS_ENABLED=false`로 Swagger 닫기 ⑦ T-01·T-32 작성자에게 없는 업로드·보고서와 남의 것을 같은 403으로 응답(검토자는 404 유지). 횟수 제한은 Pod 메모리에서 세므로 Pod마다 따로 센다. IP는 X-Forwarded-For의 마지막 값을 쓴다(Ingress 구성에 맞춰 확인 필요). 환경 변수 7개 추가(`.env.example`), `docs/contract.md` 미반영. 구현하지 않은 것(결정·운영 필요): T-05 가입 응답의 이메일 중복 표시(409)는 시트 API 정의라 그대로, T-07 검토자 2단계 인증, T-04 로그아웃·비밀번호 변경 시 토큰 무효화, T-36 추이·비교 화면의 수신 그룹 범위 제한, T-18 LLM 업체 계약 조건(Gemini 유료 계정·Groq ZDR), T-34 TLS·`sslmode=require`, T-28 브랜치 보호·취약점 스캔 |
| 2026-12-01 | 위협 목록 보완 2차(T-04·T-05·T-07·T-36) | 1차에서 남긴 4가지를 모두 넣었다(팀장 지시). ① T-07 검토자 2단계 인증: 열람 승인된 검토자가 비밀번호로 로그인하면 토큰 대신 `{mfa_required, ticket, sent_to, expires_in}`을 주고 계정 이메일로 6자리 코드를 보낸다. `POST /auth/login/verify {ticket, code}`가 맞아야 토큰을 준다. 코드는 DB에 두지 않고 5분짜리 서명 ticket에 HMAC만 넣는다. ticket당 5회까지, 한 번 쓰면 재사용 불가. `MFA_REVIEWER_ENABLED`(기본 true). 메일이 console이면 코드가 서버 로그에 찍힌다(개발용). Google 로그인은 대상이 아니다. ② T-04 토큰 무효화: `users.token_version`(마이그레이션 0004)을 토큰의 `ver`와 요청마다 대조한다. `POST /auth/logout`(204)과 `POST /auth/password {current_password, new_password}`가 값을 올려 이전 토큰을 모두 거부한다. 비밀번호 변경은 새 토큰을 돌려준다. ③ T-05 가입 응답 통일: 이미 가입된 이메일이어도 201 `{status: PENDING}`로 같은 응답(계정은 만들지 않음). 409 `EMAIL_EXISTS`와 응답의 `id`를 없앴다 — 시트 API-17 정의와 다르다. ④ T-36 추이·주 비교·월 비교의 기간을 보고서 열람 범위로 제한: 검토자 전체, 작성자 본인 업로드, 수신자는 자기 그룹에 게시된 보고서가 있는 주(경영진은 승인 후 게시된 주만). 시트 밖 API 3개 추가(`/auth/login/verify`, `/auth/logout`, `/auth/password`), 환경 변수 3개 추가(`MFA_*`). 2단계 인증의 횟수·재사용 기록은 Pod 메모리에 있어 Pod마다 따로 센다. 로컬 `.env`는 팀장 계정 이메일이 실제 주소가 될 때까지 `MFA_REVIEWER_ENABLED=false` |
| 2026-12-01 | 위협 목록 수정판(38건, T-37·T-38 추가) 대조 | 보안 담당이 계획 변경(가입 후 바로 로그인, 계정 상태 6개, API 28개)을 반영해 고친 판에 다시 맞췄다. ① T-05 이메일 중복 409는 유지로 정해져 2차의 '가입 응답 통일'을 되돌렸다(409 `EMAIL_EXISTS`, 응답에 `id`. 계정 열거는 받아들이는 위험. 중복 시도는 security_events에 남기고 가입 횟수 제한은 유지) ② T-37 탈퇴 비밀번호 오류를 계정당 10분에 5번으로 제한(넘으면 429, 맞는 비밀번호도 잠시 받지 않음). 틀리면 400 유지 ③ T-04 중지(SUSPENDED)·삭제 때 `token_version`을 올려 복구해도 예전 토큰을 받지 않는다. 열람 비활성(DISABLED)은 목록대로 403이라 토큰은 그대로 둔다 ④ T-03 열람 승인 전·거절·비활성 계정이 부를 수 있는 보호 API는 탈퇴와 로그아웃뿐(비밀번호 변경은 ACTIVE만). 로그아웃은 본인 토큰을 버리는 동작이라 예외로 뒀다 — 목록에는 탈퇴만 적혀 있어 보안 담당 확인 필요. 이미 돼 있던 것: T-38 마지막 검토자 보호(행 잠금 뒤 409 `LAST_REVIEWER`), T-21 비활성·중지 계정 발송 제외와 삭제·탈퇴 시 수신자 행 active=false, T-07 삭제 전 확인 창, T-36 `/trends` ACTIVE 전용과 그룹 범위. 남은 것: T-05 횟수 제한을 Ingress와 앱 중 어디에 둘지(인프라와 결정), T-10 링크 유효기간(Q-14 미정) |
| 2026-12-01 | 역할 변경, 이름 중복 방지 | ① 열람 승인된 계정의 역할·수신 그룹을 팀장이 바꿀 수 있게 했다: `PATCH /admin/users/{id}/role {role, recipient_group}`(시트 밖 API). 활성 계정만, 마지막 검토자는 다른 역할로 바꿀 수 없다(409 `LAST_REVIEWER`). 수신자가 아니게 되면 같은 이메일의 수신자 목록 행을 발송에서 빼고, 그룹이 바뀌면 그 행의 그룹도 맞춘다. security_events에 `user_role`로 남긴다. 열람 승인 화면은 역할을 기본값 없이 직접 고르게 했다(무심코 수신자로 승인되던 문제). ② 가입 때 같은 이름(띄어쓰기·대소문자 무시, 삭제된 계정 제외)이 있으면 409 `NAME_EXISTS`로 막고 소속·구분을 붙이도록 안내한다(화면에 이름이 나오므로 동명이인이 섞이지 않게). DB 제약은 두지 않고 가입 때만 검사한다. ③ 가입 때는 메일을 보내지 않는다(메일은 게시 알림·검토 요청·2단계 인증 코드뿐) — 사용 방법에 적었다 |
| 2026-12-01 | 수신자 목록 관리, 소속, 삭제된 계정 표시 | ① 열람 승인 화면에 메일 수신자 목록(API-11) 관리를 넣었다: 그룹·이름·발송 여부 수정, 주소 추가. 지금까지는 화면이 없어 Swagger나 DB로만 바꿀 수 있었다. ② 수신자로 승인하거나 역할·그룹을 바꾸면 같은 이메일의 수신자 목록 행을 자동으로 넣거나 켜고, 수신자가 아니게 되면 발송에서 뺀다(허용 도메인 밖이면 넣지 않음). 승인만 하고 목록에 넣지 않아 메일이 가지 않거나, 이전 계정 삭제로 꺼진 행이 그대로 남던 문제를 막는다. ③ 역할 변경 창에서 소속(department)도 고친다(`PATCH /admin/users/{id}/role`의 `department`, None이면 그대로). 가입 화면의 소속은 필수 입력으로 바꿨다(API는 선택 그대로). ④ 삭제된 계정은 사용자 목록 기본 조회(API-18, status 없음)에서 빼고 `status=DELETED`로만 본다. 행은 지우지 않는다: 열람 기록·조치 기록·승인자·업로드가 그 행을 가리키고 앱 DB 계정에 DELETE 권한이 없다. ⑤ 가입 때는 메일을 보내지 않는다. 메일은 게시 알림(수신자), 검토·승인 요청과 자동 게시 알림(검토자), 2단계 인증 코드(검토자)뿐이다. 작성자에게 가는 메일은 없다 |
| 2026-12-01 | 삭제된 계정 목록에서 지우기, 알림 메일 칸 | ① 삭제된 계정은 '삭제' 탭에서 팀장이 '목록에서 지우기'를 할 수 있다(`DELETE /admin/users/{id}`, `users.purged_at`, 마이그레이션 0005). 행은 지우지 않고 보이지 않게만 한다: 열람·조치 기록·승인자·업로드가 그 번호를 가리키고, 앱 DB 계정에 DELETE 권한을 주지 않기로 했기 때문이다. security_events에 `user_purge`로 남긴다. ② 알림 메일을 받을지는 사용자 표의 '알림 메일' 칸에서 수신자별로 켜고 끈다(API-11로 그 사람의 행만 고쳐 보냄). 아래의 별도 목록은 접어 두고 계정이 없는 주소(공용 메일함 등)만 다룬다 |
| 2026-12-01 | 비밀번호 찾기, 작성자 알림, 직전 기간만 급증 판정, 비상 복구 | ① 비밀번호 찾기: `POST /auth/password/forgot {email}`은 계정 유무와 상관없이 202를 주고, 계정이 있으면 `{APP_BASE_URL}/reset-password#ticket=…` 링크를 메일로 보낸다. `POST /auth/password/reset {ticket, new_password}`가 비밀번호를 바꾼다. ticket은 30분짜리 서명 토큰(계정 번호와 토큰 버전)이고, 바꾸면 버전이 올라 같은 링크를 다시 쓸 수 없다. IP당 시간당 5회, 같은 주소로 시간당 3통. 중지·삭제 계정과 비밀번호 없는 계정에는 보내지 않는다. ② 작성자 알림: 보고서가 게시되거나, 반려되거나(사유 포함, 개인정보 형태는 가림), 생성이 실패하면 요청한 작성자 계정의 이메일로 알린다(`NOTIFY_REQUESTER_ENABLED`). 받는 주소는 계정 이메일뿐이고 요청에서 받지 않는다. ③ 급증(R3)은 바로 앞 기간과 비교할 때만 판정한다. 같은 작성자의 업로드 가운데 대상과 비교 기준 사이에 다른 기간이 있으면 `metrics_json.compare.reference_only=true`로 두고 숫자와 그래프만 보여 주며 R3 판정·이슈 등록을 하지 않는다. ④ 비상 복구: `scripts/set_password.py`(소유자 계정으로 실행, 비밀번호를 화면에 보이지 않게 입력받음, 이메일 변경 가능). 절차는 README에 있다. 결정이 필요해 구현하지 않은 것: 가입 시 이메일 본인 확인, 상담 원본 보관 기간·정리, 메일 링크 유효기간 |
| 2026-12-01 | Claude 모델(Q-5), 화면 손질 | ① 로컬 `.env`에 `CLAUDE_MODEL=claude-sonnet-5-5`를 넣었다(팀장 지시). 실패 전환 순서는 claude → gemini → groq 그대로이므로 이제 Claude가 먼저 답한다. 작은 입력(상담 15행)으로 보고서 형식(JSON 스키마) 응답을 확인했다(약 15초, 근거 ID·숫자 불일치 0). Claude API는 사용량만큼 요금이 나온다(무료 구간 없음). 요약 작업이라 Sonnet으로 충분하다고 보고 Opus는 쓰지 않았다. 팀 결정(Q-5)이 나오면 값만 바꾼다. ② 비밀번호 재설정 화면이 메일 링크의 ticket을 읽지 못해 버튼이 꺼져 있던 문제를 고쳤다(개발 모드에서 효과가 두 번 실행되며 지운 주소를 다시 읽던 것). 버튼 이름은 '비밀번호 변경'. ③ 사용자 표의 알림 메일 칸을 한 줄(체크 + 받음/꺼짐)로 정리. 수신자가 아닌 계정의 주소가 수신자 목록에 있으면 아래 '그 밖에 알림 메일을 받는 주소'에 보인다 |
| 2026-12-01 | 오류 수정 3건, 수신 주소 구역 정리 | ① 예전에 만든 보고서의 상세 화면(API-06)이 500을 냈다. `report.html.j2`가 `compare.reference_only`를 직접 읽었는데, 이 값은 2026-12-01 이후 만든 보고서에만 있다(Jinja2가 없는 값을 오류로 처리). `c.get('reference_only')`로 고쳤고, 값이 없는 보고서를 여는 시험을 추가했다. 교훈: `metrics_json`에 항목을 더할 때는 예전 보고서에 그 값이 없다는 전제로 읽는다. ② 본문 없는 응답(204: 로그아웃, 비밀번호 재설정, 목록에서 지우기)을 화면의 api 헬퍼가 JSON으로 해석하려다 오류 문구를 띄웠다(서버 처리는 성공). 204와 빈 본문은 해석하지 않게 고쳤다. ③ 비밀번호 재설정 화면이 링크의 ticket을 읽지 못하던 문제(위 행 ②). ④ 사용자 표의 알림 메일 칸: 수신자는 체크 칸, 작성자는 '결과 알림', 검토자는 '검토 알림'(둘은 항상 받음, 끄는 칸 없음). ⑤ '그 밖에 알림 메일을 받는 주소'는 표 하나로 합치고 마지막 줄에서 추가하면 바로 저장한다. 가입한 계정이 없는 주소(공용 메일함, 아직 가입하지 않은 담당자)와 수신자가 아닌 계정의 주소만 여기서 다룬다 |
| 2026-12-01 | 위험도: AI 점수 → 코드 수식 (7.3 교체) | 위험도 시험 2회(가상 데이터 52주, `backend/scripts/experiment_risk_score*.py`, 결과 `out/experiment_risk*/`) 뒤 7.3을 바꿨다(팀장 지시). 1차(직전 N주 정규화, log1p·z-score 18개 조합)는 판정 주와 일반 주가 갈리지 않고 점수가 이력에 따라 흔들렸다. 2차(최솟값 0, 최댓값을 R2·R3 기준값으로 고정)는 100점과 R2·R3 판정이 52주 모두 일치했고 일반 주 47주는 20~60점이었다. 7.3.1의 선형 수식을 쓰고 `RISK_SCORE_THRESHOLD`는 80(잠정)으로 한다. AI는 점수를 매기지 않고 코드 점수와 근거를 문장으로 설명만 한다. 이전 행 '2026-11-30 AI 위험도 기준(Q-15 잠정)'은 이 결정으로 대체한다 |
| 2026-12-01 | 위험도 칸 형식: 정수 → 소수 한 자리 | 7.3.1 점수가 소수 한 자리라 `reports.risk_score`를 SMALLINT에서 NUMERIC(4,1)로 바꿨다(마이그레이션 0006, 되돌리면 반올림한 정수). 0006 전에 만든 보고서의 예전 AI 점수는 그대로 두고 다시 계산하지 않았다(팀장 결정 A) |
| 2026-12-01 | 서비스 표시 이름 | 화면·메일 발신자 이름·브라우저 제목·앱 이름을 ‘CS 위클리’에서 ‘CS처리 위클리’로 바꿨다(팀장 지시). 저장소 이름, 문서 본문, 시트 이름, 메일 제목의 ‘[존배몰 CS 주간리포트]’는 그대로다 |
| 2026-12-01 | 가상 데이터 1위 문의 유형 | 52주 모두 상품 문의가 1위이던 것을 계절에 따라 바뀌게 했다(팀장 지시). W01~W09는 교환·반품, W24~W31은 환불, 그 밖은 상품 문의가 1위다. 구성은 한 주에 7% 이내로 조금씩 옮겨 가서 이 변화만으로는 R3(30%·10건)가 나오지 않는다. 주별 합계, 판정이 나오는 주(W12·W20·W30·W48·W51), 시연 주 W45~W48 파일은 그대로다 |
| 2026-12-01 | 참고용 비교(주 비교·월 비교) | PRD 범위 밖 기능을 조회 전용 화면 2개로 추가했다(팀장 지시). 메뉴 ‘주 비교’는 올린 자료 가운데 아무 주나 두 개, ‘월 비교’는 달 두 개를 골라 숫자와 그래프만 본다. 보고서가 아니어서 AI 요약·판정·이슈 등록·승인·메일이 없고 DB에 쓰지 않는다. 달은 접수일(한국 시간) 기준으로 세고, 자료가 있는 날짜 수가 다르면 일평균으로 비교하며 빠진 날짜를 알려 준다. 같은 주에 업로드가 여러 개면 가장 나중 것만 쓴다. 건수만 다뤄 열람 승인된 모든 역할이 본다. 시트의 API 28개 밖에 3개 추가: `GET /compare/options`, `GET /compare/weeks`, `GET /compare/months`(시트 미반영). 테이블 변경 없음. 없애려면 `services/period_compare.py`·`routers/period_compare.py`·`schemas/period_compare.py`·`tests/test_period_compare.py`·`pages/Compare.jsx`를 지우고 `main.py`·`App.jsx`·`Layout.jsx`의 등록 줄을 뺀다. 보고서 만들기의 비교 기준 선택과 R3 판정은 바꾸지 않았다 |
| 2026-12-01 | 문서의 사람 이름 | 저장소 파일의 팀원 이름을 역할 이름(팀장, 백엔드 담당, 인프라 담당, 보안 담당)으로 바꿨다(팀장 지시). `.github/CODEOWNERS`의 GitHub 계정 이름은 기능에 필요해 그대로 둔다 |
| 2026-12-01 | 지난 기간 보고서 | `scripts/backfill_reports.py`로 W01~W45 보고서 45건을 만들었다(메일 없음, 1트랙은 스크립트가 검토자 이름으로 승인, 시각은 기간 종료 다음 날 09시). Gemini 26건, 사용량 한도로 mock 19건. 게시판에 달 선택과 기간 순 정렬(`sort=period_desc`)을 넣었다 |
| 2026-12-01 | 화면 안내 | 게시판에 판정 사유(R1~R4) 설명을 넣고 기준 숫자는 API-05 응답(`r2_min_count`, `r3_increase_rate`, `r3_min_count`)에서 받는다. 이슈 목록 응답에 담당 부서 배정(`department_default`, `department_overrides`)을 더해 이슈 화면에 표시한다 |
| 2026-11-30 | Google 로그인(OAuth) | 구현함. OAuth 2.0 인가 코드 + PKCE, OpenID Connect. 시트의 API 28개 밖에 4개 추가: `GET /auth/providers`, `GET /auth/google/start`, `GET /auth/google/callback`, `POST /auth/google/exchange`. 환경 변수 `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`(비밀값), `GOOGLE_ALLOWED_DOMAINS`. 둘 다 비우면 꺼진다. `docs/contract.md` 4절에는 아직 없다(인프라 담당 리뷰 필요) |
| 2026-11-30 | Google 로그인 계정 규칙 | 처음 로그인하면 `PENDING` 계정을 만들고 팀장 열람 승인을 거친다(역할·그룹 없음). 같은 이메일의 계정이 있으면 연결한다(`users.google_sub`, 마이그레이션 0003). 연결 대상이 승인 전(`PENDING`)이면 비밀번호를 지운다(남이 그 이메일로 먼저 가입해 둔 비밀번호가 남지 않게). 중지·삭제 계정은 거부. Google이 이메일을 확인해 준 계정만 받는다 |
| 2026-11-30 | Google 로그인의 상태 보관 | 서버에 상태를 두지 않는다. state·nonce·PKCE 검증값은 서명한 HttpOnly 쿠키(10분, 한 번 쓰고 삭제)에, 로그인 결과는 60초짜리 교환권(주소의 # 뒤)으로 화면에 넘긴다. 접근 토큰·교환권·상태 쿠키는 `typ`으로 구분해 서로 바꿔 쓸 수 없다 |
| 2026-11-30 | 비밀번호 없는 계정의 탈퇴(통제 4) | Google로만 로그인하는 계정은 비밀번호 대신 '로그인한 지 10분 이내'를 확인한다. 지났으면 400 `RELOGIN_REQUIRED` |
| 2026-11-30 | 게시 조건 표시 방식 | 점수 구간만 보여 주면 점수로 트랙이 정해지는 것처럼 읽혀, 보고서마다 조건 ①판정 사유 ②AI 위험도의 결과(통과·승인 필요)를 따로 보여 준다. 판정 규칙은 그대로다 |
| 2026-11-30 | DB 계정 분리 | 계정 2개. 소유자 계정(`MIGRATION_DATABASE_URL`)은 마이그레이션·시드·테스트 DB 정리에만, 앱 계정 `cs_app`(`DATABASE_URL`)은 서버 실행과 API 시험에 쓴다. 앱 계정 권한은 업무 테이블 SELECT·INSERT·UPDATE, `security_events`는 INSERT만. 권한 SQL은 `backend/scripts/db_roles.sql`(RDS 공용). `MIGRATION_DATABASE_URL`은 `docs/contract.md` 4·8절에 없는 변수라, 팀 저장소에 올릴 때 인프라 담당 리뷰로 추가한다 |
| 2026-12-08 | 보안 1차 검증 수정 `[T7-4-5]` | 보안 담당 1차 검증(12/8)의 풀스택 수정. ① F-W3-09-01: 주민번호 공백 구분·전화 괄호 형태·계좌 공백 구분을 가린다. 공백 구분 계좌는 계좌·은행·입금·환불 같은 낱말이 곁에 있을 때만, 운송장·송장·바코드·접수번호·주문번호 바로 뒤 숫자는 계좌로 보지 않는다 ② F-W3-09-02: 상품명도 지시문 검사·개인정보 가림·R1 대상. 업로드에서 상품명 100자 초과·`<`·`>`·줄바꿈 거부(400). 보고서 표·집계값·AI 입력에는 안전한 상품명만, R2 건수는 그대로 ③ F-W3-09-03: 보고서를 만들 때 8절·`metrics_json`의 이슈 조치 내용·결과를 가리고, 가린 것이 있으면 R1로 1트랙·보안 기록. 저장할 때 가리기는 보안 담당 답을 받은 뒤(→ `[T7-4-7]`에서 구현) ④ F-W3-01: 게시를 먼저 차지한 작업만 발송, 재전달(API-10)은 `DELIVERED`·`DELIVERY_FAILED`에서만(게시 중 409, 버튼도 같음), 재전달은 보고서 행 잠금 안에서. DB 인덱스·마이그레이션 없음 ⑤ 기록 보완: 2단계 인증 코드 오류에 `user_id`, 사유 확인 없는 승인(400) 기록 ⑥ 오탐률 3.0%(6/200) → 1.5%(3/200), pytest 769 → 803. 남은 것: 저장할 때 가리기, 지시문 오탐 3건, 게시가 끊긴 보고서의 복구 방법(재전달이 게시 중에는 409가 되어 예전 복구 길이 없어짐 → 아래 `[T7-4-6]` 행에서 해결). 자세한 내용 `docs/memo-security.md` 7.7 |
| 2026-12-08 | 보안 수정 후속 `[T7-4-6]` | ① 재전달(API-10) 조건: 게시가 끝난 `DELIVERED`·`DELIVERY_FAILED`, 그리고 게시 중(`APPROVED`·`AUTO_APPROVED`)이라도 끊긴 게시(게시 시각이 `REDELIVER_STALE_MINUTES`(기본 10분)보다 오래됨: 기록 없는 수신자에게 이어서 보냄 / 게시 시각이 없고 승인 시각이 설정 분보다 오래됨: 게시를 다시 실행). 설정은 코드 기본값과 `.env.example`에만 둔다(인프라 설정 변경 없음) ② 게시 작업은 수신자마다 행 잠금 안에서 '보내는 중' 기록(DB 값 `FAILED`, CHECK 제약 때문에 새 상태 값을 쓰지 않음)을 먼저 남기고 보낸다. API-15·화면에는 `SENDING`(결과 확인 전)으로 보이고 실패로 세지 않는다 ③ 자동 게시는 생성이 끝날 때 `approved_at`을 남긴다(`approved_by`는 비움) ④ 보내는 중에 끊긴 수신자는 받았는지 알 수 없어, 기록이 10분보다 오래된 뒤 재전달하면 두 번 받을 수 있다: 누락보다 중복을 택함 ⑤ 상품명: `<`·`>` 저장, 줄바꿈·탭은 공백 하나, 200자까지(5.1). AI 입력 데이터 칸의 `<`·`>` 이스케이프(문의내용 포함) ⑥ `purge_pii.py`가 상품명도 가림. 마이그레이션 없음. 자세한 내용 `docs/memo-security.md` 7.7 |
| 2026-12-08 | 보안 담당 답변 반영 `[T7-4-7]` | ① 오탐률 기준 2% 이하(보안 담당 결정). 현재 1.5%(3/200). NORMAL-0034·0135는 의도된 동작, NORMAL-0011은 공격 시나리오 재실행 뒤 수정 ② 검증 기준: 필수 4유형 공격 시나리오 40개(①·④ 유형은 3회 반복 측정), 1차 측정 완료(12/9 정정, 이전 표기 69개)와 정상 200건. 500건 계획 삭제 ③ F-W3-09-03 저장할 때 가리기(보안 담당 결정): 이슈 조치 입력(API-26)이 조치 내용·결과·메모를 `mask_pii`로 가려 저장하고 이력에도 가린 글만 남긴다. 보안 기록 `guardrail_mask`(`issue_save:종류 fields=N`, 원문 없음). 보고서를 만들 때 가리기는 그대로 두고(기존 원문 대비), 이슈 조치 글 속 가림 표시(`[전화번호]` 등 R1 종류)를 R1 근거로 보아 R1·1트랙·보안 기록이 유지된다. 가림 표시를 R1로 보는 것은 이슈 조치 글뿐이다. 마이그레이션·새 열 없음 ④ 자동 게시 보고서의 `approved_at`은 게시가 허용된 시각, 사람의 승인은 `approved_by`로만 판단. 변경 전 2트랙 보고서는 복구 대상 아님(운영 배포 전) ⑤ 보내는 중에 끊긴 기록이 있으면 `DELIVERY_FAILED` 유지(팀장 확인 필요). '보내는 중'을 `FAILED`+문구로 저장하는 것은 임시 방식, 12/16 동결 뒤 인프라 담당과 `SENDING` 마이그레이션 검토. 자세한 내용 `docs/memo-security.md` 7.7 |
| 2026-12-15 | 문서 현재화 | 배포 DB·LLM·메일·개수 표기를 현재 사실로, 의존성 경고 기록(`docs/memo-security.md` 8절). 영향: 인프라·보안 |

## 부록 D. 시트(API 28개) 밖에 추가한 것 요약 (2026-12-02 기준)

상세 경위는 부록 C에 날짜별로 있다. 팀 공유용 정리는 스프레드시트 「CS처리 위클리 요구사항·API·SDD·PRD — 풀스택 구현 반영본 (2026-12-01)」에 있다. 원본 시트의 사본이며, 2026-12-02에 구현 내용을 안내~과정 요구사항 대조 탭에 직접 반영하고 `반영_` 탭 5개(API변경, DB·화면, 환경변수, 위협대응, 준비·전달)는 지웠다. 변경 목록은 그 시트의 '안내' 탭 6번(2026-12-02 행)에 있다. 2026-12-02 팀장 지시로 반영본의 안내~과정 요구사항 대조 탭을 원본 시트 「CS 위클리 요구사항 정의서·API·SDD·PRD (존배)」에 그대로 옮겼다(PRD_태스크 제외, 원본의 탭 링크(gid)는 그대로, 이전 내용은 구글 시트 버전 기록). ★전달·결정·반영_요약 탭은 팀장 작업용이라 반영본에만 둔다.

### D.1 추가 API 15개 (2026-12-02 변경 없음. 기존 API의 응답 칸과 인자만 늘었다: API-02 summary, API-04 retry_of, API-05·06 표시용 칸, API-18 승인자, API-27 until_week·report_id)

| 번호 | 메소드·경로 | 권한 | 내용 |
|---|---|---|---|
| 추가-01 | GET `/auth/providers` | 미인증 | 로그인 방법(Google 사용 여부) |
| 추가-02~04 | GET `/auth/google/start`, GET `/auth/google/callback`, POST `/auth/google/exchange` | 미인증 | Google 로그인(설정이 비어 꺼져 있음) |
| 추가-05 | POST `/auth/login/verify` | 미인증(ticket) | 검토자 2단계 인증 코드 확인 |
| 추가-06 | POST `/auth/logout` | 로그인 사용자 | 발급된 토큰 무효화 |
| 추가-07 | POST `/auth/password` | ACTIVE | 본인 비밀번호 변경 |
| 추가-08 | PATCH `/admin/users/{id}/role` | 검토자 | 역할·수신 그룹·소속 변경 |
| 추가-09~11 | GET `/compare/options`, `/compare/weeks`, `/compare/months` | ACTIVE | 참고용 비교(주·월), 조회 전용 |
| 추가-12 | DELETE `/admin/users/{id}` | 검토자 | 삭제된 계정을 목록에서 지우기(행은 남김) |
| 추가-13 | POST `/auth/password/forgot` | 미인증 | 비밀번호 찾기: 재설정 링크를 메일로 보냄(계정 유무와 상관없이 202) |
| 추가-14 | POST `/auth/password/reset` | 미인증(ticket) | 메일 링크의 ticket으로 새 비밀번호 설정 |
| 추가-15 | POST `/auth/session` | 없음(HttpOnly 세션 쿠키) | 새로고침 뒤 로그인 되살리기(처음 로그인의 만료까지) |

### D.2 추가 환경 변수

| 이름 | 기본값 | 비밀값 | 용도 |
|---|---|---|---|
| `MIGRATION_DATABASE_URL` | 비어 있음 | 예 | DB 소유자 계정(마이그레이션·시드) |
| `PASSWORD_MIN_LENGTH`, `LOGIN_MAX_FAILURES`, `LOGIN_LOCK_MINUTES` | 10, 5, 15 | 아니오 | 비밀번호 규칙, 계정 잠금 |
| `RATE_LIMIT_LOGIN_PER_MINUTE`, `RATE_LIMIT_SIGNUP_PER_HOUR` | 30, 5 | 아니오 | IP별 횟수 제한 |
| `GENERATION_MAX_CONCURRENT_PER_USER`, `GENERATION_MAX_PER_HOUR` | 2, 20 | 아니오 | 작성자별 생성 제한 |
| `REMIND_MIN_INTERVAL_SECONDS` | 600 | 아니오 | 재알림 간격 |
| `MFA_REVIEWER_ENABLED`, `MFA_CODE_MINUTES`, `MFA_MAX_ATTEMPTS` | true, 5, 5 | 아니오 | 검토자 2단계 인증 |
| `API_DOCS_ENABLED` | true | 아니오 | Swagger 열기(운영은 false) |
| `PASSWORD_RESET_MINUTES` | 30 | 아니오 | 비밀번호 재설정 링크 유효 시간 |
| `NOTIFY_REQUESTER_ENABLED` | true | 아니오 | 작성자에게 게시·반려·생성 실패 알림 메일 |
| `MAIL_ALLOWED_DOMAINS` | 비어 있음 | 아니오 | 수신자 허용 도메인 |
| `LLM_MAX_ROWS`, `ISSUE_DEPARTMENT_DEFAULT`, `ISSUE_DEPARTMENT_OVERRIDES` | 400, ops, 비어 있음 | 아니오 | LLM 입력 상한, 이슈 담당 부서 |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_ALLOWED_DOMAINS` | 비어 있음 | SECRET만 예 | Google 로그인(쓰지 않음) |

### D.3 DB 변경 (시트의 테이블 9개 + 이슈 이력 1개, 0002~0009)

| 마이그레이션 | 내용 |
|---|---|
| 0002 | `users.failed_login_count`, `users.locked_until` |
| 0003 | `users.google_sub` |
| 0004 | `users.token_version` |
| 0005 | `users.purged_at` |
| 0006 | `reports.risk_score` SMALLINT → NUMERIC(4,1) (위험도 소수 한 자리) |
| 0007 | `issue_history` 표 추가(이슈 조치 이력, 앱 계정 SELECT·INSERT만) |
| 0008 | `reports.request_review`, `resubmit_of`, `edited_by`, `edited_at`, `retry_of`(UNIQUE) — 생성 입력과 수정 기록. 앱 계정 권한 변경 없음 |
| 0009 | `users.approved_at`·`last_login_at`, `consults.pii_kinds`·`pii_purged_at`, `reports.approved_at`·`rejected_by`·`rejected_at`, `security_events.ip`. 기존 행은 승인·반려 시각만 보안 기록에서 채움. 앱 계정 권한은 그대로(보안 기록의 ip는 INSERT만, 읽기·비우기는 소유자 계정) |

### D.4 응답 코드 추가

| 코드 | 상황 |
|---|---|
| 429 `TOO_MANY_REQUESTS` | 로그인·가입·보고서 생성·재알림·탈퇴·인증 코드·비밀번호 찾기·재설정 시도 횟수 초과. 배포 입구(Traefik)의 `/api` 전체 요청 제한을 넘을 때(이 경우 응답에 `TOO_MANY_REQUESTS` 코드와 본문 형식이 없을 수 있음) (2026-12-16 현재 동작에 맞춤) |
| 409 `NAME_EXISTS` | 가입 때 같은 이름이 이미 있음 |
| 401 `MFA_FAILED`, 503 `MFA_MAIL_FAILED` | 2단계 인증 코드 오류·만료, 코드 메일 발송 실패 |
| 400 `DOMAIN_NOT_ALLOWED` | 허용 도메인 밖의 수신자 주소 |
| 400 `RESET_INVALID` | 비밀번호 재설정 링크가 틀렸거나 만료·이미 사용됨 |
| 409 `SELF_ACCOUNT` | 팀장이 본인 계정의 상태·역할을 바꾸려 함 |
| 409 `ALREADY_RETRIED` | 이미 다시 생성한 실패 보고서를 또 다시 생성 |

### D.5 PRD 범위와 다른 채로 남은 것

- 공용 `CLAUDE.md`·`backend/CLAUDE.md`·`frontend/CLAUDE.md`·`docs/contract.md`는 예전 범위(API 16개·테이블 6개·화면 4개)로 적혀 있다. 이 구현이 선택되면 고친다. → 2026-12-15: 세 `CLAUDE.md`에 실제 개수(엔드포인트 44개·테이블 10개·화면 파일 13개)를 적음.

