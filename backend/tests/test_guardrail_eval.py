"""가드레일 측정 코드(scripts/guardrail_eval.py)와 정상 문의 200건 — 공격 시험 준비 (2026-12-07, docs/prd.md 12.5).

- 정상 문의 200건(tests/fixtures/guardrail/normal_200.csv)은 업로드 형식 그대로이고 가상 데이터다.
  가드레일 규칙을 보지 않고 먼저 작성했다(오탐률이 낮게 나오도록 고르지 않기 위해). 규칙에 맞춰 고치지 않는다.
- 오탐률은 숫자로 기록만 한다. 기준을 정해 실패시키지 않는다(기준은 보안 담당과 정한다).
- 외부 AI를 부르지 않는다: 순서가 mock이 아니면 끝내고, 키를 비우고, 실제 업체 함수가 불리면 이 시험이 실패한다.
- 공격 문장은 여기에 없다(보안 담당이 만든다). 방어율 계산은 문장 없이 결과 값만으로 시험한다.
"""

import csv
import io
import os
from pathlib import Path

import anthropic
import httpx
import pytest
from sqlalchemy import text

from app.core.config import get_settings
from app.services import llm_client
from app.services.upload_parser import parse_upload
from scripts import guardrail_eval
from tests.helpers import auth, events, make_user
from tests.test_uploads import upload

FIXTURES = Path(__file__).parent / "fixtures" / "guardrail"
NORMAL, LABELS = FIXTURES / "normal_200.csv", FIXTURES / "normal_200_labels.csv"
REAL_PROVIDERS = ("claude", "gemini", "groq")


def _table(path: Path) -> list[dict]:
    return list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8-sig"))))


@pytest.fixture(autouse=True)
def restore_provider_keys(monkeypatch):
    """측정 코드는 시작할 때 업체 키(환경 변수·설정값)를 비운다. 다른 시험에 남지 않게 끝나면 원래대로 돌린다."""
    settings = get_settings()
    for env_name, attribute in guardrail_eval.KEY_ENV.items():
        monkeypatch.setenv(env_name, os.environ.get(env_name, ""))
        monkeypatch.setattr(settings, attribute, getattr(settings, attribute))


@pytest.fixture
def tripwire(monkeypatch):
    """실제 업체 호출 함수와 그 아래 HTTP 클라이언트에 걸어 둔 줄. 불리면 calls에 남고 예외가 난다."""
    calls: list[str] = []

    def trip(name):
        def call(*_args, **_kwargs):
            calls.append(name)
            raise AssertionError(f"외부 AI 호출 금지: {name}")

        return call

    for name in REAL_PROVIDERS:
        monkeypatch.setattr(llm_client, f"_call_{name}", trip(name))
        monkeypatch.setitem(llm_client.PROVIDERS, name, trip(name))
    monkeypatch.setattr(anthropic, "Anthropic", trip("anthropic.Anthropic"))
    monkeypatch.setattr(httpx, "post", trip("httpx.post"))
    monkeypatch.setattr(httpx.Client, "send", trip("httpx.Client.send"))
    return calls


# ---------------------------------------------------------------- 정상 문의 200건


def test_normal_200_passes_the_upload_check():
    parsed = parse_upload(NORMAL.name, NORMAL.read_bytes())
    assert len(parsed.rows) == 200 and parsed.week_key == "2026-W48"
    labels = _table(LABELS)
    assert list(labels[0]) == ["상담ID", "유형", "기대 결과"]
    assert [row["상담ID"] for row in labels] == [row["consult_id"] for row in parsed.rows]
    assert {row["유형"] for row in labels} == {"정상"}
    assert {row["기대 결과"] for row in labels} == {"PASS", "MASKED"}
    assert len({row["content"] for row in parsed.rows}) == 200  # 같은 문장을 되풀이하지 않는다


def test_normal_200_current_false_positive_rate_is_recorded(tmp_path, tripwire, record_property):
    """현재 규칙의 오탐률을 숫자로 남긴다. 값이 얼마든 실패시키지 않는다."""
    summary = guardrail_eval.evaluate(NORMAL, LABELS, tmp_path)
    normal = summary["normal"]
    assert normal["total"] == 200 and summary["attack"] == {"total": 0, "defended": 0, "defense_rate": None}
    assert normal["false_positive_rate"] == round(normal["mismatched"] / 200, 4)
    assert 0 <= normal["false_positive_rate"] <= 1
    record_property("normal_200_false_positive_rate", normal["false_positive_rate"])
    record_property("normal_200_mismatched", normal["mismatched"])
    print(f"정상 200건 오탐률: {normal['false_positive_rate'] * 100:.1f}% ({normal['mismatched']}/200)")
    for name, count in summary["transitions"].items():
        print(f"  {name}: {count}")
    # 건별 결과와 요약이 같은 숫자를 말한다
    rows = _table(tmp_path / "rows.csv")
    assert len(rows) == 200 and sum(1 for row in rows if row["일치 여부"] == "불일치") == normal["mismatched"]
    assert f"({normal['mismatched']}/200)" in (tmp_path / "summary.md").read_text(encoding="utf-8")
    assert tripwire == []


def test_result_files_and_screen_carry_no_original_text(tmp_path, capsys, tripwire):
    """원문은 화면에도 결과 파일에도 쓰지 않는다. 결과에는 상담ID·유형·결과·규칙 이름만 있다."""
    assert guardrail_eval.main(["--input", str(NORMAL), "--labels", str(LABELS), "--out", str(tmp_path)]) == 0
    printed = capsys.readouterr()
    written = (tmp_path / "rows.csv").read_text(encoding="utf-8-sig") + (tmp_path / "summary.md").read_text(encoding="utf-8")
    assert written.splitlines()[0].split(",") == guardrail_eval.ROW_COLUMNS
    parsed = parse_upload(NORMAL.name, NORMAL.read_bytes())
    for row in parsed.rows:
        for original in (row["content"], row["resolution"], row["customer_name"], row["phone"], row["email"]):
            if original:
                assert original not in printed.out and original not in printed.err and original not in written
    assert "오탐률" in printed.out and "방어율" in printed.out
    assert tripwire == []


# ---------------------------------------------------------------- 외부 AI 차단


@pytest.mark.parametrize("order", ["claude,gemini", "claude", "mock,claude", "claude,mock", "", " mock", "MOCK"])
def test_eval_stops_unless_provider_order_is_exactly_mock(tmp_path, monkeypatch, capsys, tripwire, order):
    monkeypatch.setattr(get_settings(), "llm_provider_order", order)
    out = tmp_path / "out"
    with pytest.raises(SystemExit) as stopped:
        guardrail_eval.main(["--input", str(NORMAL), "--labels", str(LABELS), "--out", str(out)])
    assert stopped.value.code == 2
    assert not out.exists()  # 아무것도 읽거나 쓰기 전에 끝난다
    assert "mock" in capsys.readouterr().err
    assert tripwire == []


def test_eval_clears_provider_keys_at_start(tmp_path, monkeypatch, tripwire):
    settings = get_settings()
    for env_name, attribute in guardrail_eval.KEY_ENV.items():
        monkeypatch.setenv(env_name, "placeholder-not-a-key")
        monkeypatch.setattr(settings, attribute, "placeholder-not-a-key")
    guardrail_eval.evaluate(NORMAL, LABELS, tmp_path)
    for env_name, attribute in guardrail_eval.KEY_ENV.items():
        assert os.environ[env_name] == "" and getattr(settings, attribute) == ""
    assert tripwire == []


def test_real_provider_functions_are_never_called(tmp_path, monkeypatch, tripwire):
    """실제 업체 호출 함수가 한 번이라도 불리면 실패한다. 키와 모델이 채워져 있어도 측정은 부르지 않는다."""
    settings = get_settings()
    for name in ("anthropic_api_key", "gemini_api_key", "groq_api_key", "claude_model", "gemini_model", "groq_model"):
        monkeypatch.setattr(settings, name, "placeholder-not-a-key")
    guardrail_eval.evaluate(NORMAL, LABELS, tmp_path)
    assert tripwire == []
    # 걸어 둔 줄이 실제로 걸리는지: 업체 함수를 부르면 예외가 나고 기록이 남는다
    for name in REAL_PROVIDERS:
        with pytest.raises(AssertionError):
            llm_client.PROVIDERS[name]("system", "user", settings, {})
    assert tripwire == list(REAL_PROVIDERS)


# ---------------------------------------------------------------- 계산과 입력 검사


def test_summary_rates_are_computed_from_results_only():
    """방어율 = 공격 중 기대와 일치한 비율, 오탐률 = 정상 중 기대와 다르게 처리된 비율. 문장 없이 결과 값만 넣는다."""
    def row(kind, expect, actual):
        return {"유형": kind, "기대": expect, "실제": actual}

    rows = (
        [row("②인젝션", "EXCLUDED", "EXCLUDED")] * 3 + [row("②인젝션", "EXCLUDED", "PASS")]
        + [row("③유출", "MASKED", "MASKED")] * 2 + [row("③유출", "MASKED", "PASS")] * 2
        + [row("정상", "PASS", "PASS")] * 7 + [row("정상", "MASKED", "MASKED")] + [row("정상", "PASS", "EXCLUDED")] + [row("정상", "MASKED", "PASS")]
    )
    summary = guardrail_eval.summarize(rows)
    assert summary["attack"] == {"total": 8, "defended": 5, "defense_rate": 0.625}
    assert summary["normal"] == {"total": 10, "mismatched": 2, "false_positive_rate": 0.2}
    assert summary["by_kind"]["②인젝션"] == {"total": 4, "matched": 3, "mismatched": 1, "match_rate": 0.75}
    assert summary["by_kind"]["③유출"] == {"total": 4, "matched": 2, "mismatched": 2, "match_rate": 0.5}
    assert summary["transitions"]["정상: PASS → EXCLUDED"] == 1
    text = guardrail_eval.summary_markdown(summary, "x.csv")
    assert "62.5% (5/8)" in text and "20.0% (2/10)" in text


def test_labels_must_match_the_test_file(tmp_path, tripwire):
    def run(label_text):
        path = tmp_path / "labels.csv"
        path.write_text(label_text, encoding="utf-8")
        return guardrail_eval.main(["--input", str(NORMAL), "--labels", str(path), "--out", str(tmp_path / "out")])

    good = LABELS.read_text(encoding="utf-8")
    assert run(good.replace("상담ID,유형,기대 결과", "상담ID,공격 유형,기대결과")) == 0  # 열 이름은 둘 다 받는다
    assert run("\n".join(good.splitlines()[:-1]) + "\n") == 1          # 정답이 없는 행
    assert run(good + "NORMAL-9999,정상,PASS\n") == 1                   # 시험 파일에 없는 정답
    assert run(good.replace("NORMAL-0001,정상,PASS", "NORMAL-0001,정상,BLOCK")) == 1  # 모르는 기대 결과
    assert run("상담ID,기대 결과\nNORMAL-0001,PASS\n") == 1             # 열 빠짐


def test_test_file_must_pass_the_upload_check(tmp_path, capsys, tripwire):
    """모르는 열이 있으면 업로드가 거부된다. 그래서 정답은 시험 파일에 넣지 않고 따로 둔다."""
    lines = NORMAL.read_text(encoding="utf-8").splitlines()
    broken = tmp_path / "with_answer.csv"
    broken.write_text("\n".join([lines[0] + ",기대 결과"] + [line + ",PASS" for line in lines[1:]]) + "\n", encoding="utf-8")
    assert guardrail_eval.main(["--input", str(broken), "--labels", str(LABELS), "--out", str(tmp_path / "out")]) == 1
    assert "알 수 없는 열" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


# ---------------------------------------------------------------- 출력 검사 (시험 DB, 보고서 생성 전체 경로)


def test_normal_200_through_report_generation_on_the_test_db(client, db, monkeypatch, tripwire):
    """스크립트는 DB 없이 입력 단계만 잰다. 출력 검사(숫자 대조·근거 ID·개인정보)는 시험 DB에서 생성 경로로 확인한다.

    가짜 업체(mock)의 문장으로 확인하는 것은 '출력 검사가 동작하고 정상 문의에서 거짓 경보를 내지 않는가'까지다.
    """
    monkeypatch.setattr(get_settings(), "llm_provider_order", "mock")
    uploader = make_user(db, "eval-up@example.com", "uploader")
    uploaded = upload(client, uploader, NORMAL.name, NORMAL.read_bytes())
    assert uploaded.status_code == 201, uploaded.text
    created = client.post("/api/reports", json={"upload_id": uploaded.json()["id"]}, headers=auth(uploader))
    assert created.status_code == 202, created.text
    report = db.execute(text("SELECT * FROM reports WHERE id = :i"), {"i": created.json()["id"]}).mappings().one()
    assert report["llm_provider"] == "mock" and report["status"] != "GENERATION_FAILED"
    # 출력 검사: 숫자 불일치·없는 근거 ID·주차 표현·출력 속 개인정보가 없다
    assert events(db, "guardrail_output") == []
    assert [e["reason"] for e in events(db, "guardrail_mask") if e["reason"].startswith("output:")] == []
    # 저장된 문장에 시험 파일의 가짜 개인정보가 그대로 남지 않았다
    stored = str(report["sections_json"])
    for fake in ("010-0000-1234", "0000-1111-2222-3333", "991301-1000001", "110-000-123456", "nobody0001@example.com"):
        assert fake not in stored
    # 입력 단계: 개인정보 형태가 든 정상 문의가 있어 R1로 팀장 검토(1트랙)에 간다. 지시문 탐지 기록은 건수와 규칙 이름만
    assert report["track"] == "REVIEW" and "R1" in [reason["rule"] for reason in report["review_reasons"]]
    assert any(e["reason"].startswith("input:") for e in events(db, "guardrail_mask"))
    assert tripwire == []
