# CS 위클리 (존배 CS 주간리포트) — 저장소 공통 규칙

이 파일은 저장소 전체에 적용됩니다. 각 폴더의 `CLAUDE.md`가 분야별 규칙을 더합니다.
작업 전에 **이 파일 + 내 분야 폴더의 CLAUDE.md**를 먼저 읽습니다.

- 계획의 원본은 팀 스프레드시트(「CS위클리 5주 계획 v2」)입니다.
- 시트와 이 문서가 다르면 **시트가 기준**이고, 이 문서를 시트에 맞게 고칩니다.
- 약속값(상태 이름, 역할 키, 환경 변수 이름, API 경로)을 바꾸려면 시트 → CLAUDE.md → 코드 순서로 고치고 전원에게 알립니다.

## 1. 서비스 한 줄

쇼핑몰 CS팀이 상담기록 파일(CSV·엑셀)을 올리면 AI가 요약·분석해 주간리포트를 만들고,
판정 사유가 없으면 자동 게시하고, 사유가 있는 주는 '검토 필요'로 표시해 CS팀장이 승인한 뒤 게시한다. 게시하면 수신자에게 링크 메일을 보낸다. (2026-12-15 현재 동작에 맞춤)

업무 흐름: 업로드(CSV·엑셀) → 형식·열 검증 → DB 저장 → SQL 집계 + AI 요약 → 보고서 생성
→ 검토 필요 판정(R1~R4·위험도·출력 검사) → 아래 두 트랙 중 하나 → 전달 이력 저장 (2026-12-15 현재 동작에 맞춤)

- 자동 게시(2트랙): 판정 사유가 없고 위험도가 기준 미만 → 자동 게시(`AUTO_APPROVED`) → 수신자 링크 메일 (2026-12-15 현재 동작에 맞춤)
- 팀장 검토(1트랙): 그 밖 → 팀장 검토 대기(`PENDING_APPROVAL`) → 승인(`APPROVED`)하면 게시 → 수신자 링크 메일 / 반려(`REJECTED`)하면 게시하지 않음 (2026-12-15 현재 동작에 맞춤)

## 2. MVP 범위 (넘지 않기)

| 항목 | 범위 |
|---|---|
| 보고서 | 1종, 8개 절: 1 이번 기간 요약, 2 핵심 지표, 3 유형별·채널별 건수, 4 주요 불만 TOP3, 5 상품별 문의 TOP5, 6 다음 확인 사항·위험도, 7 기간 비교, 8 지난 이슈 후속 상태. 숫자(2·3·5·7절, 6절 위험도)와 8절은 SQL·코드, 문장(1·4절, 6절 확인 사항, 7절 설명)은 LLM (2026-12-15 현재 동작에 맞춤) |
| 역할 | 3개: 작성자 `uploader`, 검토자 `reviewer`, 수신자 `recipient` |
| 수신 그룹 | 3개: `cs`(CS팀), `ops`(상품·물류), `exec`(경영진, 검토 필요 주만) |
| 검토 필요 조건 | 규칙 4개: R1 민감정보, R2 상품 불량 집중, R3 유형 급증, R4 수동 요청. 이 밖에 위험도가 기준 이상이거나 출력 검사 등(`CHECK`)에 걸려도 팀장 검토 (2026-12-15 현재 동작에 맞춤) |
| 전달 경로 | 2트랙: 판정 사유가 없고 위험도가 기준(`RISK_SCORE_THRESHOLD`, 기본 80) 미만이면 **자동 게시 후 링크 메일**, 그 밖은 **팀장 승인 후 게시**·링크 메일(2026-11-27 결정). `AUTO_PUBLISH_ENABLED=false`면 모두 팀장 승인 (2026-12-15 현재 동작에 맞춤) |
| 화면 | 첫 계획 4개: 로그인, 보고서 목록, 업로드·생성, 보고서 상세 → 실제: 화면 파일 13개, 경로 15개(2026-12-15, `frontend/CLAUDE.md` 3절) |
| API | 첫 계획 16개: API-01 ~ API-16 (`backend/CLAUDE.md` 3절) → 실제: 엔드포인트 44개(업무 41, 상태 확인·지표 3, 2026-12-15) |
| 테이블 | 10개: users, uploads, consults, reports, recipients, deliveries, security_events, report_reads, issues, issue_history (첫 계획은 6개) |

범위 밖 기능은 만들기 전에 이슈 로그(시트)에 올리고 팀 결정을 받습니다.
Q-7 권한 기반 RAG는 12/4 결정 전까지 구현하지 않습니다.

## 3. 팀과 폴더 담당

| 폴더·파일 | 담당 | 직군 |
|---|---|---|
| `frontend/` | 팀장 | 풀스택(팀장) |
| `backend/` | 백엔드 담당 | 풀스택 |
| `backend/app/templates/mail/` | 팀장 | 메일 HTML 템플릿 (W3-04) |
| `backend/app/services/guardrails.py` | 보안 담당 + 백엔드 담당 | 가드레일 (W3-10) |
| `backend/Dockerfile`, `frontend/Dockerfile` | 백엔드 담당·팀장 (바꿀 때 인프라 담당 리뷰) | 이미지 빌드에 쓰는 파일 |
| `docs/contract.md` | 팀장·인프라 담당 | 앱 ↔ 인프라 약속값 (바꿀 때 인프라 담당 리뷰) |
| `.github/workflows/` 이미지 빌드 워크플로 | 인프라 담당 | 인프라 |
| `security/`, `.github/workflows/secret-scan.yml` | 보안 담당 | 보안 |
| `docs/`, 루트 문서 | 팀장 | 공통 |
| `data/` | 백엔드 담당 | 가상 상담 데이터 (W1-07) |

**배포 설정은 이 저장소에 없습니다.** 이 저장소에 push하면 이 저장소의 워크플로가 이미지를 빌드해 레지스트리에 올리고, Kubernetes 배포·모니터링 설정은 인프라 담당이 만드는 **별도 인프라 저장소**에 둡니다.

| 구분 | 이 저장소(앱) | 인프라 저장소(별도) |
|---|---|---|
| 담는 것 | 백엔드·프론트 코드, Dockerfile, 이미지 빌드·레지스트리 업로드 워크플로(인프라 담당 작성), 테스트, 보안 자료, 문서 | Kubernetes 배포 설정, 모니터링·알림 설정, 운영 문서 |
| 담당 | 팀장·백엔드 담당·보안 담당 (빌드 워크플로는 인프라 담당) | 인프라 담당 |
| 이 저장소에 넣지 않는 것 | Kubernetes yaml, 클러스터 접속 정보 | - |

인프라와 맞춘 약속값(이미지·포트·경로·환경 변수·지표·로그·종료 처리·마이그레이션)은 **`docs/contract.md`**에 있습니다. 이 문서를 바꾸는 PR은 인프라 담당을 리뷰어로 지정합니다.

다른 사람 폴더의 파일을 고쳐야 하면 PR 설명에 이유를 적고 그 담당자를 리뷰어로 지정합니다.
담당자가 승인하기 전에는 머지하지 않습니다.

## 4. 기술 스택

| 구분 | 기술 |
|---|---|
| 백엔드 | Python 3.11, FastAPI, SQLAlchemy, pandas·openpyxl, Jinja2, smtplib(Gmail SMTP. SES는 쓰지 않음), pytest |
| 프론트엔드 | React + Vite, zustand(로그인 정보만), fetch |
| DB | PostgreSQL. **개발·시험은 각자 로컬 PostgreSQL, 배포는 온프레미스 PostgreSQL 18**(클러스터 밖 팀 장비, Tailscale 사설망 + TLS `sslmode=require`, 2026-12-07 결정). 백엔드만 SQLAlchemy로 직접 연결. DB를 바꿀 때는 `DATABASE_URL`·`MIGRATION_DATABASE_URL`만 바꿈 |
| LLM | 외부 LLM API: Claude. 실패하면 Gemini로 넘어가는 구조(`LLM_PROVIDER_ORDER=claude,gemini`)이고, 배포는 `GEMINI_MODEL`을 비워 Claude만 사용. Groq는 2026-12-03 제외. 클러스터에 모델을 띄우지 않음 |
| 인프라 | 이미지 빌드: 이 저장소의 GitHub Actions / 배포: 별도 인프라 저장소 — Kubernetes(AWS) 2개 배포(백엔드·프론트), Ingress, Prometheus·Grafana·Alertmanager |
| 보안 | 정규식 기반 입력·출력·전달 가드레일, security_events + Grafana 패널 |

## 5. 공통 약속값 (임의로 바꾸지 않기)

**보고서 상태**
`GENERATING` → `PENDING_APPROVAL`(팀장 검토) / `AUTO_APPROVED`(자동 게시) / `GENERATION_FAILED` (2026-12-15 현재 동작에 맞춤)
`PENDING_APPROVAL` → `APPROVED` / `REJECTED`
`APPROVED`·`AUTO_APPROVED` → `DELIVERED` / `DELIVERY_FAILED` (실패 시 재전달, 모두 보내면 `DELIVERED`) (2026-12-15 현재 동작에 맞춤)

**권한 검사 순서**: 401 인증 → 403 역할 → 403 소유·수신 그룹 → 409 상태

**경로·포트·환경 변수·지표 → `docs/contract.md`** (인프라와 맞춘 값, 바꾸면 인프라 담당 리뷰)

| 항목 | 요약 |
|---|---|
| 업무 API | `/api/...` — 프론트는 항상 상대 경로로 호출 |
| 상태 확인 | `/health`(프로세스만), `/health/ready`(DB 연결 확인) |
| 지표 | `/metrics` — 요청 수·응답 시간·오류 수, LLM 응답 시간·실패 수 |
| 포트 | 백엔드 8000, 프론트 8080 (둘 다 root가 아닌 사용자로 실행) / 개발 5173 |
> LLM 실패 전환: 업체당 1회 시도, 시간 제한 초과·오류 시 다음 업체. 모델·키가 비어 있는 업체는 건너뜀. 설정한 업체가 모두 실패하면 `GENERATION_FAILED`.

**환경 변수**: 이름과 비밀값 여부는 `docs/contract.md` 4절. 값은 `.env`·Kubernetes Secret에만, 저장소에는 `.env.example`의 키만 둡니다.

## 6. 설계 결정 (바꾸려면 팀 회의)

| 번호 | 결정 | 이유 |
|---|---|---|
| AD-1 | LLM은 업체별 호출 함수 + 실패 전환 순서를 환경 변수(`LLM_PROVIDER_ORDER`)로 관리 | 한 업체 장애·사용량 한도 초과에도 보고서 생성 유지 |
| AD-2 | 60초마다(`GENERATION_SWEEP_SECONDS`) 확인해 300초(`GENERATION_MAX_SECONDS`)를 넘긴 `GENERATING`만 `GENERATION_FAILED`로 변경 (2026-12-15 현재 동작에 맞춤) | 파드 종료 후 멈춘 보고서 방지(D-4) |
| AD-3 | 보고서 HTML은 Jinja2 autoescape + iframe sandbox | 상담 내용 속 스크립트 실행 차단(U-2) |
| AD-4 | LLM 호출 전 개인정보 마스킹 | 외부 LLM 업체로 개인정보 유출 방지(공격 ③) |
| AD-5 | 숫자 절은 SQL 집계, 문장 절만 LLM | 수치 조작 차단, 검토자도 숫자 수정 불가 |
| AD-6 | DB는 백엔드만 접속, 프론트·외부에서 직접 접속 불가 | 첫 계획(RDS)은 퍼블릭 접근 끔 + 보안 그룹으로 이중 차단(A1-3) → 실제(온프레미스, 2026-12-07): 포트는 장비 안(127.0.0.1)에만 열고, Tailscale 정책(`tag:k8s` → `tag:db` 5432)과 `pg_hba`(TLS만)로 차단 |

## 7. 절대 하지 않을 것

- `main`에 직접 push
- `.env`, API 키, DB 연결 문자열, SMTP 비밀번호, 실제 개인정보를 커밋
- 프론트에서 DB 직접 접속, 프론트 코드에 키 넣기
- (해당 없음: Supabase 미사용) 특정 DB 서비스 전용 기능 사용 — DB를 바꿀 때 깨짐
- 숫자 절을 LLM으로 만들기
- 승인(`APPROVED`) 또는 자동 게시(`AUTO_APPROVED`) 전에 수신자에게 메일이 나가는 경로 추가. 서버가 상태로 검사하고, 그 전의 전달 요청은 409 (2026-12-15 현재 동작에 맞춤)
- 요청 본문으로 받은 임의 메일 주소로 발송 (수신 주소는 recipients 허용 목록만)
- 공격 시나리오 정답표를 DB·프론트에 넣기

## 8. Git 작업 방식 (요약 — 자세한 절차는 `docs/CONTRIBUTING.md`)

- 브랜치: `<분야>/<업무ID>-<짧은설명>`
  분야 키: `fe` 프론트, `be` 백엔드, `sec` 보안, `docs` 문서 (인프라 작업은 인프라 저장소에서)
  예: `be/W2-05-upload`, `fe/W2-07-login`, `sec/W2-12-attack-set`
- 커밋 메시지: `[W2-05] 업로드 15개 열 검증 추가`
- PR 하나 = 업무 ID 하나. 크면 나눕니다.
- PR 제목: `[W2-05] CSV·엑셀 업로드 API`. 템플릿의 체크리스트를 채웁니다.
- CI가 통과하면 **본인이 Squash and merge**. 다른 분야 파일을 고친 PR은 해당 담당 승인 후 머지.
- 머지 후 시트 「주차별 업무」의 상태·진전도를 갱신합니다.

## 9. 일정 핵심 날짜

| 날짜 | 일정 |
|---|---|
| 11/27(금) | 기획 발표 |
| 12/4(금) | 점검: 기본 API 제공·1차 배포 |
| 12/11(금) | 중간 발표 |
| 12/16(수) | **기능 동결** (이후 버그 수정·테스트·문서만) |
| 12/28(월) | 최종 발표 |

## 10. 아직 결정 안 된 것 (결정 전에는 바꾸기 쉬운 형태로 작성)

| 번호 | 내용 | 코드에서 대응 |
|---|---|---|
| Q-5 | 업체별 LLM 모델 | `CLAUDE_MODEL`·`GEMINI_MODEL`·`GROQ_MODEL` 환경 변수 → 결정: 배포는 Claude만 사용(`claude-opus-5-5`, Gemini 모델은 비움), Groq 제외(2026-12-03·12-08) |
| Q-6 | R2(5건)·R3(30%·10건) 기준값 | 환경 변수 `R2_MIN_COUNT`·`R3_INCREASE_RATE`·`R3_MIN_COUNT`, 기본값은 `backend/app/core/config.py` (2026-12-15 현재 동작에 맞춤) |
| Q-7 | 권한 기반 RAG 포함 여부 | 결정 전 구현 금지 |
| Q-8 | SES 또는 Gmail SMTP | `MAIL_PROVIDER` 환경 변수 → 결정: Gmail SMTP(`smtp`), SES 미사용(2026-11-26) |
| Q-9 | Ingress 또는 LoadBalancer | 인프라 저장소에서 결정 (앱은 상대 경로 `/api`만 지키면 변경 없음) → 결정: Ingress(Traefik, 2026-12-03 설치), 주소 `https://cs.1pk.kr`(2026-12-10 https 전환) |
| Q-10 | iframe sandbox·이스케이프 기준 | `frontend/src/components/ReportView.jsx` 한 곳 |

## 11. Claude(AI 도구) 사용 규칙

- 작업 전에 이 파일과 해당 폴더의 CLAUDE.md를 읽습니다.
- 내 분야 폴더 밖의 파일은 수정하지 말고 제안만 합니다.
- 5절의 약속값은 임의로 바꾸지 않습니다.
- 예시 비밀값도 실제처럼 보이게 쓰지 않습니다. (`changeme`, `<YOUR_KEY>` 형태)
- 시나리오·공격 ID(A-1, D-3, A1-1, ATK-001, E-3 등)와 업무 ID(W2-05 등)는 시트 표기를 그대로 씁니다.
