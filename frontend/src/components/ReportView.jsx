// 백엔드가 만든 보고서 HTML 표시 (AD-3, U-2, Q-10). 표시 기준은 이 파일 한 곳.
// - iframe sandbox + srcdoc 로만 표시한다. dangerouslySetInnerHTML을 쓰지 않는다.
// - sandbox 에 allow-scripts, allow-same-origin 을 넣지 않는다(스크립트 실행·앱 접근 차단).
//   그래서 안쪽 높이를 잴 수 없어 화면 높이에 맞춘 고정 높이로 두고 안에서 스크롤한다.
export default function ReportView({ html }) {
  return <iframe className="report-frame" title="보고서 본문" sandbox="" srcDoc={html ?? ""} />;
}
