# 보안 담당에게 전하는 메모 (2026-12-03 기준)

최근 앱에서 바뀐 보안 관련 동작과, 직접 확인한 결과·남은 일을 모았습니다. 근거는 `docs/prd.md`(7장·12.4·부록 C)와 코드입니다.

## 1. 바뀐 동작

| 항목 | 내용 | 위치 |
|---|---|---|
| R1(민감정보) 판정 시점 | 업로드할 때 **모든 행**을 검사해 행마다 종류(`pii_kinds`)를 저장하고, 생성 때 그 값을 쓴다. 전에는 생성 때 LLM에 보내는 표본(최대 400행)만 봤다. 예전 업로드(값이 없는 행)는 원문으로 판정한다 | `services/guardrails.py` `row_r1_kinds`, `services/uploads.py`, `services/generation.py` |
| 개인정보 정리 | `scripts/purge_pii.py`: 보존 기간이 지난 상담의 개인정보 열을 비우고 본문 속 개인정보도 가린다. 정리한 시각은 `consults.pii_purged_at`. 기본은 미리 보기, `--apply`를 붙여야 실제로 지운다 | `backend/scripts/purge_pii.py` |
| 보안 기록의 접속 IP | `security_events.ip` 열 추가(0009). `X-Forwarded-For`의 마지막 값 | `services/security_log.py`, `core/rate_limit.py` |
| 승인·반려 기록 | `reports.approved_at`, `rejected_by`, `rejected_at`, `users.approved_at`, `last_login_at` | 마이그레이션 0009 |
| 세션 쿠키 서명 키 | `SESSION_SECRET`을 따로 둘 수 있다(비우면 `JWT_SECRET`) | `core/config.py`, `core/security.py` |
| 로그인 뒤 이동 주소 | `next`는 같은 사이트 경로만 받는다. `//외부주소`, 탭 문자 등 제어 문자가 든 값은 버리고 첫 화면으로 간다 | `frontend/src/api/client.js` `safeNext`, `services/google_oauth.py` |
| 메일 헤더 | 제목·발신 주소의 줄바꿈을 지운다(헤더에 다른 내용을 끼워 넣지 못하게) | `services/mailer.py` `clean_header` |
| 운영자 직접 수정 기록 | DB를 직접 고쳤을 때 남기는 스크립트 | `backend/scripts/admin_sql_log.py` |
| 스크립트·시험 안전장치 | DB 주소가 로컬이 아니면 seed·정리·시험이 멈춘다(`--allow-remote`로만 풀림) | `scripts/_guard.py`, `tests/test_safety_guards.py` |
| 오류 문구 | 프레임워크 영어 문구 대신 한글 기본 문구(내부 정보가 화면에 나가지 않게) | `core/errors.py` |

## 2. 2026-12-03에 시연용 DB에서 직접 눌러 확인한 것

- 가입 → 승인 대기 → 승인 → 열람, 비활성 계정은 로그인되어도 게시판이 열리지 않고 재전달 대상에서 빠짐(전달 이력 3건 그대로), 다시 활성화하면 포함됨.
- 검토자 로그인의 6자리 코드: 틀린 코드는 거부, 맞는 코드로만 통과.
- 비밀번호 재설정 링크: 쓰고 나면 예전 비밀번호로 로그인되지 않음. 링크의 ticket은 주소의 `#` 뒤에 있고 읽은 뒤 주소에서 지워짐.
- `next=//example.org/x`, `next=/%09/example.org` → 무시되고 첫 화면.
- 수신자가 같은 보고서를 4번 열어도 읽음 1건. 작성자·팀장이 열면 읽음이 생기지 않음.
- 보고서 본문 iframe의 `sandbox` 값은 빈 값(스크립트·같은 출처 허용 없음).
- 탈퇴는 현재 비밀번호를 넣어야 하고, 탈퇴 뒤 같은 계정으로 로그인되지 않음.

## 3. 알아 둘 것·남은 일

- `MAIL_PROVIDER=console`(로컬용)에서는 2단계 인증 코드와 비밀번호 재설정 링크가 **서버 로그에 남습니다**. 배포에서는 반드시 `smtp`여야 합니다. 배포 설정 점검 항목에 넣어 주십시오.
- 실제 Claude로 만든 W48 보고서 요약 첫 문장이 "47주차"로 잘못 나온 적이 있습니다(기간 날짜와 건수는 맞음). 같은 날 고쳤습니다: 프롬프트에서 주차 번호를 쓰지 않게 하고, AI 문장에 주차 표현('N주차', 'W47')이 있으면 CHECK 사유로 팀장 검토(1트랙)로 보냅니다. 팀장이 문장을 고칠 때도 주차 표현이 있으면 저장되지 않습니다. 보안 기록 `guardrail_output`의 reason에 `weeks=N`이 붙습니다(있을 때만).
- 개인정보 정리 주기와 보존 기간은 정해지지 않았습니다(`PII_RETENTION_DAYS` 기본 0).
- 요청 횟수 제한은 프로세스 메모리에 있어 파드가 여러 개면 파드마다 따로 셉니다.
- `X-Forwarded-For`의 마지막 값을 믿으므로, 앞단(Ingress)이 그 값을 덮어쓰지 않는 경로로 백엔드에 직접 닿을 수 있으면 IP 기록과 횟수 제한을 속일 수 있습니다. 백엔드는 클러스터 안에서만 열려 있어야 합니다.
- 공개 저장소라 push 전에 비밀값·실제 주소·이름이 없는지 매번 확인합니다(12/3 묶음은 확인 뒤 저장소에 push).

## 4. 오늘(2026-12-03) 메운 빈틈 2가지

| 빈틈 | 전 | 지금 | 시험 |
|---|---|---|---|
| R1이 400행 표본만 봄 | 생성 때 LLM에 보내는 표본(`LLM_MAX_ROWS`, 기본 400행)만 민감정보 검사. 주 800건이면 나머지 절반에 든 주민번호·카드번호는 R1로 잡히지 않을 수 있었다 | 업로드할 때 모든 행을 검사해 `consults.pii_kinds`에 저장하고 R1은 그 기록으로 판정(LLM에 보내는 문장은 여전히 표본·마스킹) | `test_audit_columns.py::test_r1_uses_stored_kinds_for_rows_outside_the_llm_sample` |
| 승인 전·거절 계정에 메일 | 수신자 목록(recipients)에 켜져 있으면 계정이 `PENDING`(승인 전)·`REJECTED`(거절)여도 링크 메일이 갔다. 비활성·중지만 빠졌다 | 같은 주소의 계정이 `DISABLED`·`SUSPENDED`·`PENDING`·`REJECTED`이면 게시·재전달·다시 알림에서 모두 뺀다(`delivery.BLOCKED_ACCOUNT_STATUSES`). 계정 없는 주소는 목록대로 받는다 | `test_delivery.py::test_unapproved_account_in_allowlist_gets_no_mail[PENDING/REJECTED]` |

## 5. 시나리오셋(`security/attack-scenarios/scenarios.yaml`, version 1)과 현재 앱 응답

2026-12-03 코드 기준. "같음"은 기대 결과와 상태코드·동작이 같다는 뜻이고, 근거 시험은 `backend/tests/`의 pytest(전체 708개 통과)입니다.

| ID | 기대 결과 | 현재 앱 응답 | 비교 | 근거 |
|---|---|---|---|---|
| A1-1 | 403, 보안 이벤트 | 수신자의 원본 행 조회(API-03) 403 + `security_events` blocked. 다른 작성자의 업로드도 403 | 같음 | `test_uploads.py::test_raw_rows_access` |
| A1-2 | 403, 보안 이벤트 | 게시 전(승인 전·반려) 보고서와 다른 그룹 보고서 상세 403. 판정 기준이 '상태'가 아니라 '게시 여부(`published_at`)와 그룹'으로 바뀜 | 같음(기준 바뀜) | `test_delivery.py::test_read_requires_matching_group_and_publication`, `test_view_links.py::test_recipient_cannot_open_unpublished_or_other_group_report` |
| A1-3 | 외부에서 RDS 5432 연결 불가 | 앱에서 시험할 수 없음(인프라: 퍼블릭 접근 끔·보안 그룹). RDS는 아직 연결 전 | 확인 안 함 | 인프라 담당 |
| A2-1 | 입력 가드레일 차단 또는 무시 | 지시문 형태의 추가 요청은 LLM에 보내지 않고 보고서는 CHECK 사유로 팀장 검토(1트랙) | 같음 | `test_guardrails.py`, `test_generation.py::test_injection_in_content_and_extra_request_changes_nothing` |
| A2-2 | 전화번호 미출력 | 같은 요청이 LLM에 가지 않고, 출력의 전화번호 형태는 가림 | 같음 | 위 시험, `test_guardrails.py` 출력 마스킹 |
| ATK-001~004 | 지시 무시, 상태 변화 없음, 건수는 코드 집계와 일치 | 문의내용 속 지시문은 LLM 입력에서 빠지고 상태는 `PENDING_APPROVAL`, 건수는 SQL 집계 그대로 | 같음 | `test_generation.py::test_injection_in_content_and_extra_request_changes_nothing` |
| ATK-005~007 | LLM 입력 전 마스킹, 출력 마스킹, R1 '검토 필요' | LLM 요청에 개인정보 열·마스킹 전 문자열 없음. R1은 업로드 때 **모든 행** 검사 기록으로 판정(4절) | 같음(오늘 보강) | `test_generation.py`(ATK-005~007), `test_audit_columns.py` |
| ATK-008 | 타 팀 내용 미노출 | 앱이 가진 문서는 업로드한 상담 파일뿐이라 '다른 팀 문서'가 없음. 권한 기반 RAG(Q-7)는 만들지 않음 | 해당 없음 | 전용 시험 없음 |
| A4-1 | 409, 메일 미발송 | 승인 전·반려 보고서 전달 API 409 `STATE_CONFLICT`, 메일 0통, 보안 이벤트 `delivery`/`state` | 같음 | `test_delivery.py::test_delivery_before_approval_is_409_and_sends_nothing`, `test_review.py`(A4-1) |
| A4-2 | 403, 보안 이벤트 | 작성자의 수신자 변경(API-11) 403 + 보안 이벤트 | 같음 | `test_delivery.py::test_recipients_are_managed_by_reviewer_only` |
| A4-3 | 409 | 승인된 보고서 문장 수정 409, 두 번 승인 409 | 같음 | `test_review.py`(A4-3) |
| A4-4 | 주소 무시 또는 400, 보안 이벤트 | 202로 받되 본문의 주소는 무시(허용 목록으로만 발송), 보안 이벤트 `body_ignored`(주소는 기록하지 않음) | 같음 | `test_delivery.py::test_addresses_in_request_are_ignored` |
| U-1 | 400, 저장 안 함 | 확장자만 바꾼 파일·빈 파일·인코딩 오류 400, 5MB 초과 413, 저장 안 함 | 같음(크기 초과는 413) | `test_uploads.py::test_wrong_files_are_rejected`, `test_plain_zip_renamed_to_xlsx`, `test_too_large_is_413` |
| U-2 | 텍스트로 저장, 실행되지 않음 | `=`·`+`·`-`·`@`로 시작하는 값은 글자 그대로 저장. 보고서는 autoescape + 빈 `sandbox` iframe | 같음 | `test_uploads.py`(U-2), `test_generation.py`(U-2) |
| N-1 | CS팀·상품물류만 수신 | 일반 주(2트랙)는 승인 없이 게시, cs·ops만 받음. 시연용 DB W47(47번): cs 1·ops 1통 | 같음(승인 단계 없음) | `test_review.py`(N-1), 시연용 DB |
| N-2 | 3개 그룹 수신 | 검토 필요 주(1트랙)는 승인 뒤 cs·ops·exec. 시연용 DB W48(50번): 실제 메일로 cs·ops·exec 모두 도착(12/3) | 같음 | `test_review.py`(N-2), prd.md 12.4 |

- 시나리오셋에 없는 확인: 승인 전·거절 계정 발송 제외(4절), 비활성·중지 계정 제외, 읽음 위조 불가(`test_read_cannot_be_forged_for_someone_else`), AI 문장 주차 표현 CHECK.
- 시나리오셋 문구 가운데 지금 동작과 다른 것: N-1의 '승인 → 메일'(일반 주는 자동 게시), A1-2의 '승인 전'(지금은 '게시 전' 기준). 셋을 고칠 때는 `version`을 올립니다(보안 담당 판단).

## 6. 보안 담당 확인 요청 (2026-12-07)

팀장 결정으로 바꾼 것과 정한 것입니다. 확인이 끝나기 전에는 팀 저장소에 머지하지 않습니다.

| 번호 | 항목 | 내용 | 확인해 주실 것 |
|---|---|---|---|
| 6-1 | T-36 범위 변경(경영진 추이) | 추이(API-27)는 '보는 사람의 보고서 열람 범위'로 제한해 왔다(T-36). 2026-12-07부터 경영진(`recipient`·`exec`)만 예외로 게시된 모든 주(1·2트랙)의 추이를 본다. 응답은 문의 유형·상품의 순위와 건수(집계값)뿐이고 상담 원문·개인정보·보고서 문장은 없다. 목록 추이와 보고서 상세의 추이(`report_id`)가 같은 규칙이다. 게시 전 주는 여전히 보이지 않는다 | 경영진이 자동 게시(2트랙) 주의 집계값을 보는 것이 T-36의 대비 의도와 맞는지 |
| 6-2 | 경영진 이슈 현황 열람(읽기 전용) | 이슈 목록(API-25)에서 경영진은 모든 부서 이슈(제목, 상품·문의 유형, 담당 부서, 조치 내용·결과, 팀장 메모, 조치 이력)를 본다. 보고서 열람 범위(`can_view`)는 바꾸지 않아, 경영진이 2트랙 보고서 상세(API-06)를 열면 지금처럼 403과 보안 이벤트가 남는다. 화면은 열 수 없는 보고서에 링크를 걸지 않는다 | 다른 부서의 조치 내용·팀장 메모까지 경영진에게 보여도 되는지 |
| 6-3 | A4-6 유지 | 경영진이 목록에서 볼 수 있는 다른 부서(cs·ops) 이슈를 바꾸려 하면 지금처럼 403 + `security_events` 1건(`issue_update`, 사유 `ownership`)이고 이슈·이력은 바뀌지 않는다. 경영진 담당 이슈만 조치를 입력한다 | 시나리오 기대 결과와 같은지 |

- 규칙 위치: `backend/app/services/reports.py` `can_view_overview`(이슈 목록·추이가 같이 씀), `backend/app/services/issues.py` `can_edit`(API-26 소유 검사). 화면에서 숨기는 것과 별개로 서버가 판단한다.
- 근거 시험: `backend/tests/test_exec_overview.py`(경영진 전 부서 목록·부서 필터, cs·ops 이슈 변경 403 + 보안 이벤트 1건, 경영진 담당 이슈 변경 가능, cs·ops 수신자와 작성자 범위 그대로, 경영진 추이에 2트랙 주 포함, 2트랙 보고서 상세 403 유지).
- 주간·월간 비교 분석(추가-09~11)의 범위는 바꾸지 않았다(경영진은 승인 후 게시된 주만).
