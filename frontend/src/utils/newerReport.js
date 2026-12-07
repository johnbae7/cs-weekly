// 더 최신 보고서 안내(2026-12-07). 지난 보고서를 열면 위쪽에 안내와 이동 버튼을 보여 준다(열람은 막지 않는다).
// 어떤 보고서가 '더 최신'인지는 서버가 정한다: API-06 응답의 newer_report(기간 끝이 더 늦은 게시 보고서 가운데
// 보는 사람이 볼 수 있는 것 하나, 없으면 null). 여기서는 문구와 이동할 주소만 만든다.
const md = (iso) => `${Number(iso.slice(5, 7))}/${Number(iso.slice(8, 10))}`;

// base: PC 상세 화면은 "/reports", 휴대폰 열람 화면은 "/view"
export function newerReportNotice(report, base) {
  const newer = report?.newer_report;
  if (!newer || !Number.isInteger(newer.id) || newer.id === report.id) return null;
  const week = (newer.week_key ?? "").slice(5); // "2026-W49" → "W49"
  const period = newer.period_start && newer.period_end ? `${md(newer.period_start)}~${md(newer.period_end)}` : "";
  const label = [week, period].filter(Boolean).join(", ");
  return {
    text: `더 최신 보고서${label ? `(${label})` : ""}가 있습니다`,
    to: `${base}/${newer.id}`,
    button: "최신 보고서 보기",
  };
}
