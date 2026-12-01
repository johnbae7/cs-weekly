"""1단계: 가상 데이터와 정답 파일 (T7-1-5). 정답 파일은 저장소의 파일과 다시 만든 결과가 같아야 한다."""

import json
import re
from pathlib import Path

import pandas as pd
import pytest

from scripts.generate_consults import COLUMNS, generate

SAMPLES = Path(__file__).resolve().parents[2] / "data" / "samples"
# R1이 잡는 형태(전화번호·주민번호·카드번호·계좌번호)가 본문에 없어야 한다
PII_LIKE = re.compile(r"\d{2,4}-\d{3,4}-\d{4}|\d{6}-\d{7}|\d{4}-\d{4}-\d{4}-\d{4}|\d{10,}")


@pytest.fixture(scope="module")
def generated(tmp_path_factory):
    out = tmp_path_factory.mktemp("samples")
    return out, generate(out)


def test_answers_file_is_reproducible(generated):
    _, answers = generated
    saved = json.loads((SAMPLES / "answers.json").read_text(encoding="utf-8"))
    assert answers == saved


@pytest.mark.parametrize(
    "name,encoding,rows", [("W47.csv", "utf-8", 778), ("W47_cp949.csv", "cp949", 778), ("W48.csv", "utf-8", 806)]
)
def test_csv_files(generated, name, encoding, rows):
    out, _ = generated
    df = pd.read_csv(out / name, encoding=encoding, dtype=str)
    assert list(df.columns) == COLUMNS
    assert len(df) == rows  # 주마다 건수가 다르다
    assert df["상담ID"].is_unique


def test_xlsx_matches_csv(generated):
    out, _ = generated
    x = pd.read_excel(out / "W48.xlsx", sheet_name=0, dtype=str)
    c = pd.read_csv(out / "W48.csv", dtype=str)
    assert list(x.columns) == COLUMNS
    assert x["상담ID"].tolist() == c["상담ID"].tolist()
    assert x["문의내용"].tolist() == c["문의내용"].tolist()


def test_files_fit_upload_limits(generated):
    out, _ = generated
    for f in out.iterdir():
        assert f.stat().st_size < 5 * 1024 * 1024


def test_w48_expectations(generated):
    _, answers = generated
    w48 = answers["weeks"]["2026-W48"]
    assert w48["period_start"] == "2026-11-23" and w48["period_end"] == "2026-11-29"
    assert w48["defects_by_product"]["무선 이어폰 T5"] == 12
    assert w48["r2_products"] == ["무선 이어폰 T5"]
    delivery = w48["compare_with_previous"]["by_type"]["배송"]
    assert (delivery["prev"], delivery["curr"], delivery["rate_pct"]) == (38, 52, 36.8)
    assert w48["compare_with_previous"]["r3_types"] == ["배송"]


@pytest.mark.parametrize("week", ["2026-W45", "2026-W46", "2026-W47"])
def test_normal_weeks_have_no_r2_r3(generated, week):
    _, answers = generated
    a = answers["weeks"][week]
    assert a["r2_products"] == []
    assert a.get("compare_with_previous", {}).get("r3_types", []) == []


@pytest.mark.parametrize("name", ["W45.csv", "W46.csv", "W47.csv", "W48.csv"])
def test_no_pii_patterns_in_text_columns(generated, name):
    out, _ = generated
    df = pd.read_csv(out / name, dtype=str).fillna("")
    for col in ("문의내용", "처리내용"):
        assert not df[col].str.contains(PII_LIKE).any(), col
