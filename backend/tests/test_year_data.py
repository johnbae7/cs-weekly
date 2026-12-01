"""연간 가상 데이터 (2026-01-01 ~ 12-27, W01~W52). 저장소의 파일과 다시 만든 결과가 같아야 한다."""

import itertools
import json
from pathlib import Path

import pandas as pd
import pytest

from scripts.generate_consults import COLUMNS, YEAR_EVENTS, generate_year

DATA = Path(__file__).resolve().parents[2] / "data"


@pytest.fixture(scope="module")
def year(tmp_path_factory):
    out = tmp_path_factory.mktemp("year2026")
    return out, generate_year(out)


def test_answers_file_is_reproducible(year):
    _, answers = year
    saved = json.loads((DATA / "year2026" / "answers.json").read_text(encoding="utf-8"))
    assert answers == saved


def test_covers_jan1_to_dec27(year):
    out, answers = year
    weeks = list(answers["weeks"])
    assert weeks[0] == "2026-W01" and weeks[-1] == "2026-W52" and len(weeks) == 52
    assert answers["weeks"]["2026-W01"]["period_start"] == "2026-01-01"
    assert answers["weeks"]["2026-W52"]["period_end"] == "2026-12-27"
    counts = {w: a["row_count"] for w, a in answers["weeks"].items()}
    assert counts.pop("2026-W01") == 450  # 4일 주
    assert all(700 <= c <= 810 for c in counts.values())  # 7일 주는 700~810건
    assert len(set(counts.values())) > 30  # 매주 같은 건수가 아니다
    assert all(abs(a - b) <= 40 and a != b for a, b in itertools.pairwise(counts.values()))
    assert len(list(out.glob("W*.csv"))) == 52 and len(list(out.glob("W*.xlsx"))) == 52


def test_periods_are_contiguous(year):
    _, answers = year
    weeks = list(answers["weeks"].values())
    for prev, curr in itertools.pairwise(weeks):
        gap = pd.Timestamp(curr["period_start"]) - pd.Timestamp(prev["period_end"])
        assert gap.days == 1, curr["week_key"]


@pytest.mark.parametrize("week", ["W45", "W46", "W47", "W48"])
def test_demo_weeks_match_samples(year, week):
    out, _ = year
    assert (out / f"{week}.csv").read_bytes() == (DATA / "samples" / f"{week}.csv").read_bytes()


def test_only_designed_weeks_need_review(year):
    _, answers = year
    flagged = {w for w, a in answers["weeks"].items() if a["expected"]["review_reasons"]}
    assert flagged == set(YEAR_EVENTS)
    assert answers["weeks"]["2026-W51"]["expected"]["r2_products"] == ["무선 이어폰 T5"]  # 재발 시험용


def test_different_length_comparison_uses_daily_average(year):
    _, answers = year
    w02 = answers["weeks"]["2026-W02"]["compare_with_previous"]
    assert w02["compare_week"] == "2026-W01"
    assert w02["r3_types"] == []


@pytest.mark.parametrize("week", ["W01", "W20", "W52"])
def test_files_have_15_columns(year, week):
    out, answers = year
    c = pd.read_csv(out / f"{week}.csv", dtype=str)
    x = pd.read_excel(out / f"{week}.xlsx", dtype=str)
    assert list(c.columns) == COLUMNS == list(x.columns)
    assert len(c) == len(x) == answers["weeks"][f"2026-{week}"]["row_count"]


def test_top_inquiry_type_changes_over_the_year(year):
    """1위 유형이 계절에 따라 바뀐다: 연초는 교환·반품, 여름은 환불, 그 밖은 상품 문의."""
    _, answers = year
    top = {w[-3:]: max(a["by_type"], key=a["by_type"].get) for w, a in answers["weeks"].items()}
    assert {top[w] for w in ("W02", "W05", "W08")} == {"교환·반품"}
    assert {top[w] for w in ("W26", "W28", "W30")} == {"환불"}
    assert {top[w] for w in ("W14", "W40", "W45", "W48")} == {"상품 문의"}
