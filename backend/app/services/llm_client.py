"""LLM 호출과 실패 전환 (AD-1 / T3-4-1). 순서: LLM_PROVIDER_ORDER (기본 claude → gemini → groq)

- 업체당 1회만 시도한다(재시도 없음). 시간 초과·오류·형식이 깨진 응답이면 다음 업체로 넘어간다.
- 키나 모델 이름이 비어 있는 업체는 건너뛴다.
- 모두 실패하면 LLMUnavailable → 보고서는 GENERATION_FAILED (E-2).
- 어느 업체가 답했는지, 걸린 시간, 실패 사유, 전환 횟수를 지표로 남긴다(이름은 core/metrics.py).
- 요청 본문·응답 본문·키는 로그에 남기지 않는다.
- mock: 키 없이 화면을 확인할 때 쓰는 가짜 업체(LLM_PROVIDER_ORDER=mock). 집계값으로 정해진 문장을 만든다.
"""

import json
import logging
import time
from collections.abc import Callable

import anthropic
import httpx

from app.core.config import Settings, get_settings
from app.core.metrics import LLM_FAILURES, LLM_FALLBACKS, LLM_LATENCY, LLM_REQUESTS
from app.services.prompting import OUTPUT_SCHEMA, SYSTEM_PROMPT, validate_output

logger = logging.getLogger(__name__)
MAX_OUTPUT_TOKENS = 16000


class LLMUnavailable(Exception):
    """쓸 수 있는 업체가 없거나 모두 실패했다."""


class ProviderError(Exception):
    def __init__(self, reason: str):  # timeout / error / invalid_output / no_key (docs/contract.md 5절)
        self.reason = reason


def _call_claude(system: str, user: str, settings: Settings, context: dict) -> str:
    # 공식 SDK. 재시도는 끈다(업체당 1회). 출력은 JSON 스키마로 고정한다
    client = anthropic.Anthropic(api_key=settings.anthropic_api_key, timeout=settings.llm_timeout, max_retries=0)
    try:
        response = client.messages.create(
            model=settings.claude_model,
            max_tokens=MAX_OUTPUT_TOKENS,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config={"format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}},
        )
    except anthropic.APITimeoutError:
        raise ProviderError("timeout") from None
    except anthropic.APIError:
        raise ProviderError("error") from None
    # 비용 확인용 사용량(토큰 수만. 내용은 남기지 않는다)
    usage = getattr(response, "usage", None)
    if usage is not None:
        logger.info(
            "LLM 사용량: provider=claude model=%s input_tokens=%s output_tokens=%s",
            settings.claude_model, getattr(usage, "input_tokens", "?"), getattr(usage, "output_tokens", "?"),
        )
    if response.stop_reason != "end_turn":  # refusal, max_tokens 등: 쓸 수 있는 답이 아니다
        raise ProviderError("invalid_output")
    text = next((block.text for block in response.content if block.type == "text"), None)
    if not text:
        raise ProviderError("invalid_output")
    return text


def _post_json(url: str, headers: dict, body: dict, timeout: int) -> dict:
    try:
        with httpx.Client(timeout=timeout) as client:
            response = client.post(url, headers=headers, json=body)
        response.raise_for_status()
        return response.json()
    except httpx.TimeoutException:
        raise ProviderError("timeout") from None
    except (httpx.HTTPError, ValueError):
        raise ProviderError("error") from None


def _call_gemini(system: str, user: str, settings: Settings, context: dict) -> str:
    data = _post_json(
        f"https://generativelanguage.googleapis.com/v1beta/models/{settings.gemini_model}:generateContent",
        {"x-goog-api-key": settings.gemini_api_key},
        {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"responseMimeType": "application/json"},
        },
        settings.llm_timeout,
    )
    try:
        return data["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, TypeError):
        raise ProviderError("invalid_output") from None


def _call_groq(system: str, user: str, settings: Settings, context: dict) -> str:
    data = _post_json(
        "https://api.groq.com/openai/v1/chat/completions",
        {"Authorization": f"Bearer {settings.groq_api_key}"},
        {
            "model": settings.groq_model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {"type": "json_object"},
        },
        settings.llm_timeout,
    )
    try:
        return data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise ProviderError("invalid_output") from None


def _call_mock(system: str, user: str, settings: Settings, context: dict) -> str:
    """가짜 업체. 집계값만으로 문장을 만든다(숫자는 집계값 그대로, 근거 ID는 실제 행에서)."""
    metrics, rows = context["metrics"], context["rows"]
    kpi, period = metrics["kpi"], metrics["period"]
    types = sorted(metrics["by_type"], key=lambda t: -t["count"])
    top = metrics["top_products"][0] if metrics["top_products"] else None
    compare = metrics.get("compare")

    def ids_for(inquiry_type: str) -> list[str]:
        return [r["consult_id"] for r in rows if r["inquiry_type"] == inquiry_type][:2]

    summary = [
        f"{period['week_key']} 기간에 상담 {kpi['total']}건이 접수되었고 완료율은 {kpi['completion_rate']}%입니다.",
        f"문의 유형은 {types[0]['name']}이(가) {types[0]['count']}건으로 가장 많았습니다.",
        (f"상품별로는 {top['product']} 문의가 {top['count']}건으로 가장 많았습니다." if top else "상품이 지정된 문의는 없었습니다."),
    ]
    complaints = [
        {"title": f"{t['name']} 문의", "detail": f"{t['name']} 관련 문의가 {t['count']}건 접수되었습니다.", "evidence_ids": ids_for(t["name"])}
        for t in types[:3]
    ]
    comparison = None
    if compare:
        rising = max(compare["by_type"], key=lambda line: line["delta"])
        comparison = (
            f"비교 기준({compare['previous']['week_key']})보다 {rising['name']} 문의가 {rising['delta']}건 늘었습니다."
            if rising["delta"] > 0
            else f"비교 기준({compare['previous']['week_key']})보다 늘어난 문의 유형이 없습니다."
        )
    # 위험도는 만들지 않는다(코드가 계산한다). 코드 점수가 있으면 그 점수와 근거를 설명하는 문장만 쓴다
    risk = context.get("risk")
    actions = [f"{types[0]['name']} 문의의 처리 현황을 확인합니다.", "미처리 상담의 처리 일정을 확인합니다."]
    if risk:
        actions.insert(0, f"위험도는 {risk['score_text']}점입니다. 근거: {risk['reason']}")
    return json.dumps(
        {
            "summary": summary,
            "complaints": complaints,
            "next_actions": actions,
            "comparison_text": comparison,
        },
        ensure_ascii=False,
    )


PROVIDERS: dict[str, Callable[[str, str, Settings, dict], str]] = {
    "claude": _call_claude,
    "gemini": _call_gemini,
    "groq": _call_groq,
    "mock": _call_mock,
}


def _configured(name: str, settings: Settings) -> bool:
    if name == "mock":
        return True
    key = {"claude": settings.anthropic_api_key, "gemini": settings.gemini_api_key, "groq": settings.groq_api_key}[name]
    model = {"claude": settings.claude_model, "gemini": settings.gemini_model, "groq": settings.groq_model}[name]
    return bool(key.strip() and model.strip())


def generate(user_prompt: str, context: dict, system_prompt: str = SYSTEM_PROMPT) -> tuple[str, dict]:
    """순서대로 시도해 (답한 업체 이름, 형식 검사를 통과한 dict)를 돌려준다."""
    settings = get_settings()
    order = [name for name in settings.llm_providers if name in PROVIDERS]
    for position, name in enumerate(order):
        has_next = position < len(order) - 1
        if not _configured(name, settings):
            LLM_FAILURES.labels(name, "no_key").inc()  # 키 또는 모델 이름이 비어 있음
            if has_next:
                LLM_FALLBACKS.labels(name).inc()
            continue
        started = time.perf_counter()
        try:
            text = PROVIDERS[name](system_prompt, user_prompt, settings, context)
            try:
                data = json.loads(text)
            except (TypeError, ValueError):
                raise ProviderError("invalid_output") from None
            if not validate_output(data):
                raise ProviderError("invalid_output")
        except ProviderError as exc:
            LLM_LATENCY.labels(name).observe(time.perf_counter() - started)
            LLM_REQUESTS.labels(name, "failure").inc()
            LLM_FAILURES.labels(name, exc.reason).inc()
            logger.warning("LLM 실패: provider=%s reason=%s", name, exc.reason)
            if has_next:
                LLM_FALLBACKS.labels(name).inc()
            continue
        LLM_LATENCY.labels(name).observe(time.perf_counter() - started)
        LLM_REQUESTS.labels(name, "success").inc()
        return name, data
    raise LLMUnavailable
