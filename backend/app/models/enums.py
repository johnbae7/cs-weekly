"""값 목록 (docs/prd.md 4·5·6장). CHECK 제약과 코드가 이 목록 하나를 같이 씁니다.

값을 바꾸면 Alembic 마이그레이션도 새로 만들어야 합니다(CHECK 제약이 바뀜).
"""

ROLES = ("uploader", "reviewer", "recipient")
RECIPIENT_GROUPS = ("cs", "ops", "exec")

USER_STATUSES = ("PENDING", "ACTIVE", "REJECTED", "DISABLED", "SUSPENDED", "DELETED")

REPORT_STATUSES = (
    "GENERATING",
    "GENERATION_FAILED",
    "PENDING_APPROVAL",
    "APPROVED",
    "AUTO_APPROVED",
    "REJECTED",
    "DELIVERED",
    "DELIVERY_FAILED",
)
REPORT_TRACKS = ("REVIEW", "AUTO")

ISSUE_STATUSES = ("OPEN", "IN_PROGRESS", "RESOLVED")
ISSUE_RULES = ("R2", "R3")
DEPARTMENTS = RECIPIENT_GROUPS  # 이슈 담당 부서 = 수신 그룹

DELIVERY_STATUSES = ("SENT", "FAILED")
SECURITY_RESULTS = ("allowed", "blocked")

FILE_TYPES = ("csv", "xlsx")

# consults 값 목록 (docs/prd.md 5.1, 업로드 파일 값 그대로)
CHANNELS = ("채팅", "전화", "게시판", "이메일")
INQUIRY_TYPES = ("배송", "교환·반품", "환불", "상품 문의", "결제", "기타")
CONSULT_STATUSES = ("완료", "처리중", "보류")

EXTRA_REQUEST_MAX = 200
DELIVERY_ERROR_MAX = 500


def in_check(column: str, values: tuple[str, ...]) -> str:
    """CHECK 제약 문자열: column IN ('a', 'b')."""
    quoted = ", ".join("'" + v.replace("'", "''") + "'" for v in values)
    return f"{column} IN ({quoted})"
