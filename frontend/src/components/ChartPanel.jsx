// 그래프 묶음 (화면 3, 6). 숫자는 서버가 만든 metrics_json만 쓴다. 여기서 다시 계산하지 않는다.
// - CompareChart: 기간 비교 막대그래프 (metrics_json.compare)
// - TrendChart: 최근 N주 문의 유형 순위 선그래프, 상품 순위 표 (API-27)
// 색: 두 계열 색은 색각 이상에서도 구분되도록 검사한 값이다(styles.css --series-*). 글자는 본문 색을 쓴다.
import { useState } from "react";
import { Bar, BarChart, CartesianGrid, LabelList, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

const SERIES = { prev: "var(--series-prev)", curr: "var(--series-curr)" };
const shortDate = (iso) => iso.slice(5).replace("-", "/");
// 달 비교처럼 기간 이름(label)이 있으면 그것을 쓴다
const periodLabel = (p) => p.label ?? `${p.week_key.slice(5)} (${shortDate(p.period_start)}~${shortDate(p.period_end)})`;
const signed = (n, unit = "") => (n == null ? "–" : `${n > 0 ? "+" : ""}${n.toLocaleString()}${unit}`);

function CompareTooltip({ active, payload, label, unit }) {
  if (!active || !payload?.length) return null;
  const line = payload[0].payload;
  return (
    <div className="chart-tip">
      <strong>{label}</strong>
      {payload.map((p) => (
        <div key={p.dataKey} className="chart-tip-row">
          <span className="chart-dot" style={{ background: p.color }} />
          <span>{p.name}</span>
          <b>{p.value.toLocaleString()}{unit}</b>
        </div>
      ))}
      <div className="chart-tip-foot">증감 {signed(line.delta)}건 · {signed(line.rate_pct, "%")}</div>
    </div>
  );
}

// surge: 강조할 문의 유형 이름(서버가 R3 판정과 같은 조건으로 준다. 참고용 비교면 빈 목록)
export function CompareChart({ compare, by = "by_type", title = "문의 유형별 기간 비교", surge = [] }) {
  const [asTable, setAsTable] = useState(false);
  if (!compare) return <p className="muted">비교 기준이 없어 기간 비교를 표시하지 않습니다.</p>;

  const daily = compare.basis === "daily_avg"; // 기간 길이가 다르면 일평균으로 비교
  const unit = daily ? "건/일" : "건";
  const prevName = periodLabel(compare.previous);
  const currName = periodLabel(compare.current);
  const data = compare[by].map((line) => ({
    ...line,
    prevValue: daily ? line.prev_daily : line.prev,
    currValue: daily ? line.curr_daily : line.curr,
  }));

  return (
    <figure className="chart">
      <figcaption className="chart-head">
        <div>
          <strong>{title}</strong>
          <span className="muted small">
            {daily
              ? ` 기간 길이가 달라(${compare.previous.days}일·${compare.current.days}일) 일평균으로 비교합니다.`
              : ` 단위: 건`}
            {compare.reference_only && " · 참고용 비교: 직전 기간이 아니어서 급증 판정(R3)에는 쓰지 않았습니다."}
          </span>
          {surge.length > 0 && <span className="surge-note small"> 급증(R3): {surge.join(", ")}</span>}
        </div>
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => setAsTable((v) => !v)} aria-pressed={asTable}>
          {asTable ? "그래프로 보기" : "표로 보기"}
        </button>
      </figcaption>

      {asTable ? (
        <div className="card table-wrap">
          <table className="table">
            <thead>
              <tr><th>구분</th><th className="num">{prevName}</th><th className="num">{currName}</th><th className="num">증감</th><th className="num">증가율</th></tr>
            </thead>
            <tbody>
              {data.map((line) => (
                <tr key={line.name} className={surge.includes(line.name) ? "surge" : ""}>
                  <td><strong>{line.name}</strong>{surge.includes(line.name) && <span className="surge-note small"> 급증</span>}</td>
                  <td className="num" data-label="이전">{line.prevValue.toLocaleString()}{unit}</td>
                  <td className="num" data-label="이번">{line.currValue.toLocaleString()}{unit}</td>
                  <td className="num" data-label="증감">{signed(daily ? line.delta_daily : line.delta)}</td>
                  <td className="num" data-label="증가율">{signed(line.rate_pct, "%")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="chart-body" role="img" aria-label={`${title}. ${prevName} 대비 ${currName}`}>
          <ResponsiveContainer width="100%" height={280}>
            <BarChart data={data} barGap={2} barCategoryGap="28%" margin={{ top: 8, right: 8, bottom: 0, left: -8 }}>
              <CartesianGrid vertical={false} stroke="var(--line)" />
              <XAxis dataKey="name" tickLine={false} axisLine={{ stroke: "var(--line-strong)" }} tick={{ fill: "var(--ink-2)", fontSize: 12 }} interval={0} />
              <YAxis tickLine={false} axisLine={false} tick={{ fill: "var(--muted)", fontSize: 12 }} allowDecimals={daily} width={48} />
              <Tooltip content={<CompareTooltip unit={unit} />} cursor={{ fill: "var(--off-soft)" }} />
              <Legend verticalAlign="top" align="right" iconType="circle" iconSize={8} height={32} formatter={(value) => <span style={{ color: "var(--ink-2)", fontSize: 13 }}>{value}</span>} />
              <Bar dataKey="prevValue" name={prevName} fill={SERIES.prev} radius={[4, 4, 0, 0]} maxBarSize={28} isAnimationActive={false} />
              <Bar dataKey="currValue" name={currName} fill={SERIES.curr} radius={[4, 4, 0, 0]} maxBarSize={28} isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </figure>
  );
}

// ── TrendChart: 최근 N주 문의 유형 순위 선그래프와 상품 순위 표 (API-27) ──────────────
// 유형마다 색을 고정한다(순위가 바뀌어도 같은 유형은 같은 색). 색만으로 구분하지 않도록 선 끝에 이름을 붙이고
// 표로 보기를 둔다. 6색은 색각 이상 구분 검사를 통과한 값이다(styles.css --type-*).
const TYPE_COLORS = {
  "배송": "var(--type-1)",
  "교환·반품": "var(--type-2)",
  "환불": "var(--type-3)",
  "상품 문의": "var(--type-4)",
  "결제": "var(--type-5)",
  "기타": "var(--type-6)",
};
const weekLabel = (w) => `${w.week_key.slice(5)} (${shortDate(w.period_start)}~)`;

function TrendTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null;
  const rows = [...payload].sort((a, b) => a.value - b.value);
  return (
    <div className="chart-tip">
      <strong>{label}</strong>
      {rows.map((p) => (
        <div key={p.dataKey} className="chart-tip-row">
          <span className="chart-dot" style={{ background: p.color }} />
          <span>{p.value}위 {p.dataKey}</span>
          <b>{p.payload[`${p.dataKey}_count`].toLocaleString()}건</b>
        </div>
      ))}
    </div>
  );
}

// 보고서 상세·열람 화면의 4주 추이 칸(2026-12-02 팀장 지시).
// 볼 수 있는 주가 1주뿐이면 그래프 대신 이유를 알린다. 2~3주면 TrendChart 제목이 '최근 N주'가 된다.
// 불러오기 오류·생성 중·실패 보고서는 화면이 이 칸을 그리지 않는다(weeks가 없거나 보고서 본문이 없음)
export function ReportTrend({ weeks }) {
  if (!weeks?.length) return null;
  if (weeks.length === 1) {
    return (
      <figure className="chart">
        <figcaption className="chart-head">
          <div>
            <strong>문의 유형 순위 추이</strong>
          </div>
        </figcaption>
        <p className="muted small" role="status">
          볼 수 있는 기간이 {weeks.length}주뿐이라 추이를 표시하지 않습니다.
        </p>
      </figure>
    );
  }
  return <TrendChart weeks={weeks} />;
}

export function TrendChart({ weeks }) {
  const [asTable, setAsTable] = useState(false);
  if (!weeks?.length) return <p className="muted">추이를 그릴 업로드가 없습니다.</p>;

  const types = weeks[weeks.length - 1].type_ranks.map((r) => r.name);
  const data = weeks.map((w) => {
    const point = { week: weekLabel(w) };
    w.type_ranks.forEach((r) => {
      point[r.name] = r.rank;
      point[`${r.name}_count`] = r.count;
    });
    return point;
  });
  const last = data.length - 1;

  return (
    <figure className="chart">
      <figcaption className="chart-head">
        <div>
          <strong>문의 유형 순위 추이</strong>
          <span className="muted small"> 최근 {weeks.length}주 · 위쪽이 건수가 많은 유형</span>
        </div>
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => setAsTable((v) => !v)} aria-pressed={asTable}>
          {asTable ? "그래프로 보기" : "표로 보기"}
        </button>
      </figcaption>

      {asTable ? (
        <div className="card table-wrap">
          <table className="table">
            <thead><tr><th>문의 유형</th>{weeks.map((w) => <th key={w.week_key} className="num">{w.week_key.slice(5)}</th>)}</tr></thead>
            <tbody>
              {types.map((name) => (
                <tr key={name}>
                  <td><span className="chart-dot" style={{ background: TYPE_COLORS[name], display: "inline-block", marginRight: 8 }} /><strong>{name}</strong></td>
                  {weeks.map((w) => {
                    const r = w.type_ranks.find((x) => x.name === name);
                    return <td key={w.week_key} className="num" data-label={w.week_key.slice(5)}>{r.rank}위 · {r.count.toLocaleString()}건</td>;
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="chart-body" role="img" aria-label={`최근 ${weeks.length}주 문의 유형 순위 추이`}>
          <ResponsiveContainer width="100%" height={260}>
            <LineChart data={data} margin={{ top: 12, right: 84, bottom: 0, left: -18 }}>
              <CartesianGrid vertical={false} stroke="var(--line)" />
              <XAxis dataKey="week" tickLine={false} axisLine={{ stroke: "var(--line-strong)" }} tick={{ fill: "var(--ink-2)", fontSize: 12 }} padding={{ left: 16, right: 16 }} />
              <YAxis reversed domain={[1, types.length]} ticks={types.map((_, i) => i + 1)} allowDecimals={false} tickLine={false} axisLine={false} tick={{ fill: "var(--muted)", fontSize: 12 }} tickFormatter={(v) => `${v}위`} width={48} padding={{ top: 12, bottom: 12 }} />
              <Tooltip content={<TrendTooltip />} />
              {types.map((name) => (
                <Line key={name} type="linear" dataKey={name} stroke={TYPE_COLORS[name]} strokeWidth={2} dot={{ r: 4, strokeWidth: 2, stroke: "var(--surface)", fill: TYPE_COLORS[name] }} activeDot={{ r: 6 }} isAnimationActive={false}>
                  <LabelList
                    dataKey={name}
                    content={({ x, y, index }) =>
                      index === last ? <text x={x + 10} y={y} dy={4} fontSize={12} fill="var(--ink-2)">{name}</text> : null
                    }
                  />
                </Line>
              ))}
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}

      <div className="product-ranks">
        <strong className="small">상품별 문의 TOP5</strong>
        <div className="table-wrap bordered" style={{ marginTop: 8 }}>
          <table className="table compact">
            <thead><tr><th>순위</th>{weeks.map((w) => <th key={w.week_key}>{w.week_key.slice(5)}</th>)}</tr></thead>
            <tbody>
              {[0, 1, 2, 3, 4].map((i) => (
                <tr key={i}>
                  <td>{i + 1}위</td>
                  {weeks.map((w) => {
                    const r = w.product_ranks[i];
                    return <td key={w.week_key} data-label={w.week_key.slice(5)}>{r ? <>{r.name} <span className="muted small">{r.count}건</span></> : "–"}</td>;
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </figure>
  );
}
