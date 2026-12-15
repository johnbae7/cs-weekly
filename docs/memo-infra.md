# 인프라 담당에게 전하는 메모 (2026-12-03 기준)

앱 저장소에서 바뀐 것 중 배포 설정에 영향을 주는 것만 모았습니다. 근거는 `README.md`, `docs/prd.md` 11장·12.4, `.env.example`입니다.
`docs/contract.md`는 12/3에 코드에 맞춰 고쳤고(아래 6번), 인프라 담당 검토 답변은 10번에 정리해 contract.md에 반영했습니다. 값이 다르면 이 메모가 아니라 `.env.example`과 코드가 기준입니다.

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
2. `python -m scripts.apply_roles` (psql 없이 `db_roles.sql` 실행. 앱 계정 `cs_app` 권한. 처음이면 `--password-env <변수 이름>`으로 비밀번호를 정함, 값은 출력하지 않음. 로컬이 아니면 `--allow-remote`)
3. `python -m scripts.seed` (시드 계정·수신자)
4. 필요하면 `load_samples`, `backfill_reports --approve --mock-only`

- 2026-12-03에 빈 임시 DB와 시연용 DB(`cs_weekly_demo`)에서 이 순서로 만들어 확인했습니다. 슈퍼유저가 아닌 소유자 계정으로도 통과했습니다.
- 테이블을 새로 만드는 마이그레이션이 생기면 `python -m scripts.apply_roles`를 다시 실행해야 합니다(여러 번 실행해도 결과가 같음).
- 배포 DB에는 3·4번(시드·샘플)을 돌리지 않습니다. 배포 순서는 `alembic upgrade head` → `python -m scripts.apply_roles` → 첫 팀장 계정 → 서버 시작입니다(contract.md 8절).
- `seed`·`load_samples`·`backfill_reports`·`purge_pii`·`admin_sql_log`는 DB 주소가 로컬이 아니면 멈춥니다. 배포 DB에서 돌릴 때는 대상을 확인하고 `--allow-remote`를 붙입니다.
- pytest는 로컬 DB에서만 돕니다(로컬이 아닌 시험 DB 주소는 거부).

## 3. 주기적으로 돌릴 것 (앱 안에 스케줄러가 없음)

- `python -m scripts.purge_pii --days <N> --apply`: 보존 기간이 지난 상담의 개인정보 열과 본문 속 개인정보를 지웁니다. 되돌릴 수 없으므로 먼저 백업합니다. 주기와 기간은 아직 정하지 않았습니다. → 결정: 30일, 평일 10시 CronJob(2026-12-07, 11-11). 배포에서는 아직 꺼 둠. 인프라 담당이 다음 기동 때 백업·건수 확인 뒤 켤 예정(2026-12-15). (2026-12-15 현재 동작에 맞춤)
- 운영자가 DB를 직접 고쳤을 때 `python -m scripts.admin_sql_log …`로 기록을 남깁니다.

## 4. 로그

- 앱의 INFO 로그가 표준 출력으로 나갑니다(게시 결과, Claude 사용량 토큰 수 등). 형식: `시각 수준 모듈 메시지`. 본문·주소·개인정보는 남기지 않습니다.
- 보안 기록(`security_events`)에 접속 IP 열이 생겼습니다. IP는 `X-Forwarded-For`의 **마지막 값**을 씁니다. Ingress Controller(Traefik, 12/3 설치)가 이 헤더의 끝에 실제 접속 주소를 붙이는 구성이어야 맞는 값이 남습니다. 같은 값으로 로그인·가입 횟수 제한도 겁니다. → 인프라 담당 동의: SNAT 없이 구성하고 배포 뒤 `security_events`로 확인(10번).

## 5. 아직 정해지지 않은 것

- RDS로 옮기는 시점(개발·시험은 로컬 PostgreSQL에서 합니다). → 결정: RDS 대신 온프레미스 PostgreSQL 18(2026-12-07, 인프라 저장소 `docs/adr/0001-onprem-db.md`).
- 생성 시간: 실제 Claude로 주 780~806건 2회, 업로드부터 초안까지 약 14~17초였습니다(로컬). `LLM_TIMEOUT`·`GENERATION_MAX_SECONDS` 기본값 안입니다.
- 요청 횟수 제한과 생성 동시 실행 수는 프로세스 메모리에 둡니다. 백엔드 파드를 2개 이상 띄우면 파드마다 따로 셉니다.

## 6. `docs/contract.md` 개정 (2026-12-03, 리뷰 필요)

전에 다르던 3가지(`SESSION_SECRET`·`PII_RETENTION_DAYS`·`MIGRATION_DATABASE_URL` 없음, `LLM_PROVIDER_ORDER` 예시에 groq, DB 설명이 Supabase)를 고쳤고, 아래를 더했습니다. 팀 저장소에 반영할 때 리뷰어로 지정하겠습니다.

- 4절: 환경 변수 전체(분류별 표), 배포에 넣지 않는 변수(`TEST_*`, `SEED_PASSWORD`), `API_DOCS_ENABLED=false`·`MAIL_PROVIDER=smtp`·`SHOW_PII_IN_RAW_ROWS=false`는 운영 필수값
- 3절: 화면과 API는 **같은 도메인**이어야 함(세션 쿠키 `SameSite=Strict`·경로 `/api/auth/session`, `Origin` 검사, CORS 없음). `X-Forwarded-For` 마지막 값
- 8절: 0009까지, 마이그레이션 → `db_roles.sql` → 첫 팀장 계정(제안) 순서, `scripts/`는 이미지에 없음
- 2절: ARM 점검 결과(아래 9번), 7절: 생성 최대 시간 120초(업체 2곳), 9절: AD-2 구현 반영

## 7. 배포 환경에서 스크립트 돌리는 방법 (B-11) → **A안으로 확정(2026-12-03, 10번)**

backend 이미지에는 `app/`·`alembic.ini`·`migrations/`만 들어갑니다. `scripts/`(`db_roles.sql`, `admin_sql_log`, `purge_pii`, `set_password`, `seed` 등)는 없습니다(→ 실제: PR #6, 2026-12-08부터 `scripts/`가 들어갑니다). 배포 DB에서 필요한 것은 `db_roles.sql`(처음 1회, 테이블이 늘 때), `purge_pii`(주기), `admin_sql_log`·`set_password`(가끔)입니다.

| 안 | 방법 | 좋은 점 | 걱정 |
|---|---|---|---|
| A. 이미지에 `scripts/` 포함 | Dockerfile에 `COPY scripts ./scripts` 한 줄. 마이그레이션 Job과 같은 방식으로 Job·CronJob 실행 | 클러스터 안에서 RDS에 바로 닿음. `purge_pii`를 CronJob으로 | 서버 Pod에도 관리 스크립트가 들어감(소유자 계정 비밀값은 Job에만 주면 서버 Pod에서는 못 씀). 이미지 크기는 몇 KB |
| B. 관리용 이미지를 따로 | 같은 Dockerfile에 대상(`--target admin`)을 하나 더 두고 `scripts/`를 그 이미지에만 넣음 | 서버 이미지는 지금 그대로 | 이미지가 2개, 빌드 워크플로 수정 |
| C. 운영자 PC에서 터널 | SSM 포트 포워딩·배스천으로 RDS에 붙어 로컬 `backend/`에서 실행(`--allow-remote`) | 이미지·클러스터 변경 없음 | 사람이 매번 해야 함. 주기 실행(`purge_pii`)에 안 맞음. 터널 권한 관리 |

- **확정: A안 + 소유자 계정 비밀값은 Job·CronJob에만.** Dockerfile 변경(`COPY scripts ./scripts`)은 인프라 담당 PR로 합니다. 앱 쪽 PR에서는 Dockerfile을 바꾸지 않았습니다.
- psql이 이미지에 없으므로 `db_roles.sql`은 `python -m scripts.apply_roles`로 실행합니다(2026-12-03 추가).
- 스크립트는 DB 주소가 로컬이 아니면 `--allow-remote` 없이는 멈춥니다. Job 명령에 이 옵션을 명시해야 합니다.

## 8. 질문: Ingress에서 요청 횟수 제한을 할 수 있는지 → **답변: Traefik RateLimit 이중 적용(10번)**

- 지금 로그인·가입·생성 횟수 제한은 앱이 **파드 메모리**에서 셉니다. 파드가 2개면 제한이 사실상 2배가 되고, 파드가 재시작되면 초기화됩니다.
- Ingress Controller에서 IP별 제한(예: ingress-nginx의 `limit-rps`·`limit-connections` 어노테이션, 또는 쓰는 컨트롤러의 같은 기능)을 `/api/auth/login`, `/api/auth/signup`, `/api/auth/password/forgot`에 걸 수 있는지 알려 주십시오. 된다면 앱 제한은 그대로 두고(이중) 앞단 제한을 더하는 쪽을 생각하고 있습니다.
- 앞단 제한을 걸 때도 앱이 보는 IP(`X-Forwarded-For`의 마지막 값)가 실제 접속 주소여야 합니다.

## 9. CI 변경과 Docker 점검 (2026-12-03)

- `backend-ci.yml`: PostgreSQL 18 서비스 컨테이너를 붙여 **DB 시험까지 CI에서 돕니다**(전에는 DB 시험이 모두 건너뛰어짐). 주소는 `localhost`라 시험의 '로컬 DB만' 안전장치를 통과합니다. 비밀번호는 일회용 컨테이너 전용 값이고 `JWT_SECRET`은 실행할 때마다 만듭니다. 시험이 `data/`·`.env.example`을 읽으므로 이 두 경로가 바뀌어도 돌게 했습니다.
- `frontend-ci.yml`: `npm test`(화면 시험 5개)를 빌드 전에 돌립니다. 워크플로 파일을 바꾸면 main push에서도 돕니다.
- 이미지 빌드·업로드 워크플로는 아직 없습니다(인프라 담당 작업). 로컬에 docker가 없어 이미지는 빌드해 보지 않았습니다. → 실제: `build-images.yml`이 있습니다(PR #6, 2026-12-08). PR에서는 빌드만 하고, `main`에 `backend/`·`frontend/` 변경이 머지되면 linux/arm64 이미지를 GHCR에 올린 뒤(태그 `sha-<커밋>`) 인프라 저장소에 이미지 태그 변경 PR을 만듭니다(PR #9, 2026-12-15).
- Dockerfile 점검(빌드 없이): 지금 의존성·0009·템플릿 경로와 맞아 고칠 것이 없었습니다. `requirements.txt`는 모두 aarch64 휠이 있고, `package-lock.json`에 esbuild·rollup의 linux-arm64-musl이 들어 있습니다. GitHub 기본 실행기는 x86이라 arm64 이미지는 buildx(QEMU) 또는 ARM 실행기가 필요합니다.

## 10. 인프라 담당 검토 답변 (2026-12-03, 팀 저장소 PR #3 검토)

| 항목 | 답변 | 앱 쪽 반영 |
|---|---|---|
| Ingress | Ingress Controller는 Traefik 예정(ALB 아님) | contract.md 9절·이 메모 4번 표기 수정 |
| B-11 | A안. 이미지에 `scripts/` 포함, 소유자 계정 비밀값은 Job·CronJob에만. Dockerfile 변경은 인프라 담당 PR | `scripts/apply_roles.py` 추가(psql 없이), contract.md 2·8절 |
| 접속 IP | `X-Forwarded-For` 마지막 값에 동의. Ingress Controller는 SNAT 없이 구성. 배포 뒤 `security_events.ip`로 확인 | contract.md 3절 |
| 요청 횟수 제한 | 로그인·가입·비밀번호 찾기에 Traefik `RateLimit`을 앱 제한과 **이중**으로. 값은 Ingress 설치 때 | 앱 제한은 그대로. contract.md 3절 |
| 1차 배포 주소 | `APP_BASE_URL=http://<고정 IP>`. 도메인 전까지 `GOOGLE_*` 비움 → 결정: `https://cs.1pk.kr`(2026-12-10 전환) | 아래 확인 결과. contract.md 4절 |
| Secret | 서버용과 마이그레이션 Job용으로 분리 | contract.md 4절(어느 값이 어느 Secret인지) |
| ConfigMap | `API_DOCS_ENABLED=false`, `MAIL_PROVIDER=smtp`, `SHOW_PII_IN_RAW_ROWS=false` | contract.md 4절 |

**http 고정 IP 배포 확인 (코드와 시험 `backend/tests/test_http_ip_deploy.py`)**

- 세션 쿠키: `APP_BASE_URL`이 `https://`가 아니면 `Secure`를 붙이지 않으므로 http에서도 쿠키가 저장되고 새로고침 로그인이 됩니다(`HttpOnly`, `SameSite=Strict`, 경로 `/api/auth/session`은 그대로).
- `Origin` 검사: `APP_BASE_URL`의 `scheme://host[:port]`와 브라우저의 `Origin`을 비교합니다. `http://<고정 IP>`면 통과합니다. **`APP_BASE_URL`에 `:80`을 적으면 브라우저 Origin(포트 생략)과 달라져 403**이므로 포트 없이 적습니다. https·다른 IP·다른 포트는 403입니다.
- 메일 링크: `http://<고정 IP>/view/{id}`, `/reports/{id}`, `/issues`, 비밀번호 재설정 `/reset-password#…`로 만들어집니다(끝의 `/`는 무시).
- Google 로그인: `GOOGLE_CLIENT_ID`·`GOOGLE_CLIENT_SECRET`이 비면 꺼지고 화면에 버튼이 나오지 않습니다.
- 안 되는 것(고치지 않음): http는 보안 컨텍스트가 아니라 **PWA 설치(서비스 워커 등록)는 되지 않습니다.** 앱은 오류 없이 건너뜁니다. 그리고 http라 로그인 비밀번호·토큰이 암호화되지 않은 채 오갑니다. 실제 데이터를 넣기 전에 https(도메인·인증서)가 필요합니다. → 실제: 2026-12-10 https로 전환했습니다.

## 11. 인프라 담당에게 묻는 것 (2026-12-03, 팀 저장소 PR #4 / 2026-12-04 답변 반영 / 2026-12-07 요청 추가)

답변 문서: 인프라 저장소 [`docs/operations.md`](https://github.com/johnbae7/cs-weekly-infra/blob/main/docs/operations.md) (읽기만, 인프라 담당 관리)

**해결**

| 번호 | 질문 | 답변(2026-12-03) | 문서 |
|---|---|---|---|
| 11-3 | Traefik 앞 SNAT·실제 접속 IP | 해결. Traefik을 작업 노드 1대에 hostPort로 노출해 SNAT 없이 실제 접속 IP가 전달되고, 가짜 `X-Forwarded-For`는 Traefik이 버림(시험 앱 whoami로 확인). `security_events.ip` 값은 **앱 배포 뒤 인프라 담당이 같은 절에 추가**. 1차 배포 점검 항목 '`security_events.ip`에 실제 사용자 IP가 찍히는지'는 앱 쪽 확인으로 유지 | [5절](https://github.com/johnbae7/cs-weekly-infra/blob/main/docs/operations.md#5-실제-접속-ip-전달-확인-보안-검증-증거) |
| 11-5 | 이미지 빌드 뒤 클러스터 반영 방식 | 해결. 6443은 열지 않음. 클러스터 안 **Argo CD가 인프라 저장소 변경을 가져가는 방식(pull GitOps)**. Actions는 linux/arm64 이미지 빌드 → GHCR 업로드(태그 = 커밋 SHA) → 인프라 저장소의 이미지 태그를 바꾸는 커밋까지. **1차 배포(12/4)는 인프라 담당이 SSM 터널로 직접**, Argo CD는 12/16 통합 전에 붙임 → 실제: 2026-12-15 Argo CD 적용(자동 Sync). Actions는 태그 변경 PR까지 만들고 머지는 사람이 함 | [6절](https://github.com/johnbae7/cs-weekly-infra/blob/main/docs/operations.md#6-배포-방식) |
| 11-6 | 노드 간 보안 그룹·외부 공개 포트 | 해결. 노드 간은 **보안 그룹 자기 참조**(노드끼리만). 외부(0.0.0.0/0)는 **80 하나**(443은 12/3 닫음, https 전환 때 엶) → 실제: 2026-12-10부터 80·443 | [1절](https://github.com/johnbae7/cs-weekly-infra/blob/main/docs/operations.md#1-외부-노출-범위-2026-12-03-확인) |
| 11-7 | kubelet-serving CSR 승인 기준 | 해결. 서명자 `kubernetes.io/kubelet-serving`, 요청자 `system:node:<노드명>`, 주체 CN·O, SAN이 그 노드 자신의 이름·사설 IP만인지 대조, 하나라도 다르면 거부. 12/3 승인 3건 기록 | [3절](https://github.com/johnbae7/cs-weekly-infra/blob/main/docs/operations.md#3-kubelet-서버-인증서csr-승인-기준) |

**남은 질문**

| 번호 | 질문 | 배경 |
|---|---|---|
| 11-1 | `apply_roles` Job을 **어느 DB 계정**으로 돌릴까요? (RDS 마스터 계정 / 별도 소유자 계정) | 실행 계정은 테이블 소유자이면서 `cs_app`을 만들고 비밀번호를 바꿀 수 있어야 합니다(`CREATEROLE`, PostgreSQL 16 이상은 `cs_app`에 대한 `ADMIN` → `cs_app`을 만든 계정 또는 마스터 계정). 권한이 없으면 오류(42501)와 안내만 출력하고 아무것도 바꾸지 않습니다. contract.md 8절 → 결정: 소유자 계정 `cs_owner`(슈퍼유저 아님, 2026-12-07) |
| 11-2 | RDS PostgreSQL **버전**은 몇인가요? | 15 미만이면 `public` 스키마 CREATE 권한이 PUBLIC에 남아 `REVOKE CREATE ON SCHEMA public FROM PUBLIC;`을 한 번 실행해야 합니다. 16 이상이면 11-1의 ADMIN 조건이 적용됩니다 → 결정: RDS가 아니라 온프레미스 PostgreSQL 18(2026-12-07). `REVOKE`는 필요 없음 |
| 11-4 | Dockerfile PR(B-11, 이미지에 `scripts/`)은 **언제** 올리나요? | 인프라 담당이 올리기로 함(이미지 빌드 워크플로와 함께, PR #3 검토 답변). **시점만 미정.** `apply_roles` Job은 그 PR이 반영된 이미지에서만 동작합니다 → 해결: PR #6(2026-12-08 머지) |
| 11-8 | 앱 저장소 Actions가 인프라 저장소에 쓰는 토큰을 **인프라 저장소 한 곳·쓰기 최소 권한**(fine-grained 토큰 또는 GitHub App)으로 할까요? | 11-5 방식에서 Actions가 인프라 저장소에 이미지 태그 커밋을 합니다. 토큰이 새면 배포 내용을 바꿀 수 있으므로 범위를 저장소 하나·필요한 권한만으로 좁힙니다. operations.md 6절은 "fine-grained 토큰 또는 GitHub App, 대안은 Argo CD Image Updater"까지만 적혀 있어 **확인 필요** → 결정: GitHub App(인프라 저장소의 contents·pull requests만), PR 생성까지만 하고 머지는 사람이 함(2026-12-15) |
| 11-9 | 앱 네임스페이스에서 **메타데이터 주소(169.254.169.254)로 가는 통신을 막을까요?** (예: Calico NetworkPolicy) | 노드는 IMDSv2 hop limit 2라(인프라 저장소 `terraform/main/compute.tf`) 노드 위 모든 파드가 노드 IAM 역할을 쓸 수 있습니다. 지금 노드 역할에는 SSM 권한만 있지만, Parameter Store·S3 권한을 추가하기 **전에** 앱 파드가 그 권한을 얻지 못하게 막는 것을 제안합니다 → 해결: 인프라 저장소 NetworkPolicy로 막음(차트 값 `blockImds: true`, 2026-12-08) |
| 11-10 | 모니터링(Prometheus·Grafana·Discord 알림, 기획 W3)은 **어디까지 진행됐고 언제** 붙나요? | 인프라 저장소 README에 "이어서 추가"로만 적혀 있어 **확인 필요**. 앱은 `/metrics`(contract.md 5절)를 이미 제공합니다 → 해결: kube-prometheus-stack 설치, Grafana 대시보드, Discord 알림(2026-12-15). Grafana 공개 방식은 정하는 중 |

**요청**

| 번호 | 요청 | 내용 |
|---|---|---|
| 11-11 | `purge_pii` **CronJob을 만들어 주십시오** (개인정보 보관 기간 30일, 팀장 결정 2026-12-07) | 명령 `python -m scripts.purge_pii --apply --allow-remote`(`--apply`가 없으면 건수만 셈). 소유자 계정 비밀값(`MIGRATION_DATABASE_URL`)과 ConfigMap `PII_RETENTION_DAYS=30`을 넣습니다. 시각은 `timeZone: "Asia/Seoul"`, `schedule: "0 10 * * 1-5"`(평일 10시, 가동 시간 09~18시 안). 이미지에 `scripts/`가 들어간 뒤에만 동작합니다(11-4). **첫 실행에서 가상 데이터의 개인정보가 거의 전부 정리되고 되돌릴 수 없습니다.** contract.md 4절 운영 시간 조건 (가) → 실제: CronJob 설정은 만들어졌고(`purgePii.enabled: false`) 배포에서는 아직 꺼 둠. 인프라 담당이 다음 기동 때 백업·건수 확인 뒤 켤 예정(2026-12-15) (2026-12-15 현재 동작에 맞춤) |

- 참고: `apply_roles --password-env`는 비밀번호를 평문으로 보내지 않고 SCRAM-SHA-256 값을 만들어 보냅니다(DB 서버 문장 로그에 평문이 남지 않음). SASLprep 정규화를 하지 않으므로 **배포용 cs_app 비밀번호는 인프라 담당이 ASCII 값(`openssl rand -base64 32` 등)으로 생성**합니다(PR #4 답변, 2026-12-03).

## 12. 클러스터 구성 (2026-12-03 인프라 담당 공유)

| 항목 | 내용 |
|---|---|
| 클러스터 | kubeadm, 노드 3대: 관리 노드(컨트롤 플레인) t4g.medium 1 + 작업 노드 t4g.large 2, Ubuntu 24.04 arm64, Kubernetes v1.37, CNI는 Calico(VXLAN). Traefik은 작업 노드 1대(고정 IP)에 hostPort 80·443, Pod 1개(그 노드가 멈추면 Ingress도 멈추는 단일 장애 지점. 인프라 담당이 알고 선택) |
| 노드 접속 | SSM Session Manager. 22(SSH)·6443(API 서버)은 외부에 열지 않음. `kubectl`은 SSM 포트 포워딩으로 사용 |
| metrics-server | `serverTLSBootstrap`으로 kubelet 인증서 검증 유지(`--kubelet-insecure-tls` 미사용). kubelet-serving CSR은 내용 확인 뒤 수동 승인(기준은 11-7) |
| Traefik | 실제 접속 IP가 앱까지 전달되는 것과, 가짜 `X-Forwarded-For` 헤더를 Traefik이 버리는 것을 확인함(11-3) |
| 노드 간 보안 그룹 | 현재 전체 허용(보안 그룹 자기 참조, 노드끼리만). 외부에 열린 포트는 80 하나(→ 실제: 2026-12-10부터 80·443). 4주차 보안 점검 때 kubeadm·Calico 필요 포트 기준으로 좁힐 예정(11-6, operations.md 8절) |

**4주차 보안 그룹 축소 때 확인할 포트**

| 포트·프로토콜 | 용도 | 허용 범위 |
|---|---|---|
| 6443/TCP | Kubernetes API 서버 | 노드 간(외부는 닫음, `kubectl`은 SSM 포트 포워딩) |
| 10250/TCP | kubelet(metrics-server 포함) | 노드 간 |
| 2379–2380/TCP | etcd | 컨트롤 플레인만 |
| 10257/TCP, 10259/TCP | controller-manager, scheduler | 컨트롤 플레인(노드 간) |
| 179/TCP | Calico BGP | VXLAN 모드에서 사용 여부 **확인 필요**(operations.md 8절) |
| 4789/UDP | Calico 캡슐화: **VXLAN**(AWS source/dest check 때문에 항상 VXLAN) | 노드 간 |
| 5473/TCP | Calico Typha(**사용 중**) | 노드 간 |
| 30000–32767/TCP | NodePort(쓰는 경우만) | 필요한 범위만 |
| 80/TCP | 앱 공개. 외부는 **80/TCP 하나**(443은 https 전환 때, 2026-12-03 인프라 담당 확인) → 실제: 2026-12-10부터 80·443 | 외부(0.0.0.0/0)는 이것만 |

**포트를 좁힌 직후 시험 순서**

1. 노드 상태: `kubectl get nodes`가 모두 `Ready`, `kubectl get pods -A`에 `calico-node`·`coredns`가 `Running`이고 재시작 수가 늘지 않는지
2. 파드 간 통신: 서로 다른 노드에 뜬 파드끼리 통신되는지(예: 임시 파드에서 다른 노드의 백엔드 Service로 `/health` 요청), DNS 이름 조회가 되는지
3. 지표: `kubectl top nodes`, `kubectl top pods -A`가 값을 내는지(metrics-server → kubelet 10250)
4. 앱 접속: 외부에서 `https://cs.1pk.kr/`(화면)와 `/health/ready`가 200인지, 로그인 뒤 `security_events.ip`에 실제 접속 IP가 찍히는지
5. 외부 차단: 외부에서 22·6443·10250 등 80·443 외 포트가 닫혀 있는지
6. 문제가 생기면 바로 되돌릴 수 있게, 좁히기 전 보안 그룹 규칙을 기록해 둡니다
