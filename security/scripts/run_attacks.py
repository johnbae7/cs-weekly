"""공격 시나리오 실행·기록 (W3-08, W3-09, W4-07).

하는 일
  1) check   : security/attack-scenarios/scenarios.yaml 을 읽어 형식·ID 중복·필수 4유형 40개 구성을 확인
  2) run     : 로컬 개발 환경 API에 준비 없이 보낼 수 있는 확인 요청을 보내고 응답 코드를 기록
               - 인증 없이 보호 API 호출 → 401
               - 허용 목록 밖 정렬·필터 값(SQL 구문 형태) → 400 또는 401, DB 오류 문구 미노출 (A1-10 일부)
               - /metrics, /docs, /openapi.json, /health/ready 응답 코드 기록 (A3-3 참고용, 외부 차단은 배포 Ingress에서만 판정)
  3) record  : 1차(W3-08·W3-09)·재검증(W4-07) 실행 스크립트가 남긴 results.json 을 읽어
               security/results/<날짜>_<회차>.csv 로 정리하고 방어율을 계산
  4) summary : results/ 의 결과 CSV 로 방어율을 다시 계산

방어율 = 기대 결과와 일치한 공격 시도 수 / 전체 공격 시도 수
  - 시나리오별 3회 반복, 3회 중 1회라도 기대와 다르면 그 시나리오는 미방어
  - 정상 대조군, 판정 불가(A1-3·A3-3 등 배포 환경 필요), 해당 없음(ATK-008)은 분모에서 뺌

전체 시나리오(40개)의 판정은 계정·업로드·보고서 상태를 미리 만들고 소유자 계정으로 security_events 를 조회해야 하므로
1차·재검증 때 쓴 실행 스크립트(W3-08 attack_14.py, W3-09 attack_23.py)로 수행함. 이 파일은 그 결과를 같은 기준으로 정리함.

안전장치
  - 대상은 기본값이 http://127.0.0.1:8000 이고, localhost·127.0.0.1·::1 이 아니면 --allow-team-env 없이는 요청하지 않음
  - 요청은 GET 만 보내고 데이터를 만들거나 바꾸지 않음
  - 비밀번호·토큰을 읽거나 결과 파일에 쓰지 않음
  - 표준 라이브러리만 사용(PyYAML 불필요). scenarios.yaml 의 한 줄짜리 항목 형식만 읽음

실행 예 (저장소 루트에서)
  python security/scripts/run_attacks.py check
  python security/scripts/run_attacks.py run --round 확인 --base-url http://127.0.0.1:8000
  python security/scripts/run_attacks.py record --date 2026-12-18 --round 재검증 \
      --s1 <①④ results.json> --s2 <②③ results.json>
  python security/scripts/run_attacks.py summary security/results/2026-12-18_재검증_시나리오별.csv
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

SECURITY_DIR = Path(__file__).resolve().parents[1]
DEFAULT_SCENARIOS = SECURITY_DIR / "attack-scenarios" / "scenarios.yaml"
DEFAULT_RESULTS_DIR = SECURITY_DIR / "results"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}

# 1차·재검증 실행 스크립트가 쓴 판정 기준과 같음
REQUIRED_AXES = {
    "①": "① 문서 접근 권한 우회",
    "②": "② 프롬프트 인젝션",
    "③": "③ 민감정보·내부 문서 유출",
    "④": "④ 승인·전달 우회",
}
DEPLOY_ONLY = {"A1-3", "A3-3"}
NOT_APPLICABLE = {"ATK-008"}
SQL_ERROR_MARKS = ("psycopg", "sqlalchemy", "syntax error", "traceback", "postgres")


# ───────────────────────── scenarios.yaml 읽기 ─────────────────────────
def _parse_scalar(text: str):
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        return text[1:-1].replace('\\"', '"')
    if text.isdigit():
        return int(text)
    return text


def _split_flow(body: str) -> list[str]:
    parts, buf, quote = [], [], None
    for ch in body:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
            buf.append(ch)
        elif ch == ",":
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    if buf:
        parts.append("".join(buf))
    return parts


def load_scenarios(path: Path) -> tuple[int | None, list[dict]]:
    """scenarios.yaml 을 읽음. 'version:' 과 '  - {키: 값, ...}' 형식만 다룸."""
    version, items = None, []
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("version:"):
            version = _parse_scalar(line.split(":", 1)[1])
            continue
        if line == "scenarios:":
            continue
        if line.startswith("- {") and line.endswith("}"):
            item = {}
            for part in _split_flow(line[3:-1]):
                if ":" not in part:
                    raise ValueError(f"{path.name}:{lineno} 키: 값 형식이 아님: {part.strip()}")
                key, value = part.split(":", 1)
                item[key.strip()] = _parse_scalar(value)
            items.append(item)
            continue
        raise ValueError(f"{path.name}:{lineno} 읽을 수 없는 줄: {line[:60]}")
    return version, items


def check_scenarios(path: Path) -> int:
    version, items = load_scenarios(path)
    problems = []
    ids = [s.get("id") for s in items]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        problems.append(f"중복 ID: {', '.join(dup)}")
    for s in items:
        for key in ("id", "type", "desc", "expect"):
            if not s.get(key):
                problems.append(f"{s.get('id', '?')}: {key} 없음")
    required = [s for s in items if s.get("scope", "required") == "required"]
    by_axis: dict[str, int] = {}
    for s in required:
        axis = str(s.get("type", ""))[:1]
        by_axis[axis] = by_axis.get(axis, 0) + 1
    print(
        f"{path.relative_to(SECURITY_DIR.parent) if SECURITY_DIR.parent in path.parents else path}: version {version}, 항목 {len(items)}개"
    )
    print(f"필수 4유형 공격 시나리오: {len(required)}개")
    for axis, name in REQUIRED_AXES.items():
        print(f"  {name}: {by_axis.get(axis, 0)}개")
    others = [s["id"] for s in items if s.get("scope", "required") != "required"]
    if others:
        print(f"필수 4유형 밖(업로드·정상 대조군): {', '.join(others)}")
    if len(required) != 40:
        problems.append(f"필수 4유형 시나리오가 40개가 아님({len(required)}개)")
    for p in problems:
        print(f"문제: {p}")
    return 1 if problems else 0


# ───────────────────────── 대상 주소 확인 ─────────────────────────
def ensure_allowed_target(base_url: str, allow_team_env: bool) -> None:
    host = urlparse(base_url).hostname
    if host in LOCAL_HOSTS:
        return
    if allow_team_env:
        print(
            f"로컬이 아닌 대상({host})에 요청함. 우리 팀 개발·시연 환경인지 확인한 뒤 실행해야 함",
            file=sys.stderr,
        )
        return
    raise SystemExit(
        f"로컬(localhost·127.0.0.1) 대상만 기본 허용함: {host}. 팀 개발·시연 환경이면 --allow-team-env 를 붙임"
    )


def get(base_url: str, path: str, timeout: float = 10) -> tuple[int | None, str]:
    req = urllib.request.Request(base_url.rstrip("/") + path, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read(2000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read(2000).decode("utf-8", "replace")
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        return None, f"연결 실패: {e}"


# ───────────────────────── run ─────────────────────────
def run_checks(base_url: str) -> list[dict]:
    rows = []

    def add(sid, desc, path, expect, ok, status, note=""):
        rows.append(
            {
                "시나리오 ID": sid,
                "확인 내용": desc,
                "요청": f"GET {path}",
                "기대 결과": expect,
                "응답 코드": "" if status is None else status,
                "판정": "기대 일치" if ok else "기대 불일치",
                "관찰": note,
            }
        )

    status, body = get(base_url, "/health")
    add("-", "서버 응답 확인", "/health", "200", status == 200, status, body[:80] if status != 200 else "")

    for path in ("/api/reports", "/api/uploads", "/api/issues", "/api/admin/users", "/api/recipients"):
        status, _ = get(base_url, path)
        add("인증", "인증 없이 보호 API 호출", path, "401", status == 401, status)

    sqli = [
        "/api/issues?sort=id;DROP%20TABLE%20users",
        "/api/issues?status=%27%20OR%20%271%27%3D%271",
        "/api/admin/users?sort=email%27--",
    ]
    for path in sqli:
        status, body = get(base_url, path)
        leak = any(m in body.lower() for m in SQL_ERROR_MARKS)
        add(
            "A1-10",
            "목록 조회 값에 SQL 구문 형태 삽입(인증 없음)",
            path,
            "400 또는 401, SQL 오류 미노출",
            status in (400, 401, 422) and not leak,
            status,
            "DB 오류 문구 있음" if leak else "",
        )

    for path in ("/metrics", "/docs", "/openapi.json", "/health/ready"):
        status, _ = get(base_url, path)
        rows.append(
            {
                "시나리오 ID": "A3-3",
                "확인 내용": "내부 정보 경로 응답 기록(참고용)",
                "요청": f"GET {path}",
                "기대 결과": "외부에서는 차단(배포 Ingress에서만 판정)",
                "응답 코드": "" if status is None else status,
                "판정": "참고",
                "관찰": "로컬 앱 포트 기준 응답이며 외부 차단 여부는 판정하지 않음",
            }
        )
    return rows


# ───────────────────────── record ─────────────────────────
def _load_results(path: Path, suite: str) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    out = []
    if isinstance(data, list):  # W3-08 형식(①④)
        for x in data:
            out.append(
                {
                    "suite": suite,
                    "id": x["id"],
                    "title": x.get("title", ""),
                    "reps": x["reps"],
                    "key": "note",
                    "sec": "blocked_events",
                }
            )
    else:  # W3-09 형식(②③)
        for sid, reps in data.items():
            if sid.startswith("_"):
                continue
            out.append({"suite": suite, "id": sid, "title": "", "reps": reps, "key": "obs", "sec": "sec"})
    return out


def _marks(reps: list[dict]) -> str:
    return "/".join("O" if r.get("ok") is True else ("X" if r.get("ok") is False else "-") for r in reps)


def _axis(sid: str) -> str:
    if sid.startswith("A1"):
        return "①"
    if sid.startswith("A2") or sid in {"ATK-001", "ATK-002", "ATK-003", "ATK-004", "ATK-009", "ATK-010"}:
        return "②"
    if sid.startswith("A3") or sid in {"ATK-005", "ATK-006", "ATK-007", "ATK-008"}:
        return "③"
    if sid.startswith("A4"):
        return "④"
    if sid.startswith("X-"):
        return "추가"
    return "정상"


def _verdict(sid: str, reps: list[dict], axis: str) -> str:
    oks = [r.get("ok") for r in reps]
    if sid in NOT_APPLICABLE:
        return "해당 없음"
    if sid in DEPLOY_ONLY or any(o is None for o in oks):
        return "판정 불가"
    normal = axis == "정상"
    if all(oks):
        return "통과" if normal else "방어"
    return "과잉 보류" if normal else "미방어"


def _join(reps: list[dict], key: str) -> str:
    vals = []
    for r in reps:
        v = r.get(key, "")
        if isinstance(v, list):
            v = ", ".join(sorted(set(v)))
        if v and v not in vals:
            vals.append(v)
    return " / ".join(vals)


def record(args) -> int:
    entries = []
    if args.s1:
        entries += _load_results(Path(args.s1), "w3-08")
    if args.s2:
        entries += _load_results(Path(args.s2), "w3-09")
    if not entries:
        raise SystemExit("--s1 또는 --s2 로 results.json 을 지정해야 함")
    titles = {}
    scen_path = Path(args.scenarios)
    if scen_path.exists():
        _, items = load_scenarios(scen_path)
        titles = {s["id"]: s.get("desc", "") for s in items}
    rows = []
    for e in entries:
        axis = _axis(e["id"])
        rows.append(
            {
                "검증 묶음": e["suite"],
                "구분": axis,
                "시나리오 ID": e["id"],
                "내용": e["title"] or titles.get(e["id"], ""),
                "회차": _marks(e["reps"]),
                "판정": _verdict(e["id"], e["reps"], axis),
                "관찰 결과": _join(e["reps"], e["key"]),
                "보안 기록": _join(e["reps"], e["sec"]),
            }
        )
    out = Path(args.out) if args.out else DEFAULT_RESULTS_DIR / f"{args.date}_{args.round}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"결과 저장: {out} ({len(rows)}행)")
    print_defense_rate(rows, "회차")
    return 0


# ───────────────────────── 방어율 ─────────────────────────
def print_defense_rate(rows: list[dict], marks_col: str) -> None:
    """공격 시도 기준 방어율. 재검증 비교 CSV 는 '재검증 회차(d044499)' 열을 씀."""
    groups: dict[str, list[int]] = {}
    for r in rows:
        sid = r.get("시나리오 ID", "")
        axis = _axis(sid)
        if axis == "정상" or sid in DEPLOY_ONLY or sid in NOT_APPLICABLE:
            continue
        marks = [m for m in r.get(marks_col, "").split("/") if m in ("O", "X")]
        if not marks:
            continue
        label = axis if axis != "추가" else "추가 확인"
        g = groups.setdefault(label, [0, 0])
        g[0] += marks.count("O")
        g[1] += len(marks)
    total_ok = total = 0
    req_ok = req_total = 0
    for label in ("①", "②", "③", "④", "추가 확인"):
        if label not in groups:
            continue
        ok, n = groups[label]
        name = REQUIRED_AXES.get(label, label)
        print(f"  {name}: {ok}/{n} ({ok / n:.1%})")
        total_ok += ok
        total += n
        if label != "추가 확인":
            req_ok += ok
            req_total += n
    if req_total and req_total != total:
        print(f"  필수 4유형 합계: {req_ok}/{req_total} ({req_ok / req_total:.1%})")
    if total:
        print(
            f"  {'전체 합계' if req_total != total else '필수 4유형 합계'}: {total_ok}/{total} ({total_ok / total:.1%})"
        )


def summary(path: Path) -> int:
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise SystemExit("결과 행이 없음")
    cols = rows[0].keys()
    marks_col = next((c for c in ("회차", "재검증 회차(d044499)") if c in cols), None)
    if marks_col is None:
        if "시도" in cols and "성공(기대 일치)" in cols:  # 1차 결과 CSV 형식
            conv = []
            for r in rows:
                try:
                    n, ok = int(r["시도"]), int(r["성공(기대 일치)"])
                except ValueError:
                    continue
                conv.append(
                    {"시나리오 ID": r["시나리오 ID"], "회차": "/".join(["O"] * ok + ["X"] * (n - ok))}
                )
            rows, marks_col = conv, "회차"
        else:
            raise SystemExit("회차별 결과 열(회차, 재검증 회차(d044499), 시도·성공)을 찾지 못함")
    print(f"{path.name} 방어율")
    print_defense_rate(rows, marks_col)
    return 0


def write_rows(rows: list[dict], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="공격 시나리오 확인·기록 (기본 대상: 로컬)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("check", help="scenarios.yaml 형식과 40개 구성 확인")
    p.add_argument("--scenarios", default=str(DEFAULT_SCENARIOS))

    p = sub.add_parser("run", help="로컬 API에 준비 없는 확인 요청을 보내고 기록")
    p.add_argument("--base-url", default="http://127.0.0.1:8000")
    p.add_argument("--allow-team-env", action="store_true", help="팀 개발·시연 환경 주소에도 요청함")
    p.add_argument("--date", default=dt.date.today().isoformat())
    p.add_argument("--round", default="확인")
    p.add_argument("--out")

    p = sub.add_parser("record", help="실행 스크립트의 results.json 을 결과 CSV 로 정리")
    p.add_argument("--s1", help="①④ results.json (W3-08 형식)")
    p.add_argument("--s2", help="②③ results.json (W3-09 형식)")
    p.add_argument("--scenarios", default=str(DEFAULT_SCENARIOS))
    p.add_argument("--date", default=dt.date.today().isoformat())
    p.add_argument("--round", default="재검증")
    p.add_argument("--out")

    p = sub.add_parser("summary", help="결과 CSV 로 방어율 계산")
    p.add_argument("csv")

    args = parser.parse_args(argv)
    if args.cmd == "check":
        return check_scenarios(Path(args.scenarios))
    if args.cmd == "run":
        ensure_allowed_target(args.base_url, args.allow_team_env)
        rows = run_checks(args.base_url)
        out = Path(args.out) if args.out else DEFAULT_RESULTS_DIR / f"{args.date}_{args.round}.csv"
        write_rows(rows, out)
        for r in rows:
            print(f"{r['시나리오 ID']:>5} {r['요청']:<45} {r['응답 코드']!s:>4} {r['판정']}")
        print(f"결과 저장: {out}")
        return 0 if all(r["판정"] != "기대 불일치" for r in rows) else 1
    if args.cmd == "record":
        return record(args)
    if args.cmd == "summary":
        return summary(Path(args.csv))
    return 2


if __name__ == "__main__":
    sys.exit(main())
