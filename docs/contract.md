# 앱 ↔ 인프라 약속값

인프라 배포가 이 문서의 값에 맞춰 설정됩니다.
**이 문서를 바꾸는 PR은 인프라 담당을 리뷰어로 지정**합니다 (`.github/CODEOWNERS`).
바꾸는 순서: 이 문서 → 앱 코드 → 인프라 저장소 설정.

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

## 3. 경로

| 경로 | 받는 곳 | 용도 | 외부 공개 |
|---|---|---|---|
| `/api/...` | backend:8000 | 업무 API. Ingress는 경로를 바꾸지 않고 그대로 전달 | 공개 |
| `/` | frontend:8080 | 화면 | 공개 |
| `/health` | backend | **프로세스 상태만** 확인, DB 확인 안 함 → 항상 200 (liveness) | 비공개 |
| `/health/ready` | backend | **DB 연결 확인** → 정상 200, 실패 503 (readiness) | 비공개 |
| `/metrics` | backend | Prometheus 지표 | 클러스터 내부만 |
| `/` | frontend | 프론트 상태 확인 → 200 | 비공개 |

- 프론트는 백엔드를 **상대 경로 `/api`**로만 호출합니다. 도메인이나 포트를 코드에 쓰지 않습니다.
- 개발 중에는 Vite 프록시가, 배포 후에는 Ingress가 `/api`를 백엔드로 보냅니다.
- **업로드 최대 크기** (업로드 API 구현 때 다시 확인)

  | 항목 | 값 |
  |---|---|
  | 앱 제한 | 5MB(초과 시 413), 5,000행 |
  | Ingress 요청 본문 크기 제한 | 10MB |
  | backend 메모리 한도 | 5MB xlsx 파일을 읽을 때 사용량을 측정한 뒤 정함 |

  Ingress 제한을 앱 제한보다 크게 두는 이유: Ingress 제한이 더 작으면 앱의 413 응답 대신 Ingress의 오류 페이지가 나가고, 그 요청은 `/metrics`에도 잡히지 않습니다.

## 4. 환경 변수 (backend)

🔒 = 비밀값 → Kubernetes Secret·GitHub Secrets에만 둡니다. 저장소·로그·이미지에 넣지 않습니다.
나머지는 ConfigMap에 둡니다.

| 변수 | 비밀값 | 예시·기본값 | 설명 |
|---|---|---|---|
| `DATABASE_URL` | 🔒 | `postgresql+psycopg://<user>:<pw>@<host>:5432/<db>` | DB 연결 문자열 (비밀번호 포함). 개발 Supabase, 배포 RDS 앱 전용 계정. 연결 시간 제한 3초 |
| `JWT_SECRET` | 🔒 | (임의의 긴 문자열) | 로그인 토큰 서명 키. 비어 있거나 `changeme`이면 앱이 시작되지 않음 |
| `ANTHROPIC_API_KEY` | 🔒 | | Claude API 키 |
| `GEMINI_API_KEY` | 🔒 | | Gemini API 키 |
| `GROQ_API_KEY` | 🔒 | | Groq API 키 |
| `SMTP_USER`, `SMTP_PASSWORD` | 🔒 | | Gmail 계정과 앱 비밀번호 (Gmail SMTP) |
| `LLM_PROVIDER_ORDER` | | `claude,gemini,groq` | LLM 실패 전환 순서 |
| `CLAUDE_MODEL`, `GEMINI_MODEL`, `GROQ_MODEL` | | (Q-5 결정) | 업체별 모델 이름 |
| `LLM_TIMEOUT` | | `60` | LLM 호출 시간 제한(초) |
| `MAIL_PROVIDER` | | `smtp` | `smtp`(Gmail SMTP, 11/26 결정) 또는 `ses` |
| `MAIL_FROM` | | | 발신 주소. Gmail SMTP는 `SMTP_USER`와 같은 Gmail 주소 |
| `AWS_REGION` | | `ap-northeast-2` | SES·RDS 리전 |
| `APP_BASE_URL` | | (Ingress 주소) | 메일 맨 아래 서비스 링크 |

- 메일은 Gmail SMTP로 보냅니다. 인프라는 `SMTP_USER`·`SMTP_PASSWORD`를 Secret으로 넣고, SES용 IAM 권한은 만들지 않습니다.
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
  - 보고서 생성은 최대 약 180초(`LLM_TIMEOUT` 60초 × 업체 3곳)가 걸릴 수 있고 종료 대기는 20초라, **배포 순간 생성 중이던 보고서는 대부분 실패로 바뀝니다.**
  - 배포·롤백을 빠르게 하려고 이 손실을 받아들입니다. 화면에서 실패 표시와 다시 생성을 쉽게 할 수 있게 합니다.
- **frontend:** nginx 이미지의 기본 정상 종료 신호로 처리 중 연결을 마칩니다.

## 8. DB 마이그레이션

| 항목 | 값 |
|---|---|
| 도구 | Alembic |
| 실행 명령 | `alembic upgrade head` |
| 실행 위치 | backend 이미지 안 `/app` 폴더 (`DATABASE_URL` 필요) |
| 실행 시점 | 새 버전을 배포하기 전 1회. 같은 backend 이미지로 Kubernetes Job 또는 initContainer에서 실행 |
| 개발 중 | 로컬 `backend/` 폴더에서 같은 명령으로 개발 Supabase에 적용 |
| 새 마이그레이션 만들기 (백엔드 담당) | `alembic revision --autogenerate -m "설명"` |

## 9. 배포 방식 (인프라)

| 항목 | 값 |
|---|---|
| 외부 노출 | **Ingress** (Q-9). Ingress Controller가 고정 IP로 요청을 받아 `/api`는 backend, `/`는 frontend로 보냅니다. kubeadm 클러스터에 클라우드 컨트롤러 매니저(`LoadBalancer` 타입 Service를 AWS 로드밸런서로 만들어 주는 구성 요소)를 설치하지 않으므로 `LoadBalancer` 타입은 쓰지 않습니다 |
| Pod 수 | backend 2개, frontend 2개 (시작 값) |
| 배포 전략 | 롤링 업데이트(rolling update). 새 Pod가 Ready가 된 뒤 옛 Pod를 하나씩 종료 |
| 상태 확인 | liveness `/health`, readiness `/health/ready` (3절 분리안 그대로) |

**backend 프로세스는 항상 여러 개가 동시에 떠 있다고 보고 만듭니다.**
replica를 1로 줄여도 롤링 업데이트 중에는 새 Pod와 옛 Pod가 함께 떠 있습니다. Pod 수를 늘리거나 Pod가 재시작될 때도 마찬가지입니다.

**AD-2 (끊긴 보고서 정리) 판정 방법** (방향 합의, 다음 팀 회의에서 확정)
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
