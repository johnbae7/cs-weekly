"""보고서 HTML 생성 (AD-3 / T3-4-2). Jinja2 autoescape를 켠다. 템플릿에서 |safe를 쓰지 않는다.

- 숫자 절은 metrics_json, 문장 절은 sections_json에서 온다. HTML은 저장하지 않고 조회할 때마다 만든다
  (검토자가 문장을 고치면 바로 반영된다).
- 상담 내용에 스크립트가 들어 있어도 글자로만 나온다(U-2). 화면은 iframe sandbox로 한 번 더 막는다.
"""

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

_env = Environment(
    loader=FileSystemLoader(Path(__file__).resolve().parents[1] / "templates"),
    autoescape=select_autoescape(enabled_extensions=("html", "j2"), default=True),
    undefined=StrictUndefined,
)
def format_score(value) -> str:
    """위험도 표시: 정수면 정수(80), 소수가 있으면 한 자리(44.7)."""
    f = float(value)
    return f"{f:.0f}" if f.is_integer() else f"{f:.1f}"


_env.filters["score"] = format_score
EMPTY_SECTIONS = {"summary": "", "complaints": [], "next_actions": [], "comparison_text": None}


def render_report(metrics: dict, sections: dict | None, risk_score: float | None, risk_reasons: list | None) -> str:
    metrics = {"followups": [], **metrics}
    return _env.get_template("report.html.j2").render(
        m=metrics,
        s={**EMPTY_SECTIONS, **(sections or {})},
        risk_score=risk_score,
        risk_reasons=risk_reasons or [],
    )
