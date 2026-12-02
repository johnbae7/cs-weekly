"""SQLAlchemy 모델 (테이블 9개, docs/prd.md 5장). 테이블은 Alembic 마이그레이션으로만 만든다.
DB(Amazon RDS)는 백엔드만 접속. 퍼블릭 접근 끔·보안 그룹으로 외부 접속 차단 (A1-3).
"""

from app.models.base import Base
from app.models.consult import Consult
from app.models.delivery import Delivery
from app.models.issue import Issue
from app.models.issue_history import IssueHistory
from app.models.recipient import Recipient
from app.models.report import Report
from app.models.report_read import ReportRead
from app.models.security_event import SecurityEvent
from app.models.upload import Upload
from app.models.user import User

__all__ = [
    "Base",
    "Consult",
    "Delivery",
    "Issue",
    "IssueHistory",
    "Recipient",
    "Report",
    "ReportRead",
    "SecurityEvent",
    "Upload",
    "User",
]
