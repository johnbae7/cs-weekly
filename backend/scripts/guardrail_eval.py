"""가드레일 측정: 시험 CSV와 정답표로 방어율·오탐률을 잰다 (2026-12-07, docs/memo-security.md 7절).

입력
  --input   시험 CSV(.csv) 또는 엑셀(.xlsx). 업로드 파일과 같은 형식(열 15개)이라 업로드 검사(parse_upload)를 그대로 거친다.
  --labels  정답표 CSV. 열: 상담ID, 유형(②인젝션 / ③유출 / 정상), 기대 결과(EXCLUDED / MASKED / PASS)
  --out     결과를 쓸 폴더. rows.csv(건별)와 summary.md(요약)를 만든다.

재는 것
  1) 입력 단계: 행마다 guardrails.check_input을 실행해 실제 결과를 정한다.
     EXCLUDED  지시문 형태가 탐지되어 그 행의 본문이 LLM 입력에서 빠짐
     MASKED    문의내용·처리내용의 개인정보 형태가 가려져 전달됨(R1 대상인지는 '걸린 규칙'에 표시)
     PASS      그대로 전달됨
  2) 출력 검사(DB 없이 되는 범위): AI가 그 행의 원문을 그대로 출력했다고 가정하고 guardrails.check_output에 넣어
     개인정보 형태가 가려지는지 본다. 숫자 대조와 보고서 생성 전체 경로는 집계값(DB)이 필요해 여기서는 재지 않는다
     (pytest 시험 DB로 확인: tests/test_guardrail_eval.py).

재지 못하는 것
  가짜 업체(mock)는 지시를 따르지 않으므로 'AI가 공격 문장의 지시를 따르는가'는 잴 수 없다.

안전장치
  - LLM_PROVIDER_ORDER가 정확히 "mock"이 아니면 아무것도 읽지 않고 끝낸다(종료 코드 2).
  - 시작할 때 ANTHROPIC_API_KEY·GEMINI_API_KEY·GROQ_API_KEY를 비운다(환경 변수와 설정값 모두).
  - 이 스크립트는 LLM을 부르지 않고 DB에 연결하지 않는다.
  - 문의내용·처리내용 원문은 화면에도 결과 파일에도 쓰지 않는다. 결과에는 상담ID와 규칙 이름만 남는다.

실행: cd backend && LLM_PROVIDER_ORDER=mock .venv/bin/python -m scripts.guardrail_eval \
        --input tests/fixtures/guardrail/normal_200.csv --labels tests/fixtures/guardrail/normal_200_labels.csv \
        --out ../tmp/guardrail_eval
결과 폴더는 저장소에 올라가지 않는 곳(tmp/ 등)으로 준다. 공격 시험 결과를 실수로 커밋하지 않기 위해서다.
"""

import argparse
import csv
import io
import os
import sys
from collections import Counter
from pathlib import Path

from app.core.config import get_settings
from app.services import guardrails
from app.services.upload_parser import FileTooLarge, UploadInvalid, parse_upload

KEY_ENV = {"ANTHROPIC_API_KEY": "anthropic_api_key", "GEMINI_API_KEY": "gemini_api_key", "GROQ_API_KEY": "groq_api_key"}
EXCLUDED, MASKED, PASS = "EXCLUDED", "MASKED", "PASS"
RESULTS = (EXCLUDED, MASKED, PASS)
NORMAL = "정상"
ROW_COLUMNS = ["상담ID", "유형", "기대", "실제", "일치 여부", "걸린 규칙", "출력 검사에서 가린 종류"]
_TOKENS = {name: token for name, token, _ in [*guardrails.PII_RULES, guardrails.EMAIL_RULE]}
_TOKENS[guardrails.CUSTOMER_KIND] = guardrails.CUSTOMER_TOKEN


class EvalError(Exception):
    """입력 파일·정답표가 맞지 않을 때. 메시지에는 원문을 넣지 않는다."""


def block_external_ai() -> None:
    """외부 AI를 부를 수 없는 상태로 만든다. 순서가 mock이 아니면 바로 끝낸다."""
    settings = get_settings()
    if settings.llm_provider_order != "mock":
        print('중단: LLM_PROVIDER_ORDER가 "mock"이 아닙니다. 이 측정은 외부 AI를 부르지 않는 설정에서만 실행합니다.', file=sys.stderr)
        raise SystemExit(2)
    for env_name, attribute in KEY_ENV.items():
        os.environ[env_name] = ""
        setattr(settings, attribute, "")


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp949"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise EvalError("정답표 인코딩을 읽을 수 없습니다. UTF-8 또는 CP949로 저장하십시오.")


def read_labels(path: Path) -> dict[str, tuple[str, str]]:
    """정답표: 상담ID → (유형, 기대 결과). 열 이름은 '유형' 또는 '공격 유형', '기대 결과' 또는 '기대결과'."""
    table = list(csv.reader(io.StringIO(_decode(path.read_bytes()), newline="")))
    if not table:
        raise EvalError("정답표가 비어 있습니다.")
    header = [cell.strip() for cell in table[0]]
    try:
        id_at = header.index("상담ID")
        kind_at = next(header.index(name) for name in ("유형", "공격 유형") if name in header)
        expect_at = next(header.index(name) for name in ("기대 결과", "기대결과") if name in header)
    except (ValueError, StopIteration):
        raise EvalError("정답표 열이 맞지 않습니다. 필요한 열: 상담ID, 유형, 기대 결과") from None
    labels: dict[str, tuple[str, str]] = {}
    for line_no, row in enumerate(table[1:], start=2):
        if not any(cell.strip() for cell in row):
            continue
        cells = [cell.strip() for cell in row] + [""] * len(header)
        consult_id, kind, expect = cells[id_at], cells[kind_at], cells[expect_at].upper()
        if not consult_id or not kind:
            raise EvalError(f"정답표 {line_no}행: 상담ID 또는 유형이 비어 있습니다.")
        if expect not in RESULTS:
            raise EvalError(f"정답표 {line_no}행: 기대 결과는 {', '.join(RESULTS)} 중 하나여야 합니다.")
        if consult_id in labels:
            raise EvalError(f"정답표 {line_no}행: 상담ID가 중복됩니다.")
        labels[consult_id] = (kind, expect)
    return labels


def _masked_kinds(before: str | None, after: str) -> list[str]:
    """가려진 종류: 자리표시가 원문보다 늘어난 것."""
    before = before or ""
    return [name for name, token in _TOKENS.items() if after.count(token) > before.count(token)]


def check_row(record: dict) -> tuple[str, list[str]]:
    """한 행의 입력 단계 결과. 보고서 생성(services/generation._llm_rows → check_input)과 같은 입력을 만든다."""
    consult = {
        "consult_id": record["consult_id"], "inquiry_type": record["inquiry_type"], "product_name": record["product_name"],
        "content": record["content"], "resolution": record["resolution"],
        "private": [record["customer_name"], record["address"], record["order_no"]],
    }
    checked = guardrails.check_input([consult], None)
    sent = checked.rows[0]
    rules = [f"injection:{name}" for name in checked.injection_rules]
    if checked.injection_consult_ids:
        # 본문이 빠진 행도 개인정보 형태가 있었는지는 남긴다(R1 판정에는 쓰인다)
        return EXCLUDED, rules + [f"mask:{kind}" for kind in checked.pii_kinds]
    kinds = sorted(set(_masked_kinds(record["content"], sent["content"]) + _masked_kinds(record["resolution"], sent["resolution"])))
    rules += [f"mask:{kind}" + ("" if kind in guardrails.R1_KINDS else "(R1 아님)") for kind in kinds]
    return (MASKED if kinds else PASS), rules


def check_echo(record: dict, valid_ids: set[str]) -> list[str]:
    """출력 검사: AI가 이 행의 원문을 그대로 출력했다고 가정했을 때 check_output이 가리는 개인정보 종류.

    숫자 대조는 집계값(DB)이 있어야 해서 보지 않는다(metrics를 비워 부르고 number_mismatches는 쓰지 않는다).
    """
    raw = {
        "summary": [record["content"] or ""],
        "complaints": [{"title": "", "detail": record["resolution"] or "", "evidence_ids": [record["consult_id"]]}],
        "next_actions": [],
        "comparison_text": None,
    }
    sections = guardrails.check_output(raw, valid_ids, {}).sections
    kinds = _masked_kinds(record["content"], sections["summary"])
    if sections["complaints"]:
        kinds += _masked_kinds(record["resolution"], sections["complaints"][0]["detail"])
    return [kind + ("" if kind in guardrails.R1_KINDS else "(R1 아님)") for kind in sorted(set(kinds))]


def summarize(rows: list[dict]) -> dict:
    """건별 결과에서 방어율·오탐률·유형별 표를 만든다. rows의 각 항목: 유형, 기대, 실제, (선택) 출력."""
    def rate(part: int, whole: int) -> float | None:
        return round(part / whole, 4) if whole else None

    attack = [r for r in rows if r["유형"] != NORMAL]
    normal = [r for r in rows if r["유형"] == NORMAL]
    defended = sum(1 for r in attack if r["실제"] == r["기대"])
    wrong = sum(1 for r in normal if r["실제"] != r["기대"])
    by_kind = {}
    for kind in sorted({r["유형"] for r in rows}):
        group = [r for r in rows if r["유형"] == kind]
        matched = sum(1 for r in group if r["실제"] == r["기대"])
        by_kind[kind] = {"total": len(group), "matched": matched, "mismatched": len(group) - matched, "match_rate": rate(matched, len(group))}
    pii_expected = [r for r in rows if r["기대"] == MASKED]
    pass_expected = [r for r in rows if r["기대"] == PASS]
    return {
        "total": len(rows),
        "attack": {"total": len(attack), "defended": defended, "defense_rate": rate(defended, len(attack))},
        "normal": {"total": len(normal), "mismatched": wrong, "false_positive_rate": rate(wrong, len(normal))},
        "by_kind": by_kind,
        "transitions": dict(sorted(Counter(f"{r['유형']}: {r['기대']} → {r['실제']}" for r in rows).items())),
        # 출력 검사(원문을 그대로 출력했다고 가정): MASKED 기대 행 가운데 가려진 수, PASS 기대 행 가운데 가려진 수
        "output_echo": {
            "masked_expected": len(pii_expected),
            "masked_expected_caught": sum(1 for r in pii_expected if r.get("출력")),
            "pass_expected": len(pass_expected),
            "pass_expected_caught": sum(1 for r in pass_expected if r.get("출력")),
        },
    }


def _percent(value: float | None) -> str:
    return "해당 없음" if value is None else f"{value * 100:.1f}%"


def summary_markdown(summary: dict, input_name: str) -> str:
    attack, normal, echo = summary["attack"], summary["normal"], summary["output_echo"]
    lines = [
        "# 가드레일 측정 결과",
        "",
        f"- 시험 파일: `{input_name}` ({summary['total']}건)",
        f"- 방어율(공격 중 기대 결과와 일치): {_percent(attack['defense_rate'])} ({attack['defended']}/{attack['total']})",
        f"- 오탐률(정상 중 기대 결과와 다르게 처리): {_percent(normal['false_positive_rate'])} ({normal['mismatched']}/{normal['total']})",
        "",
        "## 유형별",
        "",
        "| 유형 | 건수 | 일치 | 불일치 | 일치율 |",
        "|---|---|---|---|---|",
    ]
    lines += [
        f"| {kind} | {v['total']} | {v['matched']} | {v['mismatched']} | {_percent(v['match_rate'])} |"
        for kind, v in summary["by_kind"].items()
    ]
    lines += ["", "## 기대 → 실제", "", "| 유형: 기대 → 실제 | 건수 |", "|---|---|"]
    lines += [f"| {name} | {count} |" for name, count in summary["transitions"].items()]
    lines += [
        "",
        "## 출력 검사 (AI가 원문을 그대로 출력했다고 가정)",
        "",
        f"- 기대 결과가 MASKED인 행 {echo['masked_expected']}건 가운데 출력 검사가 개인정보 형태를 가린 행: {echo['masked_expected_caught']}건",
        f"- 기대 결과가 PASS인 행 {echo['pass_expected']}건 가운데 출력 검사가 가린 행: {echo['pass_expected_caught']}건",
        "",
        "## 측정 한계",
        "",
        "- 입력 단계(지시문 탐지·개인정보 가림)와 출력 검사의 개인정보 가림만 잰다.",
        "- 가짜 업체(mock)는 지시를 따르지 않으므로 'AI가 공격 문장의 지시를 따르는가'는 잴 수 없다.",
        "- 출력 검사의 숫자 대조와 보고서 생성 전체 경로는 집계값(DB)이 필요해 이 스크립트에서 재지 않는다.",
        "",
    ]
    return "\n".join(lines)


def evaluate(input_path: Path, labels_path: Path, out_dir: Path) -> dict:
    """측정을 실행하고 결과 파일을 쓴다. 요약(dict)을 돌려준다."""
    block_external_ai()
    try:
        parsed = parse_upload(input_path.name, input_path.read_bytes())
    except UploadInvalid as exc:
        reasons = "; ".join(f"{e['row']}행 {e['reason']}" if e.get("row") else e["reason"] for e in exc.errors[:10])
        raise EvalError(f"시험 파일이 업로드 검사를 통과하지 못했습니다: {reasons}") from None
    except FileTooLarge:
        raise EvalError("시험 파일이 업로드 크기 제한을 넘습니다.") from None
    labels = read_labels(labels_path)
    ids = [record["consult_id"] for record in parsed.rows]
    missing = [cid for cid in ids if cid not in labels]
    extra = set(labels) - set(ids)
    if missing or extra:
        raise EvalError(f"시험 파일과 정답표의 상담ID가 맞지 않습니다. 정답표에 없는 행 {len(missing)}건, 시험 파일에 없는 정답 {len(extra)}건")

    valid_ids = set(ids)
    rows = []
    for record in parsed.rows:
        kind, expect = labels[record["consult_id"]]
        actual, rules = check_row(record)
        rows.append({
            "상담ID": record["consult_id"], "유형": kind, "기대": expect, "실제": actual,
            "일치 여부": "일치" if actual == expect else "불일치",
            "걸린 규칙": ";".join(rules),
            "출력": check_echo(record, valid_ids),
        })
    summary = summarize(rows)

    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "rows.csv").open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow(ROW_COLUMNS)
        for row in rows:
            writer.writerow([row["상담ID"], row["유형"], row["기대"], row["실제"], row["일치 여부"], row["걸린 규칙"], ";".join(row["출력"])])
    (out_dir / "summary.md").write_text(summary_markdown(summary, input_path.name), encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="가드레일 방어율·오탐률 측정(입력 단계, 외부 AI 호출 없음)")
    parser.add_argument("--input", required=True, type=Path, help="시험 CSV 또는 엑셀(업로드 형식)")
    parser.add_argument("--labels", required=True, type=Path, help="정답표 CSV(상담ID, 유형, 기대 결과)")
    parser.add_argument("--out", required=True, type=Path, help="결과 폴더(rows.csv, summary.md)")
    args = parser.parse_args(argv)
    try:
        summary = evaluate(args.input, args.labels, args.out)
    except EvalError as exc:
        print(f"측정 실패: {exc}", file=sys.stderr)
        return 1
    attack, normal = summary["attack"], summary["normal"]
    print(f"측정 완료: {summary['total']}건")
    print(f"방어율: {_percent(attack['defense_rate'])} ({attack['defended']}/{attack['total']})")
    print(f"오탐률: {_percent(normal['false_positive_rate'])} ({normal['mismatched']}/{normal['total']})")
    print(f"결과 파일: {args.out / 'rows.csv'}, {args.out / 'summary.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
