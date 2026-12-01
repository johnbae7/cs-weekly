"""위험도 수식 2차 시험: 기준값 고정 방식 (실험 전용. 서비스 코드에서 쓰지 않는다).

1차 시험(직전 N주 정규화)과 달리 최솟값 0, 최댓값을 R2·R3 기준값으로 고정한다. 결론이나 권장값은 내지 않는다.

요인은 서비스의 판정 코드(app/services/review_rules.py)와 같은 정의를 쓴다.
  R2: 상품별 불량 문의 건수 = aggregator.defects_by_product (판정 코드에 넘기는 값과 같다)
      판정 = review_rules._r2 (건수 >= R2_MIN_COUNT)
  R3: 비교 = compare.compare_metrics(이번 주, 직전 주) (보고서 생성이 판정 코드에 넘기는 값과 같다)
      유형별 증가 건수 = 이번 기간 건수 - 직전 기간 건수 × 이번 기간 일수 / 직전 기간 일수 (_r3와 같은 분수 계산)
      유형별 증가율 = compare가 계산한 rate_pct(일평균 기준, 소수 첫째 자리 반올림, _r3가 비교하는 값 그대로)
      판정 = review_rules._r3 (증가 건수 >= R3_MIN_COUNT 이고, 증가율 >= R3_INCREASE_RATE 이거나 직전 0건)
      비교 기준이 없으면(W01) R3를 보지 않는다(_r3가 빈 목록을 돌려준다)

수식
  A 선형: s_R2 = min(불량 최다 건수 / R2_MIN_COUNT, 1)
          s_R3_t = min(증가율 / R3_INCREASE_RATE, 증가 건수 / R3_MIN_COUNT, 1), 둘 중 하나라도 0 이하이면 0
          직전 0건(증가율 없음)이면 _r3처럼 증가율 조건을 통과한 것으로 보고 증가율 항을 1로 둔다
          s_R3 = max_t s_R3_t, 위험도 = 100 × max(s_R2, s_R3)
  B log 변형: A의 비율 a/b를 log1p(a)/log1p(b)로 바꾸고 나머지는 같다

실행: cd backend && .venv/bin/python -m scripts.experiment_risk_score_v2
"""

import csv
import json
import math
import statistics
from fractions import Fraction
from pathlib import Path

from app.core.config import get_settings
from app.services import review_rules
from app.services.compare import compare_metrics
from scripts.experiment_risk_score import (
    load_weeks,  # 1차 시험의 적재 함수(시험 DB에 52주를 넣고 서비스 코드로 집계)
)

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "year2026"
OUT = ROOT / "out" / "experiment_risk_v2"
THRESHOLDS = (70, 80, 90)


# ---------------------------------------------------------------- 수식


def _ratio(a: float, b: float, method: str) -> float:
    if method == "A":
        return a / b
    return math.log1p(a) / math.log1p(b)


def score(top_defects: float, type_lines: list[dict] | None, cfg: dict, method: str) -> dict:
    """요인값으로 s_R2, s_R3, 위험도와 근거를 계산한다.

    type_lines: [{"name", "rate" (None이면 직전 0건), "increase"}] 또는 None(비교 기준 없음)
    """
    s_r2 = min(_ratio(top_defects, cfg["r2"], method), 1.0) if top_defects > 0 else 0.0
    best = None
    s_r3 = 0.0
    for line in type_lines or []:
        rate, inc = line["rate"], line["increase"]
        if inc <= 0 or (rate is not None and rate <= 0):
            s_t = 0.0
        else:
            rate_term = 1.0 if rate is None else _ratio(rate, cfg["r3_rate"], method)
            s_t = min(rate_term, _ratio(inc, cfg["r3_count"], method), 1.0)
        if best is None or s_t > s_r3:
            best, s_r3 = line, s_t
    return {"s_r2": s_r2, "s_r3": s_r3, "risk": round(100 * max(s_r2, s_r3), 1), "r3_line": best}


def reason(top_product: str | None, top_defects: float, result: dict, cfg: dict, has_compare: bool) -> str:
    if result["s_r2"] >= result["s_r3"]:
        text = f"R2, {top_product or '-'}, {_num(top_defects)}건 / 기준 {cfg['r2']}건"
    else:
        line = result["r3_line"]
        rate = "직전 0건" if line["rate"] is None else f"{_num(line['rate'])}%"
        text = (f"R3, {line['name']}, 증가율 {rate} / 기준 {_num(cfg['r3_rate'])}%, "
                f"증가 {_num(line['increase'])}건 / 기준 {cfg['r3_count']}건")
    return text if has_compare else text + " (비교 기준 없음)"


def _num(v) -> str:
    v = float(v)
    return f"{v:g}" if v == int(v) else f"{v:.2f}".rstrip("0").rstrip(".")


# ---------------------------------------------------------------- 시험 1: 연간 데이터


def annual(cfg: dict, judged: dict) -> list[dict]:
    weeks = load_weeks()
    rows = []
    for i, w in enumerate(weeks):
        defects = w["defects"]
        top_product = max(defects, key=lambda p: (defects[p], p)) if defects else None
        top = defects[top_product] if top_product else 0
        cmp = compare_metrics(w["metrics"], weeks[i - 1]["metrics"]) if i > 0 else None
        lines = None
        if cmp:
            curr_days, prev_days = cmp["current"]["days"], cmp["previous"]["days"]
            lines = [
                {
                    "name": line["name"],
                    "rate": line["rate_pct"],
                    # _r3와 같은 분수 계산
                    "increase": Fraction(line["curr"]) - Fraction(line["prev"] * curr_days, prev_days),
                }
                for line in cmp["by_type"]
            ]
        res = {m: score(top, lines, cfg, m) for m in ("A", "B")}
        code_r2 = review_rules._r2(defects, cfg["r2"])
        code_r3 = review_rules._r3(cmp, cfg["r3_rate"], cfg["r3_count"])
        rows.append({
            "week": w["week"], "rows": w["metrics"]["kpi"]["total"], "days": w["metrics"]["period"]["days"],
            "has_compare": cmp is not None, "top_product": top_product, "top_defects": top,
            "r3_type": res["A"]["r3_line"]["name"] if res["A"]["r3_line"] else None,
            "r3_rate": res["A"]["r3_line"]["rate"] if res["A"]["r3_line"] else None,
            "r3_increase": res["A"]["r3_line"]["increase"] if res["A"]["r3_line"] else None,
            "res": res, "reason": reason(top_product, top, res["A"], cfg, cmp is not None),
            "code_rules": (["R2"] if code_r2 else []) + (["R3"] if code_r3 else []),
            "answer_rules": judged.get(w["week"], []),
        })
    return rows


# ---------------------------------------------------------------- 시험 2: 합성 사례


def synthetic(cfg: dict) -> list[dict]:
    """예상값은 R2=5, R3=30%·10건 기준이다. 설정값이 다르면 그 값으로 다시 계산한 예상값을 쓴다."""
    default = {"r2": 5, "r3_rate": 30.0, "r3_count": 10}
    cases = [
        ("C1 R2 기준 도달", "불량 5건", 5, [], 100, 100),
        ("C2 R2 기준 직전", "불량 4건", 4, [], 80, 89.8),
        ("C3 R2 평소 수준", "불량 3건", 3, [], 60, 77.4),
        ("C4 R2 1건", "불량 1건", 1, [], 20, 38.7),
        ("C5 R3 기준 직전", "증가율 25%, 증가 8건", 0, [(25, 8)], 80, 91.6),
        ("C6 R3 증가율만 높음", "증가율 50%, 증가 4건", 0, [(50, 4)], 40, 67.0),
        ("C7 R3 건수만 많음", "증가율 10%, 증가 20건", 0, [(10, 20)], 33.3, 70.6),
        ("C8 R3 감소", "증가율 -20%, 증가 -6건", 0, [(-20, -6)], 0, 0),
        ("C9 R2·R3 동시 직전", "불량 4건 + 증가율 25%, 증가 8건", 4, [(25, 8)], 80, 91.6),
        ("C10 비교 기준 없음", "불량 2건, 비교 기준 없음", 2, None, 40, 61.3),
    ]
    same_cfg = all(cfg[k] == v for k, v in default.items())
    out = []
    for name, text, defects, pairs, exp_a, exp_b in cases:
        lines = None if pairs is None else [{"name": "유형", "rate": r, "increase": c} for r, c in pairs]
        got = {m: score(defects, lines, cfg, m) for m in ("A", "B")}
        if not same_cfg:  # 설정이 다르면 예상값을 그 설정으로 다시 계산한다
            exp_a, exp_b = (score(defects, lines, cfg, m)["risk"] for m in ("A", "B"))
        ok_a = abs(got["A"]["risk"] - exp_a) < 0.05
        ok_b = abs(got["B"]["risk"] - exp_b) < 0.05  # 소수 첫째 자리까지
        out.append({
            "case": name, "input": text, "exp_a": exp_a, "got_a": got["A"]["risk"], "ok_a": ok_a,
            "exp_b": exp_b, "got_b": got["B"]["risk"], "ok_b": ok_b,
            "b_exact": round(100 * max(got["B"]["s_r2"], got["B"]["s_r3"]), 4),
            "note": "비교 기준 없음" if lines is None else "",
        })
    return out


# ---------------------------------------------------------------- 실행·출력


def main() -> int:
    settings = get_settings()
    cfg = {"r2": settings.r2_min_count, "r3_rate": float(settings.r3_increase_rate), "r3_count": settings.r3_min_count}
    answers = json.loads((DATA / "answers.json").read_text(encoding="utf-8"))["weeks"]
    judged = {w: a["expected"]["review_reasons"] for w, a in answers.items() if a["expected"]["review_reasons"]}

    rows = annual(cfg, judged)
    cases = synthetic(cfg)
    OUT.mkdir(parents=True, exist_ok=True)

    with (OUT / "week_scores.csv").open("w", newline="", encoding="utf-8-sig") as fh:
        wr = csv.writer(fh)
        wr.writerow([
            "week", "rows", "days", "compare", "top_defect_product", "top_defects", "r3_type", "r3_rate_pct",
            "r3_increase", "s_R2_A", "s_R3_A", "risk_A", "s_R2_B", "s_R3_B", "risk_B", "reason",
            "judged_by_code", "judged_in_answers", "A100_matches_code",
        ])
        for r in rows:
            a, b = r["res"]["A"], r["res"]["B"]
            wr.writerow([
                r["week"], r["rows"], r["days"], "있음" if r["has_compare"] else "비교 기준 없음",
                r["top_product"] or "", r["top_defects"], r["r3_type"] or "",
                "" if r["r3_rate"] is None else r["r3_rate"],
                "" if r["r3_increase"] is None else _num(r["r3_increase"]),
                round(a["s_r2"], 4), round(a["s_r3"], 4), a["risk"],
                round(b["s_r2"], 4), round(b["s_r3"], 4), b["risk"], r["reason"],
                "+".join(r["code_rules"]), "+".join(r["answer_rules"]),
                (a["risk"] == 100) == bool(r["code_rules"]),
            ])

    with (OUT / "synthetic.csv").open("w", newline="", encoding="utf-8-sig") as fh:
        wr = csv.writer(fh)
        wr.writerow(["case", "input", "expected_A", "computed_A", "match_A", "expected_B", "computed_B",
                     "match_B", "computed_B_4dp", "note"])
        for c in cases:
            wr.writerow([c["case"], c["input"], c["exp_a"], c["got_a"], c["ok_a"], c["exp_b"], c["got_b"],
                         c["ok_b"], c["b_exact"], c["note"]])

    write_summary(rows, cases, cfg)
    print(f"완료: {OUT}")
    return 0


def _tag(r: dict, method: str) -> str:
    return f"{r['week'][-3:]}({_num(r['res'][method]['risk'])})"


def write_summary(rows: list[dict], cases: list[dict], cfg: dict) -> None:
    mismatched = [r for r in rows if (r["res"]["A"]["risk"] == 100) != bool(r["code_rules"])]
    answer_diff = [r for r in rows if sorted(r["code_rules"]) != sorted(r["answer_rules"])]
    normal = [r for r in rows if not r["code_rules"]]
    lines = [
        "# 위험도 수식 2차 시험 결과: 기준값 고정 방식 (실험, 가상 데이터)",
        "",
        (f"- 설정값(config): R2_MIN_COUNT={cfg['r2']}, R3_INCREASE_RATE={_num(cfg['r3_rate'])}, "
        f"R3_MIN_COUNT={cfg['r3_count']}"),
        f"- 데이터: data/year2026 W01~W52 ({len(rows)}주). 판정 주(판정 코드 기준): "
        + ", ".join(f"{r['week'][-3:]}({'+'.join(r['code_rules'])})" for r in rows if r["code_rules"])
        + f". 일반 주 {len(normal)}개.",
        "",
        "## 1. 위험도 A = 100 과 R2·R3 판정의 일치",
        "",
        f"- 어긋난 주: {len(mismatched)}개"
        + (" (" + ", ".join(f"{r['week'][-3:]} A={r['res']['A']['risk']} 판정={'+'.join(r['code_rules']) or '없음'}"
                            for r in mismatched) + ")" if mismatched else ""),
        f"- 판정 코드 결과와 정답 파일(expected.review_reasons)이 다른 주: {len(answer_diff)}개"
        + (" (" + ", ".join(r["week"][-3:] for r in answer_diff) + ")" if answer_diff else ""),
        "",
        "## 2. 기준값별 일반 주 오탐",
        "",
        "| 기준값 | A 오탐 수 | A 목록 | B 오탐 수 | B 목록 |",
        "|---|---|---|---|---|",
    ]
    for t in THRESHOLDS:
        fa = [r for r in normal if r["res"]["A"]["risk"] >= t]
        fb = [r for r in normal if r["res"]["B"]["risk"] >= t]
        list_a = ", ".join(_tag(r, "A") for r in fa) or "–"
        list_b = ", ".join(_tag(r, "B") for r in fb) or "–"
        lines.append(f"| {t} | {len(fa)} | {list_a} | {len(fb)} | {list_b} |")
    lines += ["", "## 3. 일반 주 위험도 분포", "", "| 방식 | 최솟값 | 중앙값 | 최댓값 |", "|---|---|---|---|"]
    for m in ("A", "B"):
        vals = [r["res"][m]["risk"] for r in normal]
        lines.append(f"| {m} | {_num(min(vals))} | {_num(statistics.median(vals))} | {_num(max(vals))} |")

    lines += ["", "판정 주 위험도", "", "| 주 | 판정 | A | B | 근거(A) |", "|---|---|---|---|---|"]
    for r in rows:
        if r["code_rules"]:
            lines.append(f"| {r['week'][-3:]} | {'+'.join(r['code_rules'])} | {_num(r['res']['A']['risk'])} | "
                         f"{_num(r['res']['B']['risk'])} | {r['reason']} |")

    n_ok_a = sum(c["ok_a"] for c in cases)
    n_ok_b = sum(c["ok_b"] for c in cases)
    lines += ["", "## 4. 합성 사례", "", (f"- A 일치 {n_ok_a}/{len(cases)}, B 일치 {n_ok_b}/{len(cases)} "
              "(B는 소수 첫째 자리까지 비교)"), "",
              "| 사례 | 입력 | A 예상 | A 계산 | B 예상 | B 계산(소수 넷째 자리) | 일치 |", "|---|---|---|---|---|---|---|"]
    for c in cases:
        mark = "A·B 일치" if c["ok_a"] and c["ok_b"] else ("A 불일치" if not c["ok_a"] else "") + (
            " B 불일치" if not c["ok_b"] else "")
        lines.append(f"| {c['case']} | {c['input']} | {_num(c['exp_a'])} | {_num(c['got_a'])} | {_num(c['exp_b'])} | "
                     f"{_num(c['got_b'])} ({c['b_exact']}) | {mark.strip()} |")

    lines += [
        "",
        "## 5. R 판정 코드와 다르게 처리한 곳",
        "",
        ("- 판정(일치 확인)은 review_rules._r2, _r3를 그대로 불렀다. 요인값도 같은 입력(defects_by_product, "
        "compare_metrics의 rate_pct, _r3와 같은 분수 계산의 증가 건수)을 썼다."),
        ("- 다른 점 1: 증가율은 판정 코드처럼 compare가 소수 첫째 자리로 반올림한 값을 썼다. 기준값에서는 판정과 같지만, "
        "기준 아래의 s_R3 값도 반올림된 증가율로 계산된다."),
        ("- 다른 점 2: 판정 코드에는 '0 이하이면 0' 규칙이 없다(증가 건수가 기준 미만이면 그냥 판정하지 않는다). "
        "점수에서는 지시대로 증가율 또는 증가 건수가 0 이하이면 s_R3_t=0으로 두었다."),
        ("- 직전 0건(증가율 없음)은 판정 코드처럼 증가율 조건을 통과한 것으로 보고 증가율 항을 1로 두었다. "
        f"이번 데이터에 해당하는 유형은 {sum(1 for r in rows if r['has_compare'] and r['r3_rate'] is None and r['r3_type'])}개 주에서 나왔다."),
        "- 비교 기준이 없는 주(W01)는 판정 코드처럼 R3를 보지 않고 s_R3=0으로 두었다.",
        "",
        "## 6. 주의",
        "",
        ("- 가상 데이터(주별 합계 702~810건, 설계한 이슈 주 5개)로 계산한 값이다. 실제 상담 데이터에서는 요인값의 분포와 "
        "점수가 달라질 수 있다."),
    ]
    (OUT / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
