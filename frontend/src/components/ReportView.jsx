// 백엔드가 만든 보고서 HTML 표시 (AD-3, U-2, Q-10). 표시 기준은 이 파일 한 곳.
// - iframe sandbox + srcdoc 로만 표시한다. dangerouslySetInnerHTML을 쓰지 않는다.
// - sandbox 에 allow-scripts, allow-same-origin 을 넣지 않는다(스크립트 실행·앱 접근 차단).
//   그래서 안쪽 높이를 잴 수 없어 화면 높이에 맞춘 고정 높이로 두고 안에서 스크롤한다.
// - variant="view": 휴대폰 열람 화면용. 좌우 여백을 카드가 아니라 보고서 안쪽에 둔다.
//   보고서 스크롤 막대가 카드 오른쪽 끝에 붙고, 글은 왼쪽·오른쪽(스크롤 막대까지) 모두 14px 떨어진다.
//   덧붙이는 것은 고정된 스타일 한 줄뿐이다(보고서 내용·사용자 입력은 넣지 않는다).
const VIEW_STYLE = "<style>body{padding-left:14px;padding-right:14px}</style>";

export default function ReportView({ html, variant }) {
  const doc = html ?? "";
  const srcDoc = variant === "view" ? doc.replace("</head>", `${VIEW_STYLE}</head>`) : doc;
  return <iframe className="report-frame" title="보고서 본문" sandbox="" srcDoc={srcDoc} />;
}
