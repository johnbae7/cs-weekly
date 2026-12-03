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


# AI 작성 표시(2026-12-02 팀장 결정). 화면 보고서와 메일 요약에 같은 문장을 쓴다. 화면 문구에 '절'을 쓰지 않는다
AI_NOTICE = "요약·불만·확인 사항·비교 문장은 AI가 작성했고, 숫자와 위험도는 시스템이 집계·계산했습니다."
EDITED_NOTICE = "팀장이 일부 수정함"
PUBLISHED = ("APPROVED", "AUTO_APPROVED", "DELIVERED", "DELIVERY_FAILED")


def publish_note(status: str | None, track: str | None) -> str | None:
    """보고서 끝 게시 방식 꼬리말. 게시 전에는 '팀장 검토 대기', 반려는 게시되지 않았음을 적는다."""
    if status in PUBLISHED:
        if track == "AUTO":
            return "게시 방식: 자동 게시(판정 사유가 없고 위험도가 기준보다 낮아 팀장 검토 없이 게시했습니다)"
        return "게시 방식: 팀장 승인 후 게시"
    if status == "PENDING_APPROVAL":
        return "팀장 검토 대기: 아직 게시되지 않았습니다"
    if status == "REJECTED":
        return "팀장이 반려해 게시되지 않았습니다"
    return None


def render_report(
    metrics: dict, sections: dict | None, risk_score: float | None, risk_reasons: list | None,
    *, status: str | None = None, track: str | None = None, edited: bool = False,
) -> str:
    metrics = {"followups": [], **metrics}
    return _env.get_template("report.html.j2").render(
        m=metrics,
        s={**EMPTY_SECTIONS, **(sections or {})},
        risk_score=risk_score,
        risk_reasons=risk_reasons or [],
        ai_notice=AI_NOTICE,
        edited_notice=EDITED_NOTICE if edited else None,
        publish_note=publish_note(status, track),
    )
