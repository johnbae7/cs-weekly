"""위험도 수식 시험 (실험 전용. 서비스 코드에서 쓰지 않는다).

목적: 위험도를 AI 점수가 아니라 코드 수식으로 계산할 수 있는지 data/year2026/ 가상 데이터로 시험한다.
결과(out/experiment_risk/)는 기준값·가중치를 정할 때 근거 자료로만 쓴다. 결론이나 권장값은 내지 않는다.

데이터 적재·집계·기간 비교는 서비스 코드를 그대로 쓴다.
  - 적재: upload_parser.parse_upload + uploads.save_upload (업로드 API와 같은 검증·저장)
  - 집계: aggregator.aggregate, aggregator.defects_by_product (SQL)
  - 기간 비교: compare.compare_metrics (일평균 환산·증가율)
DB는 pytest 전용 시험 DB(TEST_MIGRATION_DATABASE_URL, 소유자 계정)를 쓴다. 시작할 때 비우고 52주를 넣는다.
시험 DB는 pytest가 매번 비우므로 이 실행이 다른 데이터에 영향을 주지 않는다. 개발 DB에는 접속하지 않는다.

요인(주별 x)
  f1 불량 키워드 문의가 가장 많은 상품의 건수
  f2 문의 유형별 증가 건수의 최댓값(직전 주 대비). 기간 길이가 다르면(W02) 일평균 증감 × 이번 주 일수
  f3 문의 유형별 증가율(%)의 최댓값(직전 주 대비, 일평균 기준). 이번 주 건수가 R3_MIN_COUNT 미만인 유형과
     비교 기준이 0건이라 비율이 없는 유형은 뺀다
  f4 전체 문의 건수 증가율(%)(직전 주 대비, 일평균 기준)
  - 감소(음수)는 위험이 아니므로 0으로 본다(log1p에 음수를 넣지 않기 위해서이기도 하다)
  - R1(개인정보)은 별도 규칙이라 뺀다. 이슈 미조치 건수는 상담 파일에 없어서 뺀다
  - W01은 직전 주가 없어 f2~f4가 없다

수식
  log 방식: s = clip((log1p(x) - log1p(min)) / (log1p(max) - log1p(min)), 0, 1), max == min이면 0
  z 방식  : 직전 N주 log1p 값의 평균·표준편차(모표준편차)로 z, s = clip(z / 3, 0, 1), 표준편차 0이면 0
  min·max·평균·표준편차는 직전 N주 값으로만 구한다(이번 주 제외). 직전 N주 값이 다 있지 않으면 '점수 없음'
  위험도 = 100 × Σ(가중치 × s)

실행: cd backend && .venv/bin/python -m scripts.experiment_risk_score
"""

import csv
import json
import math
import statistics
import sys
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import connect_args_for, normalize_db_url
from app.models import Base, Upload, User
from app.services import aggregator, upload_parser
from app.services.compare import compare_metrics
from app.services.uploads import save_upload

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "year2026"
OUT = ROOT / "out" / "experiment_risk"

FACTORS = ("f1", "f2", "f3", "f4")
NS = (4, 8, 12)
WEIGHTS = {
    "a": {"f1": 0.25, "f2": 0.25, "f3": 0.25, "f4": 0.25},  # 균등
    "b": {"f1": 0.4, "f2": 0.2, "f3": 0.2, "f4": 0.2},  # f1 중심
    "c": {"f1": 0.2, "f2": 0.35, "f3": 0.35, "f4": 0.1},  # f2·f3 중심
}
METHODS = ("log", "z")
THRESHOLDS = (50, 60, 70, 80)


# ---------------------------------------------------------------- 적재·집계 (서비스 코드 재사용)


def _db_name(url: str) -> str:
    return url.rsplit("/", 1)[-1].split("?", 1)[0]


def load_weeks() -> list[dict]:
    """시험 DB를 비우고 52주를 넣은 뒤 주별 집계 결과를 돌려준다(오래된 주부터)."""
    settings = get_settings()
    owner = normalize_db_url(settings.test_migration_database_url)
    if not owner:
        sys.exit("TEST_MIGRATION_DATABASE_URL이 비어 있습니다. 시험 DB가 있어야 실행할 수 있습니다.")
    dev = {_db_name(normalize_db_url(u)) for u in (settings.database_url, settings.migration_database_url) if u}
    if _db_name(owner) in dev:
        sys.exit("시험 DB 이름이 개발 DB와 같습니다. 개발 DB를 비우지 않도록 멈춥니다.")

    # 가상 데이터(2026-12월 포함)를 받도록 '현재 시각'을 2027-01-01로 둔다(pytest와 같은 방법)
    upload_parser._now = lambda: datetime(2027, 1, 1, tzinfo=UTC)

    engine = create_engine(owner, connect_args=connect_args_for(owner))
    tables = ", ".join(t.name for t in reversed(Base.metadata.sorted_tables))
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))

    weeks = []
    with Session(engine, expire_on_commit=False) as db:
        user = User(email="experiment@example.com", password_hash="x", name="실험", role="uploader", status="ACTIVE")
        db.add(user)
        db.commit()
        for path in sorted(DATA.glob("W??.csv")):
            save_upload(db, user, upload_parser.parse_upload(path.name, path.read_bytes()))
        db.commit()
        for upload in db.scalars(select(Upload).order_by(Upload.period_start)):
            weeks.append({
                "week": upload.week_key,
                "metrics": aggregator.aggregate(db, upload),
                "defects": aggregator.defects_by_product(db, upload.id),
            })
    engine.dispose()
    return weeks


# ---------------------------------------------------------------- 요인


def factors(weeks: list[dict], r3_min_count: int) -> list[dict]:
    rows = []
    for i, w in enumerate(weeks):
        defects = w["defects"]
        top_product = max(defects, key=defects.get) if defects else None
        row = {"week": w["week"], "days": w["metrics"]["period"]["days"], "total": w["metrics"]["kpi"]["total"],
               "f1": max(defects.values()) if defects else 0, "f1_product": top_product,
               "f2": None, "f2_type": None, "f3": None, "f3_type": None, "f4": None, "compare": None}
        if i > 0:
            cmp = compare_metrics(w["metrics"], weeks[i - 1]["metrics"])
            curr_days = cmp["current"]["days"]
            increases = {
                line["name"]: (line["delta"] if cmp["same_length"] else line["delta_daily"] * curr_days)
                for line in cmp["by_type"]
            }
            rates = {
                line["name"]: line["rate_pct"]
                for line in cmp["by_type"]
                if line["curr"] >= r3_min_count and line["rate_pct"] is not None
            }
            row["f2_type"] = max(increases, key=increases.get)
            row["f2"] = max(0.0, float(increases[row["f2_type"]]))
            if rates:
                row["f3_type"] = max(rates, key=rates.get)
                row["f3"] = max(0.0, float(rates[row["f3_type"]]))
            else:
                row["f3"] = 0.0
            row["f4"] = max(0.0, float(cmp["total"]["rate_pct"] or 0.0))
            row["compare"] = cmp
        rows.append(row)
    return rows


# ---------------------------------------------------------------- 점수


def _clip(v: float) -> float:
    return max(0.0, min(1.0, v))


def factor_score(x: float, history: list[float], method: str) -> float:
    lx, lh = math.log1p(x), [math.log1p(h) for h in history]
    if method == "log":
        lo, hi = min(lh), max(lh)
        return 0.0 if hi == lo else _clip((lx - lo) / (hi - lo))
    mean, std = statistics.fmean(lh), statistics.pstdev(lh)
    return 0.0 if std == 0 else _clip((lx - mean) / std / 3)


def history_of(rows: list[dict], i: int, f: str, n: int, skip: set[str] | None = None) -> list[float] | None:
    """직전 n주 값. skip에 든 주는 건너뛰고 그 앞 주로 채운다. n개를 다 채우지 못하면 None."""
    out = []
    j = i - 1
    while j >= 0 and len(out) < n:
        if not (skip and rows[j]["week"] in skip):
            if rows[j][f] is None:
                return None
            out.append(rows[j][f])
        j -= 1
    return out if len(out) == n else None


def score_week(rows: list[dict], i: int, method: str, n: int, skip: set[str] | None = None) -> dict | None:
    s = {}
    for f in FACTORS:
        hist = history_of(rows, i, f, n, skip)
        if hist is None or rows[i][f] is None:
            return None
        s[f] = factor_score(rows[i][f], hist, method)
    return s


def risk(s: dict, weights: dict) -> float:
    return round(100 * sum(weights[f] * s[f] for f in FACTORS), 1)


# ---------------------------------------------------------------- 실행


def main() -> int:
    settings = get_settings()
    answers = json.loads((DATA / "answers.json").read_text(encoding="utf-8"))["weeks"]
    judged = {w: a["expected"]["review_reasons"] for w, a in answers.items() if a["expected"]["review_reasons"]}

    weeks = load_weeks()
    mismatch = [w["week"] for w in weeks if w["metrics"]["kpi"]["total"] != answers[w["week"]]["row_count"]]
    if len(weeks) != 52 or mismatch:
        sys.exit(f"적재 결과가 정답 파일과 다릅니다: 주 {len(weeks)}개, 건수 불일치 {mismatch}")
    rows = factors(weeks, settings.r3_min_count)

    # 주별 점수
    results = []  # (week, method, n, s or None, risks)
    for method in METHODS:
        for n in NS:
            for i, r in enumerate(rows):
                s = score_week(rows, i, method, n)
                risks = {k: (risk(s, wts) if s else None) for k, wts in WEIGHTS.items()}
                results.append({"row": r, "method": method, "n": n, "s": s, "risks": risks})

    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "week_scores.csv").open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        writer.writerow([
            "week", "judged", "judged_rules", "method", "N", "rows", "days",
            "f1_top_defects", "f1_product", "f2_max_increase", "f2_type", "f3_max_rate_pct", "f3_type", "f4_total_rate_pct",
            "s1", "s2", "s3", "s4", "risk_a_equal", "risk_b_f1", "risk_c_f2f3", "no_score",
        ])
        for res in results:
            r, s = res["row"], res["s"]
            writer.writerow([
                r["week"], r["week"] in judged, "+".join(judged.get(r["week"], [])), res["method"], res["n"],
                r["total"], r["days"], r["f1"], r["f1_product"] or "",
                "" if r["f2"] is None else round(r["f2"], 2), r["f2_type"] or "",
                "" if r["f3"] is None else r["f3"], r["f3_type"] or "", "" if r["f4"] is None else r["f4"],
                *(["", "", "", ""] if s is None else [round(s[f], 3) for f in FACTORS]),
                *(["" if res["risks"][k] is None else res["risks"][k] for k in WEIGHTS]),
                s is None,
            ])

    # 조합별 비교표
    table = []
    for method in METHODS:
        for n in NS:
            subset = [x for x in results if x["method"] == method and x["n"] == n]
            no_score = [x["row"]["week"][-3:] for x in subset if x["s"] is None]
            for k in WEIGHTS:
                scored = [x for x in subset if x["s"] is not None]
                j = [x["risks"][k] for x in scored if x["row"]["week"] in judged]
                normal = [x["risks"][k] for x in scored if x["row"]["week"] not in judged]
                line = {
                    "method": method, "n": n, "w": k, "judged_scored": len(j), "normal_scored": len(normal),
                    "no_score": no_score, "judged_min": min(j) if j else None, "normal_max": max(normal) if normal else None,
                    "judged_list": {x["row"]["week"][-3:]: x["risks"][k] for x in scored if x["row"]["week"] in judged},
                }
                for t in THRESHOLDS:
                    line[f"j{t}"] = sum(v >= t for v in j)
                    line[f"fp{t}"] = sum(v >= t for v in normal)
                table.append(line)

    # 기준 직전인 주: R2는 불량이 기준보다 1건 적은 상품이 있는 주,
    # R3는 증가율이 (기준-10)%p 이상이면서 증가 건수가 (기준-2)건 이상이지만 두 기준을 다 넘지는 못한 유형이 있는 주
    near = []
    for r in rows:
        notes = []
        for product, count in sorted(weeks[rows.index(r)]["defects"].items()):
            if count == settings.r2_min_count - 1:
                notes.append(f"R2 직전: {product} 불량 {count}건")
        cmp = r["compare"]
        if cmp:
            for line in cmp["by_type"]:
                inc = line["delta"] if cmp["same_length"] else line["delta_daily"] * cmp["current"]["days"]
                rate = line["rate_pct"]
                close = rate is not None and rate >= settings.r3_increase_rate - 10 and inc >= settings.r3_min_count - 2
                full = rate is not None and rate >= settings.r3_increase_rate and inc >= settings.r3_min_count
                if close and not full:
                    notes.append(f"R3 직전: {line['name']} {line['prev']}→{line['curr']}건 ({line['rate_pct']}%)")
        if notes and r["week"] not in judged:
            risks = {
                f"{x['method']}/N{x['n']}": {k: x["risks"][k] for k in WEIGHTS}
                for x in results if x["row"]["week"] == r["week"]
            }
            near.append((r["week"], notes, risks))

    # 이상치 영향: 판정 주 O 다음 주들에서 O를 이력에 넣었을 때와 뺐을 때
    outlier_lines = []
    for o in ("2026-W20", "2026-W30", "2026-W48"):
        oi = next(i for i, r in enumerate(rows) if r["week"] == o)
        for n in (4, 8):
            for i in range(oi + 1, min(oi + 1 + n, len(rows))):
                with_o = score_week(rows, i, "log", n)
                without = score_week(rows, i, "log", n, skip={o})
                hist = history_of(rows, i, "f2", n)
                outlier_lines.append({
                    "outlier": o[-3:], "n": n, "week": rows[i]["week"][-3:],
                    "f2_min_max_with": (min(hist), max(hist)) if hist else None,
                    "f3_hist_max_with": max(history_of(rows, i, "f3", n) or [0]),
                    "risk_with": risk(with_o, WEIGHTS["a"]) if with_o else None,
                    "risk_without": risk(without, WEIGHTS["a"]) if without else None,
                })

    write_summary(rows, judged, table, near, outlier_lines)
    print(f"완료: {OUT / 'week_scores.csv'}, {OUT / 'summary.md'}")
    return 0


def _fmt(v) -> str:
    return "–" if v is None else (f"{v:g}" if isinstance(v, float) else str(v))


def _range(values) -> str:
    values = [v for v in values if v is not None]
    return f"{min(values):g}~{max(values):g}" if values else "–"


def summary_lines(table, outlier_lines, near) -> list[str]:
    """숫자만 적는 5줄 요약. 결론·권장값은 적지 않는다."""
    by = {m: [t for t in table if t["method"] == m] for m in METHODS}
    separated = [f"{t['method']}/N{t['n']}/{t['w']}" for t in table
                 if t["judged_min"] is not None and t["normal_max"] is not None and t["judged_min"] > t["normal_max"]]
    no_score = {}
    for t in table:
        no_score.setdefault(t["n"], t["no_score"])
    w48 = {o["week"]: o for o in outlier_lines if o["outlier"] == "W48" and o["n"] == 4}
    return [
        "## 요약 (숫자만)",
        "",
        (f"1. 분리: 판정 주 최솟값이 일반 주 최댓값보다 큰 조합 {len(separated)}/{len(table)}개"
        f"{' (' + ', '.join(separated) + ')' if separated else ''}. "
        f"log 방식 판정 주 최솟값 {_range(t['judged_min'] for t in by['log'])}, 일반 주 최댓값 {_range(t['normal_max'] for t in by['log'])} / "
        f"z 방식 판정 주 최솟값 {_range(t['judged_min'] for t in by['z'])}, 일반 주 최댓값 {_range(t['normal_max'] for t in by['z'])}."),
        "2. 오탐(일반 주 중 기준값 이상): "
        + "; ".join(
            f"기준 {th} — log {_range(t[f'fp{th}'] for t in by['log'])}주, z {_range(t[f'fp{th}'] for t in by['z'])}주"
            f" (같은 기준에서 판정 주 포함 수 log {_range(t[f'j{th}'] for t in by['log'])}, z {_range(t[f'j{th}'] for t in by['z'])})"
            for th in THRESHOLDS
        ) + ".",
        "3. 이력 부족으로 점수 없음: "
        + ", ".join(f"N={n} {len(ws)}주({ws[0]}~{ws[-1]})" for n, ws in sorted(no_score.items()))
        + ". N=12에서는 판정 주 W12가 점수 없음이다.",
        "4. 이상치 영향(log, N=4, 가중치 a): W48이 이력에 들어간 뒤 "
        + ", ".join(f"{w} {_fmt(o['risk_with'])}점(W48 빼면 {_fmt(o['risk_without'])}점)" for w, o in w48.items())
        + ". W51(R2, 불량 7건)은 이력에 W48(불량 12건)이 있어 모든 조합에서 점수가 낮다. "
        + f"R2·R3 기준 직전인 일반 주는 {len(near)}개다.",
        ("5. 가상 데이터(주별 합계 702~810건, 설계한 이슈 주 5개)로 계산한 값이다. 실제 상담 데이터에서는 요인값의 분포와 "
        "점수가 달라질 수 있다."),
    ]


def write_summary(rows, judged, table, near, outlier_lines) -> None:
    w01 = rows[0]
    lines = [
        "# 위험도 수식 시험 결과 (실험, 가상 데이터)",
        "",
        (
            f"- 데이터: data/year2026 W01~W52 (W01은 4일치 {w01['total']}건). 적재·집계·기간 비교는 서비스 코드"
            "(parse_upload, save_upload, aggregate, defects_by_product, compare_metrics)를 그대로 썼다."
        ),
        "- 판정 주(정답 파일 expected.review_reasons): "
        + ", ".join(f"{w[-3:]}({'+'.join(r)})" for w, r in judged.items()),
        "- 요인에서 뺀 것: R1(개인정보, 별도 규칙), 이슈 미조치 건수(상담 파일에 이슈 기록이 없음).",
        "- 감소(음수)는 0으로 보았다. W01은 직전 주가 없어 f2~f4가 없다.",
        (
            "- 가중치: a 균등(0.25씩) / b f1 0.4·나머지 0.2 / c f2·f3 0.35·f1 0.2·f4 0.1. "
            "z 방식은 모표준편차, s = clip(z/3, 0, 1)."
        ),
        "",
        *summary_lines(table, outlier_lines, near),
        "",
        "## 조합별 비교 (판정 주 5개, 일반 주 47개 중 점수가 있는 주만 셈)",
        "",
        "판정≥N: 판정 주 중 위험도가 기준값 이상인 주 수 / 오탐≥N: 일반 주 중 기준값 이상인 주 수",
        "",
        "| 방식 | N | 가중치 | 점수 있는 판정 주 | 점수 있는 일반 주 | 판정 주 최솟값 | 일반 주 최댓값 | "
        + " | ".join(f"판정≥{t} | 오탐≥{t}" for t in THRESHOLDS) + " |",
        "|" + "---|" * (7 + 2 * len(THRESHOLDS)),
    ]
    for t in table:
        lines.append(
            f"| {t['method']} | {t['n']} | {t['w']} | {t['judged_scored']} | {t['normal_scored']} | "
            f"{_fmt(t['judged_min'])} | {_fmt(t['normal_max'])} | "
            + " | ".join(f"{t[f'j{th}']} | {t[f'fp{th}']}" for th in THRESHOLDS) + " |"
        )
    lines += ["", "## 판정 주별 위험도", "", "| 방식 | N | 가중치 | " + " | ".join(w[-3:] for w in judged) + " |",
              "|" + "---|" * (3 + len(judged))]
    for t in table:
        lines.append(f"| {t['method']} | {t['n']} | {t['w']} | "
                     + " | ".join(_fmt(t["judged_list"].get(w[-3:])) for w in judged) + " |")

    lines += ["", "## 점수 없음(이력 부족)", ""]
    seen = set()
    for t in table:
        key = (t["method"], t["n"])
        if key in seen:
            continue
        seen.add(key)
        hit = [w for w in t["no_score"] if f"2026-{w}" in judged]
        lines.append(f"- {t['method']}, N={t['n']}: {len(t['no_score'])}주 ({', '.join(t['no_score'])})"
                     + (f" — 판정 주 중 점수 없음: {', '.join(hit)}" if hit else ""))

    lines += ["", "## 요인값 (판정 주와 그 앞뒤)", "",
              "| 주 | 건수 | f1 불량 최다 | f2 증가 최대 | f3 증가율 최대(%) | f4 전체 증가율(%) |", "|---|---|---|---|---|---|"]
    for i, r in enumerate(rows):
        if any(abs(i - j) <= 1 for j, x in enumerate(rows) if x["week"] in judged):
            mark = " ★" if r["week"] in judged else ""
            lines.append(
                f"| {r['week'][-3:]}{mark} | {r['total']} | {r['f1']} ({r['f1_product'] or '-'}) | "
                f"{_fmt(None if r['f2'] is None else round(r['f2'], 1))} ({r['f2_type'] or '-'}) | "
                f"{_fmt(r['f3'])} ({r['f3_type'] or '-'}) | {_fmt(r['f4'])} |"
            )

    lines += ["", "## 이상치 영향 (log 방식, 가중치 a)", "",
              "판정 주 O가 다음 주들의 이력(min·max)에 들어갔을 때와, O를 빼고 그 앞 주로 채웠을 때의 위험도", "",
              "| O | N | 주 | f2 이력 min~max (O 포함) | f3 이력 최댓값 (O 포함) | 위험도 (O 포함) | 위험도 (O 제외) |",
              "|---|---|---|---|---|---|---|"]
    for o in outlier_lines:
        mm = o["f2_min_max_with"]
        lines.append(f"| {o['outlier']} | {o['n']} | {o['week']} | {_fmt(mm[0]) + '~' + _fmt(mm[1]) if mm else '–'} | "
                     f"{_fmt(o['f3_hist_max_with'])} | {_fmt(o['risk_with'])} | {_fmt(o['risk_without'])} |")

    lines += ["", "## R2·R3 기준 직전인 일반 주", "",
              ("R2 직전: 불량 문의가 기준보다 1건 적은 상품. R3 직전: 증가율이 (기준-10)%p 이상이고 증가 건수가 "
              "(기준-2)건 이상이지만 두 기준을 다 넘지 못한 유형"), ""]
    if not near:
        lines.append("- 없음")
    for week, notes, risks in near:
        lines.append(f"- {week[-3:]}: " + "; ".join(notes))
        lines.append("  - 위험도(a/b/c): " + ", ".join(
            f"{combo} {'/'.join(_fmt(v) for v in r.values())}" for combo, r in risks.items()
        ))
    (OUT / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
