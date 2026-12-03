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
- 공개 저장소라 push 전에 비밀값·실제 주소·이름이 없는지 매번 확인합니다(이번 묶음은 아직 push하지 않았습니다).
