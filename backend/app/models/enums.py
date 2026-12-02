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
# 이슈 이력(issue_history.action). 상태 흐름 OPEN → IN_PROGRESS → RESOLVED(→ 팀장이 IN_PROGRESS로 되돌림)에 맞춘다
#   START        조치 시작: 조치 내용을 적어 조치 필요 → 조치 중           (note = 조치 내용)
#   NOTE_EDIT    조치 중에 조치 내용을 고침                               (note = 고친 조치 내용)
#   REWORK       팀장이 되돌린 뒤 담당 부서가 다시 적은 조치 내용(재조치)   (note = 재조치 내용)
#   RESOLVE      조치 결과를 적어 해결                                    (note = 조치 결과)
#   RESULT_EDIT  상태는 그대로 두고 조치 결과만 고침                        (note = 고친 조치 결과)
#   REOPEN       팀장이 해결을 조치 중으로 되돌림                          (note = 팀장 메모)
#   MEMO         팀장이 상태 변경 없이 메모만 남김                         (note = 팀장 메모)
ISSUE_HISTORY_ACTIONS = ("START", "NOTE_EDIT", "REWORK", "RESOLVE", "RESULT_EDIT", "REOPEN", "MEMO")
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
