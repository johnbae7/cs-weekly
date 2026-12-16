# 앱 ↔ 인프라 약속값

인프라 배포가 이 문서의 값에 맞춰 설정됩니다.
**이 문서를 바꾸는 PR은 인프라 담당을 리뷰어로 지정**합니다 (`.github/CODEOWNERS`).
바꾸는 순서: 이 문서 → 앱 코드 → 인프라 저장소 설정.

> 2026-12-03 개정본은 코드에 맞춰 고친 것이고, 인프라 담당 검토를 거쳐 팀 저장소에 반영했습니다(PR #3). 검토 의견(B-11 A안, Ingress Controller, 1차 배포 조건)은 아래 각 절과 10절 변경 기록에 반영했습니다. 변경 기록의 작성 칸은 팀 저장소 원래 표기대로 역할 이름으로 씁니다.

## 1. 저장소 역할

| 저장소 | 담는 것 | 담당 |
|---|---|---|
| 앱 저장소 (이 저장소) | 백엔드·프론트 코드, Dockerfile, 이미지 빌드·레지스트리 업로드 워크플로(`.github/workflows/`) | 팀장·백엔드 담당 (빌드 워크플로는 인프라 담당) |
| 인프라 저장소 (별도) | Kubernetes 배포 설정, 모니터링·알림 설정, 운영 문서 | 인프라 담당 |

흐름: 앱 저장소에 push → 앱 저장소 워크플로가 이미지 빌드 → 레지스트리 업로드 → 인프라 저장소 설정으로 배포

## 2. 이미지

| 이미지 | Dockerfile (빌드 폴더) | 포트 | 실행 사용자 |
|---|---|---|---|
| backend | `backend/Dockerfile` (`backend/`) — python:3.11-slim | 8000 | UID 10001 (root 아님) |
| frontend | `frontend/Dockerfile` (`frontend/`) — 빌드 node:24-alpine, 실행 nginx-unprivileged:1.30-alpine | 8080 | UID 101 (root 아님) |

- 두 포트 모두 1024 이상입니다.
- 실행 사용자를 숫자 UID로 지정해, Kubernetes `runAsNonRoot: true` 검사를 통과할 수 있게 했습니다.
- 이미지는 `linux/arm64`로 빌드합니다(노드가 ARM, AWS Graviton). 새 라이브러리를 추가할 때 ARM(aarch64) 지원 여부를 확인해 주세요.
  - 2026-12-03 점검(빌드는 하지 않음): `backend/requirements.txt`의 라이브러리는 모두 aarch64 휠이 있습니다(psycopg[binary], pandas, bcrypt, cryptography, uvicorn[standard], anthropic 포함). 프론트 `package-lock.json`에 esbuild·rollup의 linux-arm64-musl 패키지가 들어 있어 `node:24-alpine`(arm64)에서 `npm ci`가 됩니다. GitHub의 기본 실행기는 x86이므로 arm64 이미지는 buildx(QEMU) 또는 ARM 실행기로 빌드해야 합니다.
- backend 이미지에는 `app/`, `alembic.ini`, `migrations/`, **`scripts/`**가 들어갑니다(`scripts/`는 B-11 A안, 인프라 담당 PR). `tests/`는 넣지 않습니다.
- **B-11 확정: A안**(이미지에 `scripts/` 포함, 소유자 계정 비밀값은 Job·CronJob에만). `scripts/`를 넣는 Dockerfile 변경은 인프라 담당 PR로 합니다(이 저장소의 다른 PR에서는 Dockerfile을 바꾸지 않음). 실행 방법은 8절.

## 3. 경로

| 경로 | 받는 곳 | 용도 | 외부 공개 |
|---|---|---|---|
| `/api/...` | backend:8000 | 업무 API. Ingress는 경로를 바꾸지 않고 그대로 전달 | 공개 |
| `/` | frontend:8080 | 화면 | 공개 |
| `/health` | backend | **프로세스 상태만** 확인, DB 확인 안 함 → 항상 200 (liveness). DB 연결 대기 중에도 응답(2026-12-16, PR #17) | 비공개 |
| `/health/ready` | backend | **DB 연결 확인** → 정상 200, 실패 503 (readiness) | 비공개 |
| `/metrics` | backend | Prometheus 지표. DB 연결 대기 중에도 응답(2026-12-16, PR #17) | 클러스터 내부만 |
| `/` | frontend | 프론트 상태 확인 → 200 | 비공개 |

- 프론트는 백엔드를 **상대 경로 `/api`**로만 호출합니다. 도메인이나 포트를 코드에 쓰지 않습니다.
- 개발 중에는 Vite 프록시가, 배포 후에는 Ingress가 `/api`를 백엔드로 보냅니다.
- **화면과 API는 같은 도메인(같은 출처)이어야 합니다.** `/`와 `/api`를 한 호스트에서 경로로 나눕니다. 이유: ① 새로고침용 세션 쿠키(`cs_session`)가 `SameSite=Strict`, 경로 `/api/auth/session`이고 ② 세션 되살리기 요청의 `Origin`을 `APP_BASE_URL`의 출처와 비교하며 ③ 앱에 CORS 설정이 없습니다. `APP_BASE_URL`은 그 공개 주소(`https://…`)로 둡니다. `https`이면 쿠키에 `Secure`가 붙습니다.
- 접속 IP는 `X-Forwarded-For`의 **마지막 값**을 씁니다(로그인·가입 횟수 제한, 보안 기록의 접속 IP). Ingress Controller가 이 헤더 끝에 실제 접속 주소를 붙여야 합니다.
  - 인프라 담당 동의(2026-12-03): Ingress Controller는 **SNAT 없이** 구성해 실제 접속 주소가 남게 합니다. 배포 뒤 `security_events.ip`에 실제 접속 주소가 찍히는지 확인합니다(노드·Pod 주소만 찍히면 구성을 다시 봄).
  - **인프라 담당 확인 완료(2026-12-03):** Traefik에서 실제 접속 IP가 앱까지 전달되고, 가짜 `X-Forwarded-For` 헤더는 Traefik이 버립니다. SNAT가 일어나면 모든 사용자가 로그인·가입 횟수 제한을 함께 쓰게 되므로, **1차 배포 점검 항목 '`security_events.ip`에 실제 사용자 IP가 찍히는지'는 앱 쪽 확인으로 유지**합니다.
- **요청 횟수 제한은 이중으로** 겁니다: 앱(Pod 메모리, 4절 요청 제한)과 Ingress Controller(Traefik `RateLimit` 미들웨어, IP별)를 `/api/auth/login`, `/api/auth/signup`, `/api/auth/password/forgot`에 함께 적용합니다. Traefik 쪽 값은 IP별 평균 분당 20회, 순간 허용(burst) 10회입니다(인프라 저장소 `k8s/cs-weekly/values.yaml`의 `ingress.authRateLimit`). (2026-12-15 현재 동작에 맞춤)
- **`/api` 전체 요청 제한**(2026-12-16, 인프라 PR #35·#36): Traefik `rateLimit` 미들웨어로 초당 평균 50회, 순간 허용(burst) 50회까지 받습니다. 접속 IP별이 아니라 **전체 합계**로 셉니다(`sourceCriterion.requestHost`, 인프라 저장소 `k8s/cs-weekly/values.yaml`의 `ingress.apiRateLimit`). 넘는 요청은 backend에 닿기 전에 `429`와 `Retry-After: 1`로 거절합니다.
  - 근거: 부하 시험(2026-12-16)에서 replicas 2 기준 약 70 req/s부터 포화되어 DB 연결 풀이 고갈됐습니다(응답이 무너진 것은 약 90 req/s). 위 로그인 경로의 IP별 제한(분당 20회, 순간 10회)은 그대로이고, 그 경로에는 두 제한이 함께 적용됩니다.
  - 한도는 전체 합계이므로 backend replicas를 바꾸면 값을 다시 정해야 합니다.
  - 전체 합계로 세는 것은 Traefik이 1개이기 때문입니다. Redis 없이 Traefik을 여러 개 두면 인스턴스마다 따로 셉니다.
  - 화면은 429를 받으면 안내 문구를 보여 주고 로그인 화면으로 보내지 않습니다. 새로고침 중이면 보던 주소를 그대로 두고 다시 시도합니다.
- **업로드 최대 크기** (업로드 API 구현 때 다시 확인)

  | 항목 | 값 |
  |---|---|
  | 앱 제한 | 5MB(초과 시 413), 5,000행 |
  | Ingress 요청 본문 크기 제한 | 10MB |
  | backend 메모리 한도 | 768Mi(인프라 저장소 `k8s/cs-weekly/values.yaml`의 `backend.resources.limits.memory`) (2026-12-15 현재 동작에 맞춤) |

  Ingress 제한을 앱 제한보다 크게 두는 이유: Ingress 제한이 더 작으면 앱의 413 응답 대신 Ingress의 오류 페이지가 나가고, 그 요청은 `/metrics`에도 잡히지 않습니다.

## 4. 환경 변수 (backend)

🔒 = 비밀값 → Kubernetes Secret·GitHub Secrets에만 둡니다. 저장소·로그·이미지에 넣지 않습니다.
나머지는 ConfigMap에 둡니다. 키 전체 목록은 저장소 루트 `.env.example`, 기본값은 `backend/app/core/config.py`가 기준입니다(시험 `test_env_example_lists_every_setting`이 둘이 같은지 확인).

**DB·인증**

| 변수 | 비밀값 | 기본값 | 설명 |
|---|---|---|---|
| `DATABASE_URL` | 🔒 | | 앱 계정 `cs_app`(SELECT·INSERT·UPDATE만) 연결 문자열. 서버 실행에 사용. 연결 시간 제한 3초. 배포 DB(온프레미스 PostgreSQL 18, Tailscale + TLS)는 끝에 `?sslmode=require` |
| `MIGRATION_DATABASE_URL` | 🔒 | (비면 `DATABASE_URL`) | 소유자 계정 연결 문자열. 마이그레이션·`db_roles.sql`·스크립트에만 사용. 서버 Pod에는 넣지 않고 마이그레이션 Job에만 넣는 것을 권함 |
| `JWT_SECRET` | 🔒 | | 로그인 토큰 서명 키. 비어 있거나 `changeme`이면 앱이 시작되지 않음 |
| `SESSION_SECRET` | 🔒 | (비면 `JWT_SECRET`) | 새로고침용 세션 쿠키 서명 키. 따로 두면 쿠키만 한꺼번에 무효로 할 수 있음. 배포에서는 따로 넣기를 권함 |
| `JWT_EXPIRE_MINUTES` | | `480` | 로그인 유지 시간(분) |
| `PASSWORD_MIN_LENGTH` | | `10` | 비밀번호 최소 길이 |
| `LOGIN_MAX_FAILURES`, `LOGIN_LOCK_MINUTES` | | `5`, `15` | 연속 실패 시 계정 잠금(0이면 잠그지 않음) |
| `MFA_REVIEWER_ENABLED`, `MFA_CODE_MINUTES`, `MFA_MAX_ATTEMPTS` | | `true`, `5`, `5` | 팀장 2단계 인증(메일 6자리 코드) |
| `PASSWORD_RESET_MINUTES` | | `30` | 비밀번호 재설정 링크 유효 시간(분) |
| `GOOGLE_CLIENT_ID` | | | Google 로그인. ID·비밀값이 비면 기능 꺼짐. 리디렉션 URI `{APP_BASE_URL}/api/auth/google/callback` |
| `GOOGLE_CLIENT_SECRET` | 🔒 | | Google 로그인 클라이언트 비밀값 |
| `GOOGLE_ALLOWED_DOMAINS` | | | 허용 이메일 도메인(쉼표). 비면 모든 Google 계정 |
| `API_DOCS_ENABLED` | | `true` | **운영은 `false`**(Swagger `/docs`·`/redoc`·`/openapi.json` 닫기) |
| `API_PREFIX` | | `/api` | 업무 API 접두사. 바꾸지 않음 |

**요청 제한** (Pod 메모리에서 셈. Pod가 2개면 Pod마다 따로 셈)

| 변수 | 기본값 | 설명 |
|---|---|---|
| `RATE_LIMIT_LOGIN_PER_MINUTE` | `30` | 같은 IP 로그인 시도/분(0이면 끔) |
| `RATE_LIMIT_SIGNUP_PER_HOUR` | `5` | 같은 IP 가입 요청/시간 |
| `GENERATION_MAX_CONCURRENT_PER_USER` | `2` | 작성자 1명이 동시에 생성 중일 수 있는 보고서 수 |
| `GENERATION_MAX_PER_HOUR` | `20` | 작성자 1명의 시간당 생성 요청 |
| `REMIND_MIN_INTERVAL_SECONDS` | `600` | 같은 보고서 재알림·재전달 최소 간격 |
| `REDELIVER_STALE_MINUTES` | `10` | 끊긴 게시로 보는 시간(분). 게시 중(`APPROVED`·`AUTO_APPROVED`)인 보고서는 게시 시각(없으면 승인 시각)이 이 시간보다 오래됐을 때만 재전달(API-10)을 받고, 그 전에는 409. 인프라 ConfigMap에는 없고 기본값을 씀 (2026-12-15 현재 동작에 맞춤) |
| `UPLOAD_MAX_BYTES`, `UPLOAD_MAX_ROWS` | `5242880`, `5000` | 업로드 제한(3절 표와 같음) |

**LLM** (Groq는 2026-12-03 순서에서 제외. 주 800건 입력을 받지 못함. 코드는 남아 있음)

| 변수 | 비밀값 | 기본값 | 설명 |
|---|---|---|---|
| `LLM_PROVIDER_ORDER` | | `claude,gemini` | LLM 실패 전환 순서(AD-1). `mock`은 로컬 화면 확인용, 배포에 쓰지 않음 |
| `CLAUDE_MODEL`, `GEMINI_MODEL` | | (Q-5) | 업체별 모델 이름 |
| `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` | 🔒 | | 업체별 키. 비어 있는 업체는 건너뜀 |
| `GROQ_MODEL`, `GROQ_API_KEY` | (키는 🔒) | | 사용 안 함. 넣지 않아도 됨 |
| `LLM_TIMEOUT` | | `60` | 업체당 호출 시간 제한(초) |
| `LLM_MAX_ROWS` | | `400` | LLM에 보내는 상담 행 수 상한 |

**메일**

| 변수 | 비밀값 | 기본값 | 설명 |
|---|---|---|---|
| `MAIL_PROVIDER` | | `smtp` | 배포는 `smtp`(Gmail SMTP, 11/26 결정). `console`은 보내지 않고 2단계 인증 코드·재설정 링크를 로그에 남기므로 **배포에서 쓰지 않음**(개발 서버 기본) |
| `MAIL_AUTH_PROVIDER` | | (비면 `MAIL_PROVIDER`) | 인증 메일(검토자 2단계 인증 코드·비밀번호 재설정 링크)만 따로 정하는 방식. 비워 두면 `MAIL_PROVIDER`를 따름. **배포 값은 `smtp`**. 개발 서버에서 보고서 메일은 console로 두고 인증 코드만 받을 때 `smtp`. `console`이면 코드가 로그에 남으므로 배포에서 쓰지 않음 (2026-12-15 현재 동작에 맞춤) |
| `MAIL_FROM` | | | 발신 주소. `SMTP_USER`와 같은 Gmail 주소 |
| `SMTP_USER`, `SMTP_PASSWORD` | 🔒 | | Gmail 계정과 앱 비밀번호 |
| `MAIL_ALLOWED_DOMAINS` | | | 수신자 목록에 넣을 수 있는 도메인(쉼표). 비면 제한 없음 |
| `NOTIFY_REQUESTER_ENABLED` | | `true` | 작성자에게 게시·반려·생성 실패 알림 메일 |
| `AWS_REGION` | | `ap-northeast-2` | AWS 리전. 지금 앱 코드는 읽지 않음(SES 발송 미구현, 배포 DB는 온프레미스라 연결 문자열로 접속). 팀 저장소 약속값(11/25)에서 이어 옴 |
| `APP_BASE_URL` | | `http://localhost:5173` | 공개 주소(Ingress). 메일 링크, 세션 쿠키 `Secure`, `Origin` 검사, Google 리디렉션에 씀(3절 같은 도메인 조건). **배포는 `https://cs.1pk.kr`**(2026-12-10 https 전환. 포트·경로 없이. `:443`을 적으면 브라우저 Origin과 달라 새로고침 로그인이 403). 1차 배포 때는 `http://<고정 IP>`였음 |

**판정·운영**

| 변수 | 기본값 | 설명 |
|---|---|---|
| `GENERATION_MAX_SECONDS`, `GENERATION_SWEEP_SECONDS` | `300`, `60` | 끊긴 보고서 정리(AD-2, 9절) |
| `R2_MIN_COUNT`, `R3_INCREASE_RATE`, `R3_MIN_COUNT` | `5`, `30`, `10` | 판정 기준(Q-6) |
| `RISK_SCORE_THRESHOLD`, `AUTO_PUBLISH_ENABLED` | `80`, `true` | 위험도 기준(Q-15), 2트랙 자동 게시 |
| `ISSUE_DEPARTMENT_DEFAULT`, `ISSUE_DEPARTMENT_OVERRIDES` | `ops`, | 이슈 담당 부서 |
| `SHOW_PII_IN_RAW_ROWS` | `false` | 원본 행 조회에서 개인정보 표시. 운영은 `false` |
| `PII_RETENTION_DAYS` | `0` | 상담 개인정보 보관 기간(일). 0이면 정리 안 함. 정리는 앱이 아니라 `scripts/purge_pii.py`(소유자 계정)가 함. 코드 기본값은 0(로컬 개발 DB 보호), **배포 값은 30**(아래 ConfigMap 필수값, 2026-12-07 확정) |

**1차 배포 값 (인프라 담당 답변, 2026-12-03)**

- Secret은 **둘로 나눕니다.** 서버용(`DATABASE_URL`(cs_app), `JWT_SECRET`, `SESSION_SECRET`, LLM 키, `SMTP_USER`·`SMTP_PASSWORD`)과 마이그레이션 Job용(`MIGRATION_DATABASE_URL`(소유자 계정), cs_app 비밀번호). 서버 Pod에는 마이그레이션 Job용 Secret을 넣지 않습니다.
- ConfigMap 필수값: `API_DOCS_ENABLED=false`, `MAIL_PROVIDER=smtp`, `SHOW_PII_IN_RAW_ROWS=false`, `MAIL_AUTH_PROVIDER=smtp`, **`PII_RETENTION_DAYS=30`**(팀장 결정 2026-12-07). (2026-12-15 현재 동작에 맞춤)
  - `PII_RETENTION_DAYS=30`: 접수일시(`received_at`) 기준 30일이 지난 상담 행의 개인정보를 정리합니다. 업로드 날짜 기준이 아닙니다. 값만 넣어서는 정리되지 않고, 아래 운영 시간 조건 (가)의 `purge_pii` CronJob이 돌 때 정리됩니다.
- `APP_BASE_URL=http://<고정 IP>`. 도메인이 생기기 전까지 `GOOGLE_CLIENT_ID`·`GOOGLE_CLIENT_SECRET`·`GOOGLE_ALLOWED_DOMAINS`는 비웁니다(Google 로그인 꺼짐, 화면에 버튼이 나오지 않음). → 실제: 지금은 `APP_BASE_URL=https://cs.1pk.kr`(2026-12-10). `GOOGLE_*`는 2026-12-15 현재도 비어 있음.
- http 고정 IP에서 확인한 것(1차 배포 때 기록. 되돌릴 때도 같음. 코드·시험 `test_http_ip_deploy.py`): 세션 쿠키는 `Secure` 없이 심어지고 새로고침 로그인이 됨, `Origin` 검사는 `http://<고정 IP>`와 맞으면 통과, 메일 링크는 `http://<고정 IP>/view/{id}`. https가 아니어서 PWA 설치(서비스 워커)는 되지 않습니다(브라우저가 막음, 앱은 오류 없이 건너뜀).
- **1차 배포 조건(https 전까지)**: 가상 데이터만 넣습니다. 테스트 계정만 쓰고, 다른 곳에서 쓰는 비밀번호는 쓰지 않습니다(http라 비밀번호·토큰이 암호화되지 않음). → 실제: 2026-12-10 https로 전환했습니다.

**https 전환 계획 (인프라 담당 답변, 2026-12-03)**: 도메인 12/8 결정 → 12/10 적용(cert-manager + Let's Encrypt, 보안 그룹 443 열기) → **12/11 중간 발표는 https**. → 결정: 2026-12-10 전환 완료, 주소 `https://cs.1pk.kr`(http로 접속하면 https로 이동).
- 전환할 때 앱 쪽 값: `APP_BASE_URL=https://<도메인>`(쿠키에 `Secure`가 붙음), `GOOGLE_CLIENT_ID`·`GOOGLE_CLIENT_SECRET`(·`GOOGLE_ALLOWED_DOMAINS`) 설정 → backend 재시작.
- 되돌리는 절차(`APP_BASE_URL=http://<고정 IP>`로 되돌림, `GOOGLE_*` 비움, 사용자 재로그인)와 HSTS를 `max-age=300`(5분)으로 시작하는 것은 [operations.md 7절](https://github.com/johnbae7/cs-weekly-infra/blob/main/docs/operations.md#7-https-전환-계획)을 따릅니다.

**운영 시간 조건 (인프라 담당, 2026-12-03)**: 인스턴스는 **평일 09~18시(한국 시간)에만 켜져 있습니다**(나머지 시간은 중지, [operations.md 2절](https://github.com/johnbae7/cs-weekly-infra/blob/main/docs/operations.md#2-켜기끄기와-접속)).
- (가) **`purge_pii` CronJob 실행 기준 (2026-12-07 확정, 생성은 인프라 담당. `docs/memo-infra.md` 11-11)**
  - 명령: `python -m scripts.purge_pii --apply --allow-remote` (`--apply`가 없으면 대상 건수만 세고 끝납니다. `--allow-remote`가 없으면 로컬이 아닌 DB에서 멈춥니다)
  - 비밀값·설정: 소유자 계정 비밀값(`MIGRATION_DATABASE_URL`, 마이그레이션 Job용 Secret)과 ConfigMap의 `PII_RETENTION_DAYS=30`. 이 값이 CronJob에 들어가지 않으면 기본값 0이라 "보관 기간이 0입니다"로 끝납니다(종료 코드 1)
  - 시각: `timeZone: "Asia/Seoul"`, `schedule: "0 10 * * 1-5"` (평일 10:00 한국 시간, **가동 시간 안**). `spec.timeZone`은 Kubernetes v1.27부터 정식 기능이고(이 클러스터는 v1.37), 명시하면 kube-controller-manager의 시간대와 무관합니다
  - 10시를 놓쳐도 1시간 안에 클러스터가 켜지면 바로 실행되고(`startingDeadlineSeconds: 3600`), 그보다 늦으면 그날 실행은 건너뛰고 다음 실행일(평일 10시)에 정리됩니다. 09시 직후는 피했고, 실행 결과(Job 성공 여부)를 확인합니다 (2026-12-15 현재 동작에 맞춤)
  - **영향:** 가상 데이터는 접수일이 대부분 30일을 넘어 **첫 실행에서 거의 전부 정리됩니다(되돌릴 수 없음).** 정리되는 것은 상담 행의 개인정보 5칸과 문의내용·처리내용·상품명 속 개인정보 형태, 같은 기간이 지난 보안 기록의 접속 IP입니다. `pii_kinds`는 기록이 있으면 그대로이고 기록이 없던 예전 행은 정리하면서 채웁니다. 업로드 시 검사(R1)·건수·위험도에는 영향이 없습니다(이미 만든 보고서와 판정 기록은 그대로) (2026-12-15 현재 동작에 맞춤)
- (나) 메일 속 링크(보고서·이슈·비밀번호 재설정), 시연, 외부 접속 확인은 **이 시간 안에서만 동작**합니다. 그 밖의 시간에 메일 링크를 누르면 접속되지 않습니다.

**배포에 넣지 않는 변수**: `TEST_DATABASE_URL`·`TEST_MIGRATION_DATABASE_URL`(pytest 전용, 로컬 DB만 허용), `SEED_PASSWORD`(로컬·개발 시드 전용).

- 개발 DB는 각자 로컬 PostgreSQL입니다(공용 Supabase에 연결하지 않음). 배포는 온프레미스 PostgreSQL 18입니다(Tailscale 사설망 + TLS, 2026-12-07 결정. 인프라 저장소 [ADR 0001](https://github.com/johnbae7/cs-weekly-infra/blob/main/docs/adr/0001-onprem-db.md), [operations.md 10절](https://github.com/johnbae7/cs-weekly-infra/blob/main/docs/operations.md)). 배포 DB를 바꿀 때(예: RDS로 되돌릴 경우) 앱은 `DATABASE_URL`·`MIGRATION_DATABASE_URL`만 바꿉니다.
- 메일은 Gmail SMTP로 보냅니다. 인프라는 `SMTP_USER`·`SMTP_PASSWORD`를 Secret으로 넣고, SES용 IAM 권한은 만들지 않습니다. 코드에 SES 발송은 아직 없습니다.
- 나중에 SES로 바꾸면 권한은 **IAM 역할**로 부여합니다. `AWS_ACCESS_KEY_ID`·`AWS_SECRET_ACCESS_KEY`는 쓰지 않습니다.
- frontend 컨테이너는 환경 변수가 없습니다 (빌드 결과 정적 파일만).

## 5. `/metrics` 지표

| 지표 | 종류 | 라벨 | 뜻 |
|---|---|---|---|
| `cs_http_requests_total` | Counter | `method`, `route`, `status` | 요청 수 |
| `cs_http_request_duration_seconds` | Histogram | `method`, `route` | 응답 시간(초) |
| `cs_http_errors_total` | Counter | `method`, `route` | 오류 수 (5xx) |
| `cs_llm_request_duration_seconds` | Histogram | `provider` | LLM 호출 응답 시간(초) |
| `cs_llm_requests_total` | Counter | `provider`, `result` | LLM 호출 수 (`result`: `success`/`failure`) |
| `cs_llm_failures_total` | Counter | `provider`, `reason` | LLM 실패 수 (`reason`: `timeout`/`error`/`invalid_output`/`no_key`) |
| `cs_llm_fallbacks_total` | Counter | `from_provider` | 다음 업체로 넘어간 횟수 |
| `cs_security_events_total` | Counter | `action`, `result` | 보안 이벤트 (`result`: `allowed`/`blocked`) |

- `route`는 실제 주소가 아니라 경로 틀(예: `/api/reports/{report_id}`)이라 라벨 종류가 늘어나지 않습니다.
- `/health`, `/health/ready`, `/metrics` 호출은 요청 수에 넣지 않습니다.
- 403·409 같은 권한·상태 거부는 `status` 라벨과 `cs_security_events_total`로 봅니다.
- 이 밖에 `prometheus_client` 기본 지표(프로세스 CPU·메모리 등)가 함께 나옵니다.
- **Pod당 uvicorn 프로세스는 1개입니다.** 지표가 프로세스 메모리에 저장되므로 `--workers`를 2 이상으로 쓰지 않습니다. 처리량을 늘릴 때는 Pod 수(replica)를 늘립니다.

## 6. 로그

- 파일로 남기지 않고 컨테이너 표준 출력으로 내보냅니다.
- **backend:** 접속 로그는 stdout, 오류 로그는 stderr(uvicorn 기본)이며 둘 다 컨테이너 로그로 수집됩니다. `PYTHONUNBUFFERED=1`로 바로 출력됩니다.
- **frontend:** nginx 접속·오류 로그를 stdout·stderr로 내보냅니다.
- 로그에 개인정보, API 키, 연결 문자열을 남기지 않습니다.

## 7. 종료 처리 (SIGTERM)

- **backend:** uvicorn이 SIGTERM을 받으면 새 요청을 받지 않고, 처리 중인 요청을 마친 뒤 종료합니다. 최대 20초를 기다립니다(`--timeout-graceful-shutdown 20`).
  → Kubernetes `terminationGracePeriodSeconds`는 30초 이상으로 둡니다.
- **생성 중이던 보고서:** 백그라운드 작업이 종료로 끊기면 `GENERATION_FAILED`로 바뀝니다(AD-2, 판정 방법은 9절). 작성자가 다시 생성합니다.
  - 보고서 생성은 최대 약 120초(`LLM_TIMEOUT` 60초 × 업체 2곳)가 걸릴 수 있고(실제 Claude로 주 780~806건은 약 15초) 종료 대기는 20초라, **배포 순간 생성 중이던 보고서는 대부분 실패로 바뀝니다.**
  - 배포·롤백을 빠르게 하려고 이 손실을 받아들입니다. 화면에서 실패 표시와 다시 생성을 쉽게 할 수 있게 합니다.
- **frontend:** nginx 이미지의 기본 정상 종료 신호로 처리 중 연결을 마칩니다.

## 8. DB 마이그레이션

| 항목 | 값 |
|---|---|
| 도구 | Alembic (현재 0001~0009) |
| 실행 명령 | `alembic upgrade head` |
| 실행 위치 | backend 이미지 안 `/app` 폴더 (`MIGRATION_DATABASE_URL` 소유자 계정 필요. 비면 `DATABASE_URL`) |
| 실행 시점 | 새 버전을 배포하기 전 1회. 같은 backend 이미지로 Kubernetes Job 또는 initContainer에서 실행 |
| 개발 중 | 로컬 `backend/` 폴더에서 같은 명령으로 로컬 PostgreSQL에 적용(적용 전 `pg_dump` 백업) |
| 새 마이그레이션 만들기 (백엔드 담당) | `alembic revision --autogenerate -m "설명"` |

**빈 DB를 처음 만드는 순서**: `alembic upgrade head` → `python -m scripts.apply_roles` → 첫 팀장 계정 → 서버 시작 (2026-12-03 임시 DB와 시연용 DB에서 확인, 슈퍼유저가 아닌 소유자 계정으로도 통과. 1~2번은 같은 이미지의 Job에서 소유자 계정 Secret으로 실행)

1. 소유자 계정으로 `alembic upgrade head` (0001~0009)
2. 소유자 계정으로 `python -m scripts.apply_roles` (psql 없이 `db_roles.sql` 실행) → 앱 계정 `cs_app` 생성·권한. 처음에는 `--password-env <변수 이름>`으로 cs_app 비밀번호를 정하고(값은 출력하지 않음) 같은 값을 `DATABASE_URL`에 넣음. 로컬이 아닌 DB는 `--allow-remote`를 붙임
3. 첫 팀장 계정(제안, 팀 결정 전): 배포 DB에는 시드를 돌리지 않습니다. 가입 화면으로 계정을 만든 뒤 소유자 계정으로 역할·상태를 팀장(`reviewer`, `ACTIVE`)으로 바꾸고 `python -m scripts.admin_sql_log --what "…" --table users --rows 1 --allow-remote`로 기록합니다. 팀장 권한을 바로 만드는 스크립트는 두지 않습니다(prd.md 비상 복구). 비밀번호를 잊으면 `python -m scripts.set_password --account <이메일>`. 평소 팀장은 2명을 둡니다
4. 서버 시작(`DATABASE_URL`은 `cs_app`)

- 테이블을 새로 만드는 마이그레이션이 생기면 2번을 다시 실행합니다(여러 번 실행해도 결과가 같음).
- 스크립트(`seed`·`load_samples`·`backfill_reports`·`purge_pii`·`admin_sql_log`)는 DB 주소가 로컬이 아니면 멈추고 `--allow-remote`를 줄 때만 실행합니다. pytest는 로컬 시험 DB만 허용합니다.
- **B-11 확정: A안.** 이미지에 `scripts/`를 넣고(Dockerfile 변경은 인프라 담당 PR), 2번은 마이그레이션 Job, `purge_pii`는 CronJob으로 돌립니다. 소유자 계정 비밀값은 Job·CronJob에만 줍니다. Job 명령에 `--allow-remote`를 명시합니다.
- **순서 의존:** `apply_roles` Job은 인프라 담당의 Dockerfile PR(B-11, 이미지에 `scripts/` 포함)이 반영된 이미지에서만 동작합니다. 그 전 이미지에는 `scripts/`가 없습니다. (반영: 이미지 빌드 워크플로 `build-images.yml`과 같은 PR)
- **2번 실행 계정 조건:** 테이블 소유자이면서 `cs_app`을 만들고 비밀번호를 바꿀 수 있어야 합니다(`CREATEROLE`, PostgreSQL 16 이상은 `cs_app`에 대한 `ADMIN` 권한 → `cs_app`을 만든 계정 또는 RDS 마스터 계정). 권한이 없으면 아무것도 바꾸지 않고 오류 코드(42501)와 안내만 출력하고 멈춥니다(연결 문자열·비밀번호는 출력하지 않음). **어느 계정으로 Job을 돌릴지는 인프라 담당 결정 사항**입니다(질문: `docs/memo-infra.md` 11번). → 결정: 온프레미스 DB의 소유자 계정 `cs_owner`(`CREATEROLE`, 슈퍼유저 아님).
- **비밀번호는 평문으로 보내지 않습니다**(2026-12-03): `apply_roles`가 SCRAM-SHA-256 값을 만들어 `ALTER ROLE … PASSWORD '<SCRAM 값>'`으로 보냅니다. DB 서버 문장 로그(`log_statement`)에 평문이 남지 않습니다. SASLprep 정규화를 하지 않으므로 비밀번호는 ASCII로 정합니다. **배포용 cs_app 비밀번호는 인프라 담당이 ASCII 값(`openssl rand -base64 32` 등)으로 생성**합니다(PR #4 답변, 2026-12-03).
- **PostgreSQL 15 미만이면** `public` 스키마의 CREATE 권한이 PUBLIC에 남아 `cs_app`도 테이블을 만들 수 있으므로 `REVOKE CREATE ON SCHEMA public FROM PUBLIC;`을 한 번 실행해야 합니다(15 이상은 기본으로 없음). RDS 버전 확인 필요(질문: `docs/memo-infra.md` 11번). → 결정: 배포 DB는 PostgreSQL 18이라 실행하지 않아도 됩니다(2026-12-07).

## 9. 배포 방식 (인프라)

| 항목 | 값 |
|---|---|
| 외부 노출 | **Ingress** (Q-9). Ingress Controller(Traefik, 12/3 설치)가 고정 IP로 요청을 받아 `/api`는 backend, `/`는 frontend로 보냅니다. kubeadm 클러스터에 클라우드 컨트롤러 매니저(`LoadBalancer` 타입 Service를 AWS 로드밸런서로 만들어 주는 구성 요소)를 설치하지 않으므로 `LoadBalancer` 타입은 쓰지 않습니다 |
| Pod 수 | backend 2개, frontend 2개 (시작 값) |
| 배포 전략 | 롤링 업데이트(rolling update). 새 Pod가 Ready가 된 뒤 옛 Pod를 하나씩 종료 |
| 상태 확인 | liveness `/health`, readiness `/health/ready` (3절 분리안 그대로) |
| 반영 방식 | 6443(API 서버)은 외부에 열지 않습니다. 클러스터 안 **Argo CD가 인프라 저장소 변경을 가져가는 방식(pull GitOps)**. 앱 저장소 Actions는 linux/arm64 이미지 빌드 → GHCR 업로드(태그 = 커밋 SHA) → 인프라 저장소의 이미지 태그를 바꾸는 커밋까지 합니다. 롤백은 그 커밋을 되돌림. **1차 배포(12/4)는 인프라 담당이 SSM 터널로 직접**, Argo CD는 12/16 통합 전에 붙임 → 실제: 2026-12-15 Argo CD 적용(자동 Sync). Actions는 이미지 태그 변경 **PR까지만** 만들고 사람이 머지하면 배포됨. 롤백은 그 머지를 되돌리는 PR ([operations.md 6절](https://github.com/johnbae7/cs-weekly-infra/blob/main/docs/operations.md#6-배포-방식)). Actions가 인프라 저장소에 쓰는 토큰의 범위는 확인 필요(`docs/memo-infra.md` 11-8) → 결정: GitHub App 토큰, 인프라 저장소의 contents·pull requests만(2026-12-15) |

**backend 프로세스는 항상 여러 개가 동시에 떠 있다고 보고 만듭니다.**
replica를 1로 줄여도 롤링 업데이트 중에는 새 Pod와 옛 Pod가 함께 떠 있습니다. Pod 수를 늘리거나 Pod가 재시작될 때도 마찬가지입니다.

**AD-2 (끊긴 보고서 정리) 판정 방법** (아래 1~3대로 구현됨: `GENERATION_MAX_SECONDS` 300초, `GENERATION_SWEEP_SECONDS` 60초마다)
- "시작할 때 `GENERATING`을 전부 실패 처리"하면, 다른 Pod가 정상적으로 생성 중인 보고서까지 `GENERATION_FAILED`가 됩니다. 그 Pod는 생성을 계속하고, 끝나면 `PENDING_APPROVAL`로 덮어써 상태가 거꾸로 바뀝니다.
- 그래서 아래처럼 판정합니다. 구체적인 구현은 백엔드에서 정합니다.
  1. 생성 시작 시각을 저장하고, **최대 생성 시간을 넘긴 `GENERATING`만** 실패 처리 (예: 5분)
  2. 시작할 때 한 번만이 아니라 **주기적으로** 실행 (Pod가 죽으면 대신할 Pod가 바로 떠서, 그 순간에는 아직 기준 시간이 지나지 않음)
  3. 생성 완료를 기록할 때 **`status = 'GENERATING'`인 경우에만** 갱신 (이미 실패 처리된 보고서를 덮어쓰지 않음)

## 10. 변경 기록

| 날짜 | 변경 | 작성 |
|---|---|---|
| 2026-11-25 | 최초 작성 (인프라 담당 요청 반영: health 분리, 비밀값 표시, 지표, 상대 경로, 로그·비루트·포트, SIGTERM, 마이그레이션) | 팀장 |
| 2026-11-25 | 인프라 담당 리뷰 반영: Node 24, nginx 1.30, DB 연결 시간 제한 3초, JWT_SECRET 검사, Pod당 프로세스 1개, SES는 IAM 역할 | 팀장 |
| 2026-11-30 | 이미지 플랫폼 `linux/arm64` 명시. 인프라 배포 방식(9절) 추가: Ingress, Pod 2개, 롤링 업데이트, AD-2 판정 방법. 메일 Gmail SMTP 반영, 생성 시간과 종료 대기 차이 명시, 업로드 최대 크기 자리 추가 | 인프라 담당 |
| 2026-11-30 | 팀장 리뷰 반영: 업로드 최대 크기(앱 5MB·5,000행, Ingress 10MB), `MAIL_FROM`은 `SMTP_USER`와 같은 주소, 종료 대기 20초 유지 확정, AD-2는 팀 회의에서 확정 | 인프라 담당 |
| 2026-12-03 | 코드에 맞춰 개정(인프라 담당 리뷰 전, 팀 저장소 반영 때 리뷰 필요): 4절 환경 변수 전체(`MIGRATION_DATABASE_URL`·`SESSION_SECRET`·`PII_RETENTION_DAYS` 등), Groq 제외·`LLM_PROVIDER_ORDER` 기본 `claude,gemini`, 개발 DB는 로컬 PostgreSQL, 3절 같은 도메인 조건·`X-Forwarded-For`, 8절 마이그레이션 0009와 마이그레이션 → `db_roles.sql` → 첫 팀장 계정 순서, `scripts/`가 이미지에 없음(B-11), 2절 ARM 점검 결과, 7절 생성 최대 시간 120초, AD-2 구현 반영 | 팀장 |
| 2026-12-03 | 4절에 `MAIL_AUTH_PROVIDER` 추가(인증 메일만 따로 보내는 방식, 비면 `MAIL_PROVIDER`. 배포는 비워 둠). 인프라 담당 리뷰 전 | 팀장 |
| 2026-12-03 | 인프라 담당 검토 의견 반영: B-11 A안 확정(이미지에 `scripts/`, Dockerfile은 인프라 담당 PR), 8절 순서에 `python -m scripts.apply_roles`(psql 없이), Ingress Controller(Traefik 예정), `X-Forwarded-For` 마지막 값 동의(SNAT 없이, 배포 뒤 `security_events`로 확인), Traefik RateLimit 이중 적용(값은 Ingress 설치 때), 1차 배포 `APP_BASE_URL=http://<고정 IP>`·`GOOGLE_*` 비움, Secret 서버용·마이그레이션 Job용 분리, ConfigMap 필수값 | 팀장 |
| 2026-12-03 | PR #4 보완(인프라 담당 검토 대상): 8절 `apply_roles` 실행 계정 조건(CREATEROLE·ADMIN), 비밀번호 SCRAM 값으로 전송, PostgreSQL 15 미만 `REVOKE CREATE ON SCHEMA public FROM PUBLIC`, Dockerfile PR 뒤에만 동작, 3절 SNAT 시 횟수 제한 공유와 1차 배포 점검 항목 | 팀장 |
| 2026-12-03 | 인프라 담당 공유 반영: X-Forwarded-For 확인 완료(3절), 클러스터 구성·4주차 포트 점검 목록·배포 방식 질문(memo-infra 11·12번) | 팀장 |
| 2026-12-04 | 인프라 답변 반영(인프라 저장소 `docs/operations.md`): 9절 Traefik(12/3 설치)·반영 방식(pull GitOps, Argo CD, 1차 배포는 SSM 터널로 직접), 8절 배포용 cs_app 비밀번호는 인프라 담당이 ASCII로 생성, 4절 1차 배포 조건(가상 데이터·테스트 계정만)·https 전환 계획(12/8 → 12/10 → 12/11)·운영 시간 조건(평일 09~18시, `purge_pii` CronJob 시각과 `timeZone`) | 팀장 |
| 2026-12-07 | 4절 개인정보 보관 기간 30일 확정(팀장 결정): ConfigMap 필수값에 `PII_RETENTION_DAYS=30`(접수일시 기준), `purge_pii` CronJob 실행 기준(명령·비밀값·`timeZone`·`schedule`)과 첫 실행 영향. 코드 기본값 0은 그대로. 10절의 2026-12-04 줄을 날짜순으로 옮김, 9절 표기 "Traefik, 12/3 설치" | 팀장 |
| 2026-12-15 | 현재 사실로 맞춤(인프라 담당 확인 필요): 배포 DB 표기를 온프레미스 PostgreSQL 18로(4·8절), `APP_BASE_URL` `https://cs.1pk.kr`와 12/10 https 전환 완료(4절, 되돌리는 절차는 유지), Argo CD 적용·이미지 태그 변경 PR·GitHub App 토큰(9절). 값과 약속은 바꾸지 않음 | 팀장 |
| 2026-12-15 | 확정 값 반영(인프라 담당 확인 필요): 3절 Traefik 횟수 제한(분당 20회, 순간 10회)·backend 메모리 한도 768Mi, 4절 `REDELIVER_STALE_MINUTES`(기본 10분) 추가, `MAIL_AUTH_PROVIDER` 배포 값 `smtp` | 팀장 |
| 2026-12-15 | 4절 운영 시간 조건 (가) `purge_pii` CronJob(인프라 담당 확인 필요): 10시를 놓쳤을 때의 동작을 실제 설정(`startingDeadlineSeconds: 3600`)에 맞춤, 영향 범위에 상품명 추가·pii_kinds 설명 정정 | 팀장 |
| 2026-12-16 | 3절(인프라 담당 확인 필요): Traefik `/api` 전체 요청 제한(초당 평균 50회, 순간 50회, 전체 합계, 인프라 PR #35·#36) 추가, `/health`·`/metrics`는 DB 연결 대기 중에도 응답(PR #17) | 팀장 |
