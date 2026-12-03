// 기간 분석(조회 전용): 주간 비교 분석(/compare/weeks), 월간 비교 분석(/compare/months).
// 숫자와 그래프만 보여 준다. 보고서가 아니어서 AI 요약·판정·이슈 등록·승인·메일이 없다.
// 이 기능을 없애려면 이 파일과 App.jsx의 경로 2줄, Layout.jsx의 '기간 분석' 메뉴 묶음을 지운다.
import { useEffect, useState } from "react";
import { api } from "../api/client.js";
import { CompareChart } from "../components/ChartPanel.jsx";
import Empty from "../components/Empty.jsx";
import { COMPARE_GROUP } from "../components/Layout.jsx";
import { useAuthStore } from "../store/authStore.js";

const shortDate = (iso) => iso.slice(5).replace("-", "/");
const signed = (n, unit = "") => (n == null ? "–" : `${n > 0 ? "+" : ""}${n.toLocaleString()}${unit}`);
const value = (n, unit = "") => (n == null ? "–" : `${n.toLocaleString()}${unit}`);

const MODES = {
  weeks: {
    title: "주간 비교 분석",
    intro: "올린 자료 가운데 아무 주나 두 개를 골라 비교합니다. 예: 1주차와 48주차.",
    key: "week_key",
    optionLabel: (w) => `${w.week_key.slice(5)} (${shortDate(w.period_start)}~${shortDate(w.period_end)}) · ${w.row_count.toLocaleString()}건`,
    name: (p) => `${p.week_key.slice(5)} (${shortDate(p.period_start)}~${shortDate(p.period_end)})`,
  },
  months: {
    title: "월간 비교 분석",
    intro: "달을 두 개 골라 비교합니다. 접수일 기준으로 그 달에 들어온 상담만 셉니다.",
    key: "month",
    optionLabel: (m) => `${m.label}${m.days < m.days_total ? ` · ${m.days_total}일 중 ${m.days}일 치` : ""}`,
    name: (p) => p.label,
  },
};

function MissingNotice({ period }) {
  const role = useAuthStore((s) => s.role);
  if (!period.missing?.length) return null;
  const ranges = period.missing.map((r) => (r.start === r.end ? shortDate(r.start) : `${shortDate(r.start)}~${shortDate(r.end)}`));
  return (
    <p className="alert alert-warn" role="status">
      <strong>{period.label}</strong>은 {period.days_total}일 중 {period.days}일 치 자료만 있습니다. 빠진 날짜: {ranges.join(", ")}
      {role === "uploader" && " · 작성자는 본인이 올린 주만 보입니다. 다른 작성자가 올린 주는 빈 날짜로 표시됩니다."}
    </p>
  );
}

export default function Compare({ mode }) {
  const config = MODES[mode];
  const [options, setOptions] = useState(null);
  const [current, setCurrent] = useState("");
  const [previous, setPrevious] = useState("");
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api("/compare/options")
      .then((data) => {
        const list = data[mode];
        setOptions(list);
        // 기본값: 가장 최근 기간과 그 직전 기간
        setCurrent(list.at(-1)?.[config.key] ?? "");
        setPrevious(list.at(-2)?.[config.key] ?? "");
      })
      .catch((e) => setError(e.message));
  }, [mode]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!current || !previous) return;
    if (current === previous) {
      setResult(null);
      setError("서로 다른 기간을 골라 주십시오.");
      return;
    }
    let stale = false;
    setError("");
    api(`/compare/${mode}?current=${current}&previous=${previous}`)
      .then((data) => !stale && setResult(data))
      .catch((e) => {
        if (stale) return;
        setResult(null);
        setError(e.message);
      });
    return () => {
      stale = true;
    };
  }, [mode, current, previous]);

  const compare = result?.compare;
  const daily = compare?.basis === "daily_avg";
  const swap = () => {
    setCurrent(previous);
    setPrevious(current);
  };

  return (
    <section>
      <div className="page-head">
        <div>
          <h1>{config.title} <span className="tag">{COMPARE_GROUP} · 조회 전용</span></h1>
          <p>
            {config.intro}
            <br />
            숫자와 그래프만 보여 주며, 보고서·판정·이슈·메일과는 무관합니다.
          </p>
        </div>
      </div>

      {options && options.length < 2 ? (
        <Empty title="비교할 자료가 부족합니다" text="볼 수 있는 기간이 두 개 이상 있어야 비교할 수 있습니다. 작성자는 본인이 올린 자료, 수신자는 자기 그룹에 게시된 보고서의 기간만 보입니다." />
      ) : (
        <div className="card card-pad section">
          <div className="form-grid">
            <label className="field">
              <span>기준 기간 <em>(이전)</em></span>
              <select value={previous} onChange={(e) => setPrevious(e.target.value)}>
                {(options ?? []).map((o) => <option key={o[config.key]} value={o[config.key]}>{config.optionLabel(o)}</option>)}
              </select>
            </label>
            <label className="field">
              <span>비교할 기간 <em>(이번)</em></span>
              <select value={current} onChange={(e) => setCurrent(e.target.value)}>
                {(options ?? []).map((o) => <option key={o[config.key]} value={o[config.key]}>{config.optionLabel(o)}</option>)}
              </select>
            </label>
          </div>
          <div className="actions">
            <button type="button" className="btn btn-ghost btn-sm" onClick={swap}>두 기간 바꾸기</button>
          </div>
        </div>
      )}

      {error && <p className="alert alert-error" role="alert">{error}</p>}

      {compare && (
        <>
          <MissingNotice period={compare.previous} />
          <MissingNotice period={compare.current} />
          {daily && (
            <p className="muted small">
              두 기간의 날짜 수가 달라({compare.previous.days}일·{compare.current.days}일) 증가율은 하루 평균으로 계산했습니다.
            </p>
          )}

          <div className="card table-wrap section">
            <table className="table">
              <thead>
                <tr><th>핵심 지표</th><th className="num">{config.name(compare.previous)}</th><th className="num">{config.name(compare.current)}</th><th className="num">증감</th><th className="num">증가율</th></tr>
              </thead>
              <tbody>
                <tr>
                  <td><strong>전체 상담</strong></td>
                  <td className="num" data-label="이전">{value(compare.total.prev, "건")}</td>
                  <td className="num" data-label="이번">{value(compare.total.curr, "건")}</td>
                  <td className="num" data-label="증감">{signed(compare.total.delta, "건")}</td>
                  {/* 날짜 수가 다르면 증가율은 하루 평균 줄에만 적는다(건수 증감과 부호가 달라 보일 수 있어서) */}
                  <td className="num" data-label="증가율">{daily ? "–" : signed(compare.total.rate_pct, "%")}</td>
                </tr>
                <tr>
                  <td><strong>하루 평균</strong></td>
                  <td className="num" data-label="이전">{value(compare.total.prev_daily, "건")}</td>
                  <td className="num" data-label="이번">{value(compare.total.curr_daily, "건")}</td>
                  <td className="num" data-label="증감">{signed(compare.total.delta_daily, "건")}</td>
                  <td className="num" data-label="증가율">{signed(compare.total.rate_pct, "%")}</td>
                </tr>
                <tr>
                  <td><strong>완료율</strong></td>
                  <td className="num" data-label="이전">{value(compare.completion_rate.prev, "%")}</td>
                  <td className="num" data-label="이번">{value(compare.completion_rate.curr, "%")}</td>
                  <td className="num" data-label="증감">{signed(compare.completion_rate.diff, "%p")}</td>
                  <td className="num">–</td>
                </tr>
                <tr>
                  <td><strong>평균 만족도</strong> <span className="muted small">(5점 만점)</span></td>
                  <td className="num" data-label="이전">{value(compare.avg_satisfaction.prev, "점")}</td>
                  <td className="num" data-label="이번">{value(compare.avg_satisfaction.curr, "점")}</td>
                  <td className="num" data-label="증감">{signed(compare.avg_satisfaction.diff, "점")}</td>
                  <td className="num">–</td>
                </tr>
              </tbody>
            </table>
          </div>

          <div className="card card-pad section">
            <CompareChart compare={compare} by="by_type" title="문의 유형별 비교" />
          </div>
          <div className="card card-pad section">
            <CompareChart compare={compare} by="by_channel" title="채널별 비교" />
          </div>

          <div className="card card-pad section">
            <strong>상품별 문의 TOP5</strong>
            <div className="table-wrap bordered" style={{ marginTop: 8 }}>
              <table className="table compact">
                <thead><tr><th>순위</th><th>{config.name(compare.previous)}</th><th>{config.name(compare.current)}</th></tr></thead>
                <tbody>
                  {[0, 1, 2, 3, 4].map((i) => (
                    <tr key={i}>
                      <td>{i + 1}위</td>
                      {["previous", "current"].map((side) => {
                        const item = result.top_products[side][i];
                        return <td key={side} data-label={config.name(compare[side])}>{item ? <>{item.product} <span className="muted small">{item.count.toLocaleString()}건</span></> : "–"}</td>;
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </section>
  );
}
