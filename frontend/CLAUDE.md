# frontend/ — 풀스택 프론트엔드 (담당: 팀장)

루트 `CLAUDE.md`를 먼저 읽은 뒤 이 파일을 따릅니다.

## 1. 맡는 범위

| 업무 ID | 내용 | 연결 요구사항 |
|---|---|---|
| W1-05 | 화면 설계(4개 화면 와이어프레임) → 실제: 화면 파일 13개, 경로 15개(3절) | F-7 |
| W2-07 | 프론트 골격, 화면 4(로그인)·1(목록)·2(업로드) | F-7 |
| W3-04 | 메일 HTML 템플릿 (`backend/app/templates/mail/`) | F-5 |
| W3-05 | 화면 3(보고서 상세: 검토·승인·전달 이력), 역할별 버튼 | F-5, F-7 |
| W4-01, W5-01 | 오류 처리 보완, 최종 버그 수정 (백엔드 담당과 공동) | F-11 |

## 2. 폴더 구조 (실제 파일 기준) (2026-12-15 현재 동작에 맞춤)

아래 목록 전체를 `git ls-files` 기준으로 맞췄습니다(`*.test.js`는 생략).

```
frontend/
├── src/
│   ├── main.jsx             시작 파일, 서비스 워커 등록(배포 빌드만)
│   ├── App.jsx              라우팅, 로그인 안 됐으면 /login으로
│   ├── styles.css           공통 스타일
│   ├── toast.js             짧은 알림 띄우기
│   ├── api/client.js        fetch 래퍼: 토큰 자동 첨부, 401이면 로그인 화면으로, 돌아갈 주소 검사
│   ├── store/authStore.js   zustand: 로그인 정보(토큰·역할·그룹·계정 상태 등)만 저장
│   ├── constants/
│   │   ├── password.js      비밀번호 규칙 안내
│   │   └── status.js        보고서 상태·역할 이름 (백엔드 enums.py와 같은 값)
│   ├── hooks/useIsMobile.js 휴대폰 폭 판단
│   ├── pages/
│   │   ├── AdminUsers.jsx   화면 7: 열람 승인(사용자 관리)
│   │   ├── Board.jsx        화면 1: CS보고게시판
│   │   ├── Compare.jsx      주간·월간 비교 분석 (조회 전용)
│   │   ├── Help.jsx         사용 방법
│   │   ├── Issues.jsx       화면 6: 이슈·추이
│   │   ├── Login.jsx        화면 4: 로그인
│   │   ├── OAuthCallback.jsx Google 로그인에서 돌아오는 화면
│   │   ├── PasswordReset.jsx 비밀번호 찾기·재설정
│   │   ├── Pending.jsx      열람 승인 전·거절·비활성 안내
│   │   ├── ReportDetail.jsx 화면 3: 보고서 상세
│   │   ├── Signup.jsx       화면 5: 회원가입
│   │   ├── UploadCreate.jsx 화면 2: 업로드·생성
│   │   └── View.jsx         열람 전용 화면 (휴대폰)
│   ├── components/
│   │   ├── AuthShell.jsx    로그인·회원가입 공통 틀
│   │   ├── Brand.jsx        서비스 이름 표시
│   │   ├── ChartPanel.jsx   그래프 묶음
│   │   ├── DeliveryTable.jsx 전달 이력 표, 재전달
│   │   ├── Dialog.jsx       확인 창
│   │   ├── Empty.jsx        내용이 없을 때의 안내
│   │   ├── GoogleButton.jsx Google 로그인 버튼
│   │   ├── Layout.jsx       사이드바·메뉴
│   │   ├── ReadStatus.jsx   열람 현황, 미열람 재알림
│   │   ├── ReportView.jsx   보고서 HTML을 iframe sandbox(srcdoc)로 표시
│   │   ├── ReviewPanel.jsx  문장 수정·승인·반려
│   │   ├── ServerUnreachable.jsx 서버에 닿지 못했을 때의 안내
│   │   ├── StatusBadge.jsx  상태 배지, 위험도 표시
│   │   └── Toaster.jsx      짧은 알림 표시
│   └── utils/
│       ├── helpAudience.js  사용 방법에서 역할별로 보일 내용
│       ├── issueAccess.js   이슈·추이 화면 표시 규칙
│       ├── newerReport.js   더 최신 보고서 안내
│       ├── redeliver.js     재전달 버튼을 누를 수 있는 조건
│       └── sessionRestore.js 로그인 되살리기 실패 때의 이동 규칙
├── public/                  파비콘·앱 아이콘, manifest.webmanifest, sw.js(서비스 워커)
├── index.html
├── package.json, package-lock.json
├── vite.config.js           개발 중 /api → http://localhost:8000 프록시
├── nginx.conf               배포용 (비루트 nginx, 8080, SPA 새로고침 대응)
└── Dockerfile
```

## 3. 화면 (시트 「보고서·화면」)

아래 표는 첫 계획의 화면 4개입니다. → 실제(2026-12-15, `src/App.jsx`): `src/pages`의 화면 파일 13개, 경로 15개(없는 주소를 `/`로 보내는 `*` 제외)입니다.

- 로그인 전: `/login`, `/signup`, `/forgot`, `/reset-password`, `/oauth/callback`
- 로그인 후: `/`(CS보고게시판), `/upload`, `/reports/:id`, `/view`, `/view/:id`, `/issues`, `/compare/weeks`, `/compare/months`, `/admin/users`, `/help`
- 열람 승인 전 안내(`Pending.jsx`)는 따로 경로가 없고, 보호된 화면 대신 표시합니다.

| 화면 | 사용자 | 구성 | API |
|---|---|---|---|
| 1. 보고서 목록 | 전체 | 작성자: 내 보고서 + [새 보고서] / 검토자: 전체 + '승인 대기'·'검토 필요' 필터 / 수신자: 내 그룹에 전달된 것만. 상태 배지 | GET /api/reports |
| 2. 업로드·생성 | 작성자 | 주차 선택, 파일(CSV·엑셀), 업로드 결과(행 수·오류 행), 추가 요청(200자), '팀장 검토 요청' 체크, [생성] | POST·GET /api/uploads, POST /api/reports |
| 3. 보고서 상세 | 전체 | 메일과 같은 모양의 보고서, 판정 사유. 검토자에게만 [문장 수정] [승인] [반려] [재전달] + 전달 이력 표. 수신자는 읽기 전용 | GET·PATCH /api/reports/{id}, approve, reject, deliveries |
| 4. 로그인 | 전체 | 이메일·비밀번호. 토큰·역할을 zustand에 저장 | POST /api/auth/login |

- 같은 화면을 역할에 따라 **버튼만 다르게** 보여 줍니다.
- 생성 중(`GENERATING`)이면 **3초마다** 다시 조회합니다.
- '검토 필요' 보고서는 사유 확인 체크를 해야 [승인] 버튼이 켜집니다.

## 4. 반드시 지킬 것

- **API는 항상 상대 경로 `/api/...`로 호출.** `http://localhost:8000` 같은 주소를 코드에 쓰지 않습니다. (개발 중에는 Vite 프록시, 배포 후에는 Ingress가 연결)
- **DB에 직접 접속하지 않습니다.** DB 주소·키·DB 라이브러리를 넣지 않습니다 (AD-6).
- **zustand에는 토큰·역할·그룹만.** 상담 내용·보고서 본문은 저장하지 않습니다.
- **보고서 HTML은 `ReportView`의 iframe sandbox(srcdoc)로만 표시.** `dangerouslySetInnerHTML`을 쓰지 않습니다 (AD-3, U-2). sandbox 속성에 `allow-scripts`를 넣지 않습니다.
- 버튼 숨김은 편의 기능일 뿐, 권한 검사는 백엔드가 합니다. 403·409 응답을 받으면 메시지를 보여 줍니다.
- 숫자 절(2·3·5)은 수정 입력칸을 만들지 않습니다.

## 5. 메일 템플릿 (W3-04)

- 위치: `backend/app/templates/mail/report.html.j2`, `approval_request.html.j2`
- 메일 클라이언트용이라 **인라인 스타일 표**로 작성 (외부 CSS·스크립트 금지)
- Jinja2 autoescape가 켜져 있으므로 `|safe`를 쓰지 않습니다.
- Gmail·Outlook에서 표시를 확인합니다.
- 제목 형식: `[존배몰 CS 주간리포트] 2026-W48 (11/23~11/29) · 검토 승인`
- 맨 아래: 서비스에서 보기 링크(`APP_BASE_URL`), 발송 시각, 승인자

## 6. 로컬 실행

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173 (백엔드는 8000번에서 실행 중이어야 함)
npm run build      # 배포용 빌드 확인
```
