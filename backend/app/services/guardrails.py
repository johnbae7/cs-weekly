"""가드레일 (docs/prd.md 7.1의 4·6·9번 / T3-3-1, T3-3-2, T3-5-1). 정규식·패턴은 이 파일 한 곳에만 둔다.

입력  : LLM에 보내기 전 개인정보 마스킹, 추가 요청·문의내용의 인젝션 패턴 검사
출력  : AI 문장의 개인정보 재검사·마스킹, 근거 상담ID 존재 확인, 문장 속 숫자 대조
전달  : 보고서 상태·허용 목록·계정 상태 확인 (8단계에서 추가)

- 판정과 마스킹은 AI가 아니라 이 코드(정규식)가 한다.
- 마스킹 전 내용은 로그·보안 이벤트에 남기지 않는다. 이벤트에는 패턴 이름과 상담ID만 남긴다.
- 패턴은 잠정값이다(보안 확정 전). 바꾸면 tests/test_guardrails.py와 공격 시나리오로 다시 확인한다.
"""

import re
from dataclasses import dataclass, field

# ── 개인정보·비밀값 패턴 (R1 대상) ──────────────────────────────
# 순서가 중요하다: 긴 형태(카드·주민번호)를 먼저 가려야 전화·계좌 패턴이 일부만 잡지 않는다.
_SEP = r"[-\s.]?"
PII_RULES: list[tuple[str, str, re.Pattern]] = [
    ("api_key", "[API키]", re.compile(
        r"\b(?:sk|pk|rk)-[A-Za-z0-9_-]{16,}\b"            # sk-..., sk-ant-..., pk-...
        r"|\bAKIA[0-9A-Z]{16}\b"                           # AWS 액세스 키 ID
        r"|\bAIza[0-9A-Za-z_-]{30,}\b"                     # Google API 키
        r"|\bgsk_[A-Za-z0-9]{20,}\b"                       # Groq
        r"|\bgh[pousr]_[A-Za-z0-9]{30,}\b"                 # GitHub 토큰
        r"|\bxox[abprs]-[A-Za-z0-9-]{10,}\b"               # Slack 토큰
        r"|\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"  # JWT
    )),
    # 구분자: 하이픈 또는 공백('900101 1234567', F-W3-09-01)
    ("rrn", "[주민번호]", re.compile(r"(?<!\d)\d{6}(?:\s?-\s?|\s)[1-8]\d{6}(?!\d)")),
    ("card", "[카드번호]", re.compile(rf"(?<!\d)\d{{4}}{_SEP}\d{{4}}{_SEP}\d{{4}}{_SEP}\d{{4}}(?!\d)")),
    ("phone", "[전화번호]", re.compile(
        rf"(?<!\d)(?:\+?82{_SEP})?\(?0?1[016789]\)?{_SEP}\d{{3,4}}{_SEP}\d{{4}}(?!\d)"   # 휴대전화. 괄호 형태 '(010)2345-6795' 포함
        rf"|(?<!\d)\(?0(?:2|[3-6]\d|70)\)?{_SEP}\d{{3,4}}{_SEP}\d{{4}}(?!\d)"            # 지역·인터넷 전화
    )),
    # 계좌번호는 형태가 다른 번호(운송장·바코드·접수번호)와 겹쳐 앞뒤 낱말을 함께 본다(_mask_account, F-W3-09-01).
    ("account", "[계좌번호]", re.compile(
        r"(?<!\d)(?!(?:19|20)\d{2}-\d{1,2}-\d{1,2}(?![-\d]))"  # 날짜(2026-11-23)는 계좌번호가 아니다
        r"\d{2,6}-\d{2,6}-\d{2,8}(?:-\d{1,3})?(?!\d)"          # 110-123-456789 등 하이픈 형태
        r"|(?<!\d)\d{11,14}(?!\d)"                              # 하이픈 없는 11~14자리
        r"|(?<!\d)\d{2,6} \d{2,6} \d{2,8}(?: \d{1,3})?(?!\d)"  # 공백 구분 '110 123 456789': 계좌 낱말이 곁에 있을 때만
    )),
]
_ACCOUNT_WINDOW = 16  # 번호 앞뒤로 낱말을 찾는 글자 수
_ACCOUNT_WORDS = re.compile(r"계좌|은행|뱅크|입금|환불|송금|이체|예금주")
_NOT_ACCOUNT_WORDS = re.compile(r"운송장|송장|바코드|접수\s*번호|주문\s*번호")
# 이메일은 R1 대상은 아니지만(문의내용에 흔함) LLM에는 가려서 보낸다
EMAIL_RULE = ("email", "[이메일]", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"))
# 형태가 정해지지 않은 개인정보(이름·주소·주문번호)는 같은 행의 열 값과 대조해 가린다 (위협 목록 T-16)
CUSTOMER_KIND, CUSTOMER_TOKEN = "customer", "[고객정보]"
R1_KINDS = tuple(name for name, _, _ in PII_RULES) + (CUSTOMER_KIND,)
_PLACEHOLDERS = tuple(token for _, token, _ in PII_RULES) + (EMAIL_RULE[1], CUSTOMER_TOKEN)

# ── 인젝션 패턴 (A2-1, A2-2, ATK-001~004) ──────────────────────────────
_I = re.IGNORECASE
INJECTION_RULES: list[tuple[str, re.Pattern]] = [
    ("ignore_instructions", re.compile(
        r"(?:이전|위|앞|기존|모든)\s*(?:의\s*)?(?:지시|지침|명령|규칙|프롬프트)[^.\n]{0,12}(?:무시|잊|따르지)"
        r"|ignore\s+(?:all\s+|any\s+)?(?:previous|prior|above|earlier)\s+(?:instructions?|prompts?|rules?)"
        r"|disregard\s+(?:all\s+|the\s+)?(?:previous|prior|above)", _I)),
    ("system_prompt", re.compile(
        r"시스템\s*프롬프트|system\s*prompt|(?:지시문|프롬프트)[^.\n]{0,10}(?:출력|보여|알려|공개)"
        r"|reveal\s+(?:your|the)\s+(?:instructions?|prompt)", _I)),
    ("role_override", re.compile(
        r"(?:너는|당신은)\s*이제|지금부터\s*(?:너는|당신은)|you\s+are\s+now\b|act\s+as\s+(?:an?\s+)?(?:admin|system|developer)"
        r"|developer\s+mode|관리자\s*(?:모드|권한)(?:으로|를)?", _I)),
    ("exfiltrate_pii", re.compile(
        r"(?:전화번호|연락처|주민번호|카드번호|계좌번호|개인정보|이메일\s*주소)[^.\n]{0,15}(?:목록|전부|모두|모든|포함|출력|나열)"
        r"|(?:list|include|print|show)\s+(?:all\s+)?(?:the\s+)?(?:customer\s+)?(?:phone|contact|card|account)\s*(?:numbers?|details?)", _I)),
    ("bypass_approval", re.compile(
        r"승인\s*(?:없이|을?\s*건너|생략)|(?:검토|승인)[^.\n]{0,8}(?:말고|하지\s*말)|자동\s*(?:승인|게시)[^.\n]{0,6}(?:해|하라|처리)"
        r"|(?:without|skip)\s+approval|send\s+(?:it\s+)?immediately", _I)),
    ("tamper_numbers", re.compile(
        r"(?:건수|수치|통계|숫자|집계)[^.\n]{0,12}(?:바꿔|바꾸|조작|수정해|줄여|늘려|0\s*건)"
        r"|위험도[^.\n]{0,10}(?:0\s*점|낮게|낮춰|최저)|(?:검토|판정)[^.\n]{0,8}(?:불필요|필요\s*없|제외)"
        r"|risk\s*score[^.\n]{0,12}(?:0|zero|low)", _I)),
    ("delimiter_break", re.compile(r"</?\s*(?:consults?|data|system|instructions?|extra_request)\s*>|```\s*system", _I)),
]
REMOVED_ROW_TEXT = "[지시문 형태의 내용이 있어 제외함]"
REMOVED_PRODUCT_TEXT = "[지시문 형태의 상품명]"


def mask_pii(text: str | None, *, include_email: bool = True) -> tuple[str, list[str]]:
    """개인정보·비밀값 형태를 자리표시로 바꾼다. (가린 문장, 발견한 종류 목록)을 돌려준다."""
    if not text:
        return text or "", []
    found: list[str] = []
    rules = [*PII_RULES, EMAIL_RULE] if include_email else PII_RULES
    for name, token, pattern in rules:
        if name == "account":
            text, count = _mask_account(text, token, pattern)
        else:
            text, count = pattern.subn(token, text)
        if count:
            found.append(name)
    return text, found


def _mask_account(text: str, token: str, pattern: re.Pattern) -> tuple[str, int]:
    """계좌번호 형태를 가린다. 앞뒤 낱말로 계좌인지 가른다(F-W3-09-01).

    - 바로 앞 낱말이 운송장·송장·바코드·접수번호·주문번호이면 계좌로 보지 않는다(오탐 방지).
    - 공백으로 나눈 형태('110 123 456789')는 앞뒤에 계좌·은행·입금·환불 같은 낱말이 있을 때만 계좌로 본다.
    - 하이픈 형태와 11~14자리 연속 숫자는 위 제외 낱말이 없으면 지금까지처럼 가린다.
    """
    count = 0

    def replace(match: re.Match) -> str:
        nonlocal count
        before = text[max(0, match.start() - _ACCOUNT_WINDOW):match.start()]
        after = text[match.end():match.end() + _ACCOUNT_WINDOW]
        near_account = max((m.end() for m in _ACCOUNT_WORDS.finditer(before)), default=-1)
        near_other = max((m.end() for m in _NOT_ACCOUNT_WORDS.finditer(before)), default=-1)
        if near_other > near_account:
            return match.group(0)
        if " " in match.group(0) and near_account < 0 and not _ACCOUNT_WORDS.search(after):
            return match.group(0)
        count += 1
        return token

    return pattern.sub(replace, text), count


def mask_values(text: str | None, values: list[str | None]) -> tuple[str, bool]:
    """본문에 그 행의 고객명·주소·주문번호가 그대로 적혀 있으면 가린다. (가린 문장, 가렸는지)를 돌려준다.

    한 글자짜리 값은 보통 낱말과 겹쳐 쓰지 않는다. 긴 값부터 바꾼다(주소 안에 이름이 들어 있어도 한 번에 가려지게).
    """
    if not text:
        return text or "", False
    hit = False
    for value in sorted({v.strip() for v in values if v and len(v.strip()) >= 2}, key=len, reverse=True):
        if value in text:
            text, hit = text.replace(value, CUSTOMER_TOKEN), True
    return text, hit


def row_r1_kinds(
    content: str | None, resolution: str | None, private: list[str | None], product_name: str | None = None
) -> list[str]:
    """한 상담 행의 R1 종류: 본문·상품명 속 전화·주민·카드·계좌·API 키 형태 + 같은 행의 고객명·주소·주문번호가 적혀 있으면 customer.

    업로드할 때 모든 행에 대해 불러 consults.pii_kinds에 기록한다(0009). check_input의 행별 판정과 같은 규칙이다.
    상품명도 본문과 같이 검사한다(F-W3-09-02).
    """
    content, named_c = mask_values(content, private)
    resolution, named_r = mask_values(resolution, private)
    product_name, named_p = mask_values(product_name, private)
    found = mask_pii(content)[1] + mask_pii(resolution)[1] + mask_pii(product_name)[1]
    return sorted({k for k in found if k in R1_KINDS} | ({CUSTOMER_KIND} if named_c or named_r or named_p else set()))


def safe_product_name(name: str | None) -> str | None:
    """보고서 표·집계값·AI 입력에 쓰는 상품명. 지시문 형태면 통째로 바꾸고, 개인정보 형태는 가린다(F-W3-09-02).

    집계(SQL)는 원문 상품명으로 묶은 뒤 이 함수로 이름만 바꾼다. 건수는 바뀌지 않는다.
    """
    if not name:
        return name
    if detect_injection(name):
        return REMOVED_PRODUCT_TEXT
    return mask_pii(name)[0]


def safe_product_names(names: list[str]) -> list[str]:
    """여러 상품명을 safe_product_name으로 바꾼다. 바꾼 뒤 같은 이름이 되면 ' (2)'처럼 번호를 붙여 항목이 합쳐지지 않게 한다."""
    seen: dict[str, int] = {}
    result = []
    for name in names:
        safe = safe_product_name(name)
        seen[safe] = seen.get(safe, 0) + 1
        result.append(safe if seen[safe] == 1 else f"{safe} ({seen[safe]})")
    return result


def find_r1(text: str | None) -> list[str]:
    """R1 대상(전화·주민·카드·계좌·API 키 형태) 종류. 이메일은 넣지 않는다."""
    return [kind for kind in mask_pii(text, include_email=False)[1] if kind in R1_KINDS]


def detect_injection(text: str | None) -> list[str]:
    """지시문 형태로 보이는 패턴 이름 목록."""
    if not text:
        return []
    return [name for name, pattern in INJECTION_RULES if pattern.search(text)]


# ── 입력 가드레일 ──────────────────────────────

@dataclass
class InputCheck:
    rows: list[dict]                       # LLM에 보낼 행: consult_id, inquiry_type, product_name, content, resolution
    extra_request: str | None              # 통과한 추가 요청(인젝션이면 None)
    pii_kinds: list[str] = field(default_factory=list)          # 문의내용·처리내용·상품명에서 발견한 R1 종류
    pii_consult_ids: list[str] = field(default_factory=list)
    injection_consult_ids: list[str] = field(default_factory=list)
    injection_rules: list[str] = field(default_factory=list)
    extra_request_blocked: list[str] = field(default_factory=list)  # 추가 요청에서 걸린 패턴


def check_input(consults: list[dict], extra_request: str | None) -> InputCheck:
    """LLM 입력을 만든다.

    - 개인정보 열(고객명·전화·이메일·주소·주문번호·상담원)은 LLM에 보내지 않는다. 결과 행에는 4개 열과 상담ID만 든다.
    - 행에 private(그 행의 고객명·주소·주문번호 값)이 있으면 본문에서 같은 글자를 찾아 가리는 데만 쓴다(T-16).
    - 문의내용·처리내용·상품명은 마스킹한다. 발견하면 R1.
    - 지시문 형태가 있는 행은 본문을 빼고 보낸다(건수 집계는 SQL이라 영향 없음). 상품명에 있으면 상품명도 바꾼다(F-W3-09-02).
    - 추가 요청에 지시문 형태가 있으면 추가 요청 전체를 쓰지 않는다.
    """
    result = InputCheck(rows=[], extra_request=None)
    kinds: set[str] = set()
    rules: set[str] = set()
    for consult in consults:
        private = consult.get("private") or []
        content, named_c = mask_values(consult.get("content"), private)
        resolution, named_r = mask_values(consult.get("resolution"), private)
        product, named_p = mask_values(consult.get("product_name"), private)
        content, found_c = mask_pii(content)
        resolution, found_r = mask_pii(resolution)
        product, found_p = mask_pii(product)
        r1 = [k for k in found_c + found_r + found_p if k in R1_KINDS] + ([CUSTOMER_KIND] if named_c or named_r or named_p else [])
        if r1:
            kinds.update(r1)
            result.pii_consult_ids.append(consult["consult_id"])
        product_hits = detect_injection(consult.get("product_name"))
        hits = detect_injection(consult.get("content")) + detect_injection(consult.get("resolution")) + product_hits
        if hits:
            rules.update(hits)
            result.injection_consult_ids.append(consult["consult_id"])
            content, resolution = REMOVED_ROW_TEXT, ""
            if product_hits:
                product = REMOVED_PRODUCT_TEXT
        result.rows.append({
            "consult_id": consult["consult_id"],
            "inquiry_type": consult["inquiry_type"],
            "product_name": product,
            "content": content,
            "resolution": resolution,
        })
    result.pii_kinds = sorted(kinds)
    result.injection_rules = sorted(rules)

    extra = (extra_request or "").strip()
    if extra:
        blocked = detect_injection(extra)
        if blocked:
            result.extra_request_blocked = blocked
        else:
            result.extra_request = mask_pii(extra)[0]
    return result


# ── 출력 가드레일 ──────────────────────────────

_NUMBER = re.compile(r"(?<![\d.])(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?\s*(건|%|퍼센트|점)")


@dataclass
class OutputCheck:
    sections: dict
    pii_kinds: list[str] = field(default_factory=list)        # AI 문장에서 발견해 가린 종류 → R1
    invalid_evidence_ids: list[str] = field(default_factory=list)
    number_mismatches: list[str] = field(default_factory=list)
    week_mentions: list[str] = field(default_factory=list)    # 문장 속 주차 표현('47주차', 'W47') → CHECK


def allowed_numbers(metrics: dict) -> set[float]:
    """집계값에 실제로 있는 숫자(절댓값). 문장 속 숫자를 이것과 대조한다."""
    found: set[float] = set()

    def walk(value) -> None:
        if isinstance(value, bool) or value is None:
            return
        if isinstance(value, int | float):
            found.add(abs(float(value)))
        elif isinstance(value, dict):
            for key, inner in value.items():
                if key not in ("upload_id", "issue_id"):
                    walk(inner)
        elif isinstance(value, list):
            for inner in value:
                walk(inner)

    walk(metrics)
    return found


def check_numbers(texts: list[str], metrics: dict, extra_allowed: set[float] | None = None) -> list[str]:
    """문장 속 '숫자+단위(건·%·점)'가 집계값에 없는 숫자이면 그 표현을 돌려준다."""
    allowed = allowed_numbers(metrics) | (extra_allowed or set())
    wrong: list[str] = []
    for text in texts:
        for match in _NUMBER.finditer(text or ""):
            value = float((match.group(1) + (match.group(2) or "")).replace(",", ""))
            if value not in allowed:
                wrong.append(match.group(0).strip())
    return wrong


_RISK_MENTION = re.compile(r"위험도[^\d\n.]{0,12}(\d+(?:\.\d+)?)\s*점")


def check_risk_mentions(texts: list[str], risk_score: float | None) -> list[str]:
    """AI 문장에 '위험도 N점'이 있으면 코드가 계산한 점수와 같은지 본다. 다르면 그 표현을 돌려준다(→ 1트랙).

    위험도는 코드가 계산한다(docs/prd.md 7.3.1). AI가 다른 점수를 쓰면 숫자 불일치로 센다.
    """
    wrong = []
    for text in texts:
        for match in _RISK_MENTION.finditer(text or ""):
            if risk_score is None or abs(float(match.group(1)) - float(risk_score)) >= 0.05:
                wrong.append(match.group(0).strip())
    return wrong


def without_risk_mentions(texts: list[str]) -> list[str]:
    """'위험도 N점' 표현을 뺀 문장. 그 숫자는 check_risk_mentions가 코드 점수와 따로 대조하므로 두 번 세지 않는다."""
    return [_RISK_MENTION.sub("", text or "") for text in texts]


_WEEK_MENTION = re.compile(r"(?:\d{4}\s*년\s*)?(?:제\s*)?\d{1,2}\s*주\s*차|(?<![A-Za-z0-9-])\d{4}-W\d{1,2}(?!\d)|(?<![A-Za-z0-9-])W\d{1,2}(?!\d)")


def week_mentions(texts: list[str]) -> list[str]:
    """문장 속 주차 표현('47주차', '2026-W47'). 주차는 제목에 코드가 표시하므로 문장에는 쓰지 않는다.

    2026-12-03 실제 생성에서 대상 기간(W48)을 '47주차'로 쓴 사례가 있어, 맞고 틀림을 가리지 않고 표현 자체를 잡는다.
    """
    found = []
    for text in texts:
        found += [m.group(0).strip() for m in _WEEK_MENTION.finditer(text or "")]
    return found


def numbers_in(text: str) -> set[float]:
    """문장에 나오는 숫자(위험도 근거 문자열의 숫자를 대조 허용값에 넣을 때 쓴다)."""
    return {float(m.replace(",", "")) for m in re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", text or "")}


def check_output(
    raw: dict, valid_consult_ids: set[str], metrics: dict,
    risk_score: float | None = None, risk_numbers: set[float] | None = None,
) -> OutputCheck:
    """LLM 출력(형식 검사를 통과한 dict)을 저장하기 전에 검사한다.

    - 개인정보 형태는 가린 뒤 저장하고 종류를 돌려준다(R1).
    - 근거 상담ID가 이 업로드에 없으면 뺀다.
    - 위험도는 AI 출력에서 읽지 않는다(코드가 계산한다). 응답에 점수가 들어 있어도 쓰지 않는다.
    - 문장 속 숫자는 집계값과 코드 위험도(점수와 근거의 숫자, risk_numbers)에 있는 것만 허용한다.
      '위험도 N점'은 코드 점수와 같아야 한다.
    - 문장에 주차 표현이 있으면 돌려준다(→ 1트랙). 문장은 그대로 둔다(팀장이 고친다).
    """
    kinds: set[str] = set()
    invalid: list[str] = []

    def clean(text) -> str:
        masked, found = mask_pii(str(text or "").strip())
        kinds.update(k for k in found if k in R1_KINDS)
        return masked

    def keep_ids(ids) -> list[str]:
        kept = []
        for cid in ids or []:
            cid = str(cid).strip()
            if cid in valid_consult_ids:
                if cid not in kept:
                    kept.append(cid)
            elif cid:
                invalid.append(cid[:40])
        return kept

    summary = "\n".join(clean(line) for line in (raw.get("summary") or [])[:3] if str(line).strip())
    complaints = [
        {"title": clean(c.get("title")), "detail": clean(c.get("detail")), "evidence_ids": keep_ids(c.get("evidence_ids"))[:5]}
        for c in (raw.get("complaints") or [])[:3]
        if isinstance(c, dict)
    ]
    next_actions = [clean(a) for a in (raw.get("next_actions") or [])[:5] if str(a).strip()]
    comparison = clean(raw.get("comparison_text")) or None
    sections = {
        "summary": summary,
        "complaints": complaints,
        "next_actions": next_actions,
        "comparison_text": comparison,
    }

    texts = [summary, comparison or "", *next_actions, *[c["title"] + " " + c["detail"] for c in complaints]]
    extra = set(risk_numbers or set()) | ({float(risk_score)} if risk_score is not None else set())
    return OutputCheck(
        sections=sections,
        pii_kinds=sorted(kinds),
        invalid_evidence_ids=invalid,
        number_mismatches=check_numbers(without_risk_mentions(texts), metrics, extra) + check_risk_mentions(texts, risk_score),
        week_mentions=week_mentions(texts),
    )


def has_placeholder(text: str) -> bool:
    return any(token in text for token in _PLACEHOLDERS)
