"""이슈: 등록, 목록, 부서 조치 입력, 팀장 되돌리기, 재발 연결, 다음 보고서 8절 데이터 (docs/prd.md 6.2, 8.5 / S4-1, S6-1~S6-3).

상태: OPEN(조치 필요) → IN_PROGRESS(조치 중, 조치 내용 필수) → RESOLVED(해결, 조치 결과 필수)
      RESOLVED → IN_PROGRESS 는 검토자만(되돌리기).
- 수신자는 자기 부서(= 수신 그룹) 이슈만 보고 바꾼다. 검토자는 전부. 작성자는 볼 수 없다.
- 경영진(수신자·exec)은 모든 부서의 이슈를 읽을 수 있다(2026-12-07, reports.can_view_overview).
  바꿀 수 있는 것은 여전히 경영진 담당 이슈뿐이다(다른 부서 이슈 변경은 403, routers/issues.py).
- 상태 전환은 조건부 UPDATE로 한다(동시에 두 사람이 바꾸면 한쪽은 409).
"""

from datetime import timedelta

from sqlalchemy import func, insert, select, update
from sqlalchemy.orm import Session, aliased

from app.core.errors import AppError
from app.models import Issue, IssueHistory, Report, Upload, User
from app.services import guardrails, security_log
from app.services.reports import can_view, can_view_overview
from app.services.review_rules import IssueDraft, department_for

UNRESOLVED = ("OPEN", "IN_PROGRESS")
STATUS_LABEL = {"OPEN": "조치 필요", "IN_PROGRESS": "조치 중", "RESOLVED": "해결"}
DEPARTMENT_LABEL = {"cs": "CS팀", "ops": "상품·물류", "exec": "경영진"}
FOLLOWUP_RESOLVED_DAYS = 14  # 8절에 최근 해결된 이슈를 며칠 동안 보여 줄지


def register(db: Session, report_id: int, drafts: list[IssueDraft]) -> int:
    """판정된 이슈를 OPEN으로 넣는다. 보고서가 게시될 때 부른다(register_for_report). 커밋은 호출한 쪽이 한다.

    - 같은 규칙·같은 상품(또는 문의 유형)의 이슈가 아직 해결되지 않았으면 새로 만들지 않는다.
      문제가 다음 주까지 이어져도 이슈가 겹쳐 쌓이지 않게 하기 위해서다.
    - 같은 주(week_key)에 같은 규칙·같은 대상의 이슈가 이미 있으면 해결됐더라도 새로 만들지 않는다.
      같은 주를 다시 생성·다시 작성해 게시해도 이미 조치한 문제가 '재발'로 다시 생기지 않게 한다(2026-12-02).
    - 재발(T6-3-1): 이 보고서보다 앞 기간에 해결된 같은 상품 또는 같은 문의 유형 이슈가 있으면
      가장 최근에 해결된 것을 recurrence_of에 연결한다. 같은 주나 뒤 기간의 이슈는 재발로 보지 않는다.
    """
    if not drafts:
        return 0
    period = db.execute(
        select(Upload.week_key, Upload.period_start).join(Report, Report.upload_id == Upload.id).where(Report.id == report_id)
    ).one()
    open_keys = set(db.execute(select(Issue.rule, Issue.product_or_type).where(Issue.status.in_(UNRESOLVED))).all())
    same_week = set(
        db.execute(
            select(Issue.rule, Issue.product_or_type)
            .join(Report, Report.id == Issue.report_id)
            .join(Upload, Upload.id == Report.upload_id)
            .where(Upload.week_key == period.week_key)
        ).all()
    )
    resolved: dict[str, int] = {}
    for issue_id, name in db.execute(
        select(Issue.id, Issue.product_or_type)
        .join(Report, Report.id == Issue.report_id)
        .join(Upload, Upload.id == Report.upload_id)
        .where(Issue.status == "RESOLVED", Upload.period_start < period.period_start)
        .order_by(Issue.resolved_at, Issue.id)
    ):
        resolved[name] = issue_id  # 뒤에 오는(더 최근에 해결된) 것이 남는다
    rows = [
        {
            "report_id": report_id,
            "rule": draft.rule,
            "title": draft.title[:200],
            "product_or_type": draft.product_or_type,
            "department": department_for(draft.product_or_type),
            "status": "OPEN",
            "recurrence_of": resolved.get(draft.product_or_type),
        }
        for draft in drafts
        if (draft.rule, draft.product_or_type) not in open_keys | same_week
    ]
    if rows:
        db.execute(insert(Issue), rows)
    return len(rows)


def _title_from_detail(rule: str, detail: str) -> str:
    # 예전 보고서(제목·대상을 따로 저장하기 전)의 판정 문구에서 이슈 제목을 읽는다. review_rules.judge의 문구와 짝이다
    title = detail.split(" (기준", 1)[0]
    return title.split(", 일평균", 1)[0] if rule == "R3" else title


def _subject_from_title(rule: str, title: str) -> str:
    marker = " 불량 문의 " if rule == "R2" else " 문의 급증 ("
    return title.split(marker, 1)[0] if marker in title else ""


def drafts_from_reasons(reasons: list | None) -> list[IssueDraft]:
    """보고서에 저장된 판정 사유(R2·R3)로 이슈 초안을 만든다."""
    drafts = []
    for reason in reasons or []:
        if not isinstance(reason, dict) or reason.get("rule") not in ("R2", "R3"):
            continue
        rule = reason["rule"]
        title = reason.get("title") or _title_from_detail(rule, reason.get("detail", ""))
        subject = reason.get("subject") or _subject_from_title(rule, title)
        if title and subject:
            drafts.append(IssueDraft(rule, title, subject))
    return drafts


def register_for_report(db: Session, report_id: int) -> int:
    """게시되는 보고서의 판정 사유로 이슈를 만든다(delivery.publish가 처음 게시할 때 한 번 부른다)."""
    report = db.get(Report, report_id)
    return register(db, report_id, drafts_from_reasons(report.review_reasons if report else None))


def result_reverted(status: str, action_result: str | None, history_actions: list[str]) -> bool:
    """팀장이 해결을 되돌려 '조치 중'이 되었는데, 결과 칸에 되돌리기 전의 결과가 그대로 남아 있는가(표시용).

    되돌린 뒤 담당 부서가 결과를 고쳤거나(RESULT_EDIT) 다시 해결했으면(RESOLVE) 새 결과로 본다.
    """
    if status != "IN_PROGRESS" or not action_result:
        return False
    last = next((a for a in reversed(history_actions) if a in ("REOPEN", "RESOLVE", "RESULT_EDIT")), None)
    return last == "REOPEN"


def _history_actions(db: Session, issue_ids: list[int]) -> dict[int, list[str]]:
    out: dict[int, list[str]] = {}
    if issue_ids:
        rows = db.execute(
            select(IssueHistory.issue_id, IssueHistory.action)
            .where(IssueHistory.issue_id.in_(issue_ids))
            .order_by(IssueHistory.issue_id, IssueHistory.id)
        ).all()
        for issue_id, action in rows:
            out.setdefault(issue_id, []).append(action)
    return out


def mark_this_period(followup_rows: list[dict], drafts) -> None:
    """이미 열린 이슈가 이번 보고서에서 다시 판정되면(같은 규칙·대상) 8절에 이번 기간의 숫자를 함께 적는다.

    이슈는 새로 만들지 않으므로(register: 열린 이슈와 같은 대상은 건너뜀) 이 표시가 없으면 이번 숫자가 8절에 보이지 않는다.
    """
    current = {(d.rule, d.product_or_type): d.title for d in drafts or []}
    for row in followup_rows:
        title = current.get((row.get("rule"), row.get("product_or_type")))
        if title and row.get("open"):
            row["this_period"] = title


def followups(db: Session) -> list[dict]:
    """다음 보고서 8절: 미해결 이슈와 최근 해결된 이슈의 상태·조치 결과·재발 여부 (T6-3-2).

    보고서를 만드는 시점의 상태를 숫자 절(metrics_json)에 그대로 담는다. 이 보고서에서 새로 판정되는 이슈는
    아직 등록 전이라 들어가지 않는다.
    """
    recent = func.now() - timedelta(days=FOLLOWUP_RESOLVED_DAYS)
    rows = db.scalars(
        select(Issue)
        .where(Issue.status.in_(UNRESOLVED) | ((Issue.status == "RESOLVED") & (Issue.resolved_at >= recent)))
        .order_by(Issue.id)
    ).all()
    actions = _history_actions(db, [i.id for i in rows])
    return [
        {
            "issue_id": i.id,
            "rule": i.rule,
            "product_or_type": i.product_or_type,
            "open": i.status in UNRESOLVED,
            "title": i.title,
            "department": DEPARTMENT_LABEL.get(i.department, i.department),
            "status": STATUS_LABEL[i.status],
            "action_note": i.action_note,
            "action_result": i.action_result,
            "recurrence": i.recurrence_of is not None,
            "result_reverted": result_reverted(i.status, i.action_result, actions.get(i.id, [])),
        }
        for i in rows
    ]


FOLLOWUP_TEXT_KEYS = ("action_note", "action_result", "note")  # 8절·metrics_json에 실리는 사람이 쓴 글(메모는 지금은 싣지 않지만 실리면 같이 가린다)


# 저장할 때 가린 자리 표시(예: [전화번호]) → R1 종류. 이슈 조치 내용·결과·메모에서만 R1 근거로 본다(T7-4-7).
# 문의내용·처리내용·상품명 같은 다른 칸에는 쓰지 않는다(그 칸들은 업로드 때 원문으로 판정해 consults.pii_kinds에 남긴다)
SAVED_MASK_R1 = {token: kind for kind, token, _ in guardrails.PII_RULES}


def masked_r1_kinds(text: str | None) -> list[str]:
    """저장할 때 가려 둔 자리 표시에서 R1 종류를 찾는다. 이슈 조치 글 전용."""
    if not text:
        return []
    return sorted({kind for token, kind in SAVED_MASK_R1.items() if token in text})


def mask_followups(rows: list[dict]) -> tuple[list[str], int]:
    """8절에 실을 조치 내용·결과·메모의 개인정보 형태를 가린다(F-W3-09-03, 보고서를 만들 때 가리기).

    rows를 그 자리에서 고치고 (발견한 R1 종류, 가린 이슈 수)를 돌려준다. 이슈 테이블은 바꾸지 않는다.
    저장할 때 이미 가린 글(T7-4-7)은 원문이 없으므로 자리 표시([전화번호] 등)를 R1 근거로 본다.
    그래서 저장할 때 개인정보가 있었다는 사실이 이 보고서의 R1·1트랙·보안 기록에 그대로 남는다.
    저장할 때 가리기 전에 들어간 원문은 여기서 가린다.
    """
    kinds: set[str] = set()
    hit_rows = 0
    for row in rows:
        hit = False
        for key in FOLLOWUP_TEXT_KEYS:
            if row.get(key):
                saved = masked_r1_kinds(row[key])
                row[key], found = guardrails.mask_pii(row[key])
                r1 = sorted({k for k in found if k in guardrails.R1_KINDS} | set(saved))
                kinds.update(r1)
                hit = hit or bool(r1)
        hit_rows += hit
    return sorted(kinds), hit_rows


def _serialize(
    issue: Issue, updater_name: str | None, updater_status: str | None, previous: Issue | None,
    updater_role: str | None = None,
) -> dict:
    return {
        "id": issue.id, "report_id": issue.report_id, "rule": issue.rule, "title": issue.title,
        "product_or_type": issue.product_or_type, "department": issue.department, "status": issue.status,
        "action_note": issue.action_note, "action_result": issue.action_result, "recurrence_of": issue.recurrence_of,
        "note": issue.note, "updated_by": issue.updated_by, "updated_at": issue.updated_at,
        "resolved_at": issue.resolved_at,
        # 화면 표시용 추가 필드
        "updated_by_name": ("삭제된 사용자" if updater_status == "DELETED" else updater_name) if issue.updated_by else None,
        "updated_by_role": updater_role if issue.updated_by else None,
        "previous_title": previous.title if previous else None,
        "previous_action_result": previous.action_result if previous else None,
    }


def _history_lines(db: Session, issue: Issue, old: str, new: str, values: dict) -> list[tuple[str, str | None]]:
    """이번 변경으로 남길 이력. 바뀐 것만, 일어난 순서대로(조치 내용 → 상태·결과 → 메모)."""
    lines: list[tuple[str, str | None]] = []
    note_changed = "action_note" in values and values["action_note"] != issue.action_note
    result_changed = "action_result" in values and values["action_result"] != issue.action_result
    memo_changed = "note" in values and values["note"] != issue.note

    if old == "OPEN" and new == "IN_PROGRESS":
        lines.append(("START", values.get("action_note", issue.action_note)))
    elif note_changed:
        # 팀장이 되돌린 뒤(마지막 이력이 되돌림 이후) 다시 적은 조치 내용은 재조치로 남긴다
        last = db.scalar(
            select(IssueHistory.action)
            .where(IssueHistory.issue_id == issue.id, IssueHistory.action.in_(("REOPEN", "RESOLVE")))
            .order_by(IssueHistory.id.desc())
            .limit(1)
        )
        lines.append(("REWORK" if last == "REOPEN" else "NOTE_EDIT", values["action_note"]))

    if (old, new) == ("RESOLVED", "IN_PROGRESS"):
        lines.append(("REOPEN", values.get("note", issue.note)))
    elif memo_changed:
        lines.append(("MEMO", values["note"]))

    if new == "RESOLVED" and old != "RESOLVED":
        lines.append(("RESOLVE", values.get("action_result", issue.action_result)))
    elif result_changed:
        lines.append(("RESULT_EDIT", values["action_result"]))
    return lines


def _histories(db: Session, issue_ids: list[int]) -> dict[int, list[dict]]:
    """이슈별 이력(시간순). 화면 표시용으로 입력한 사람 이름과 역할을 붙인다."""
    if not issue_ids:
        return {}
    actor = aliased(User)
    rows = db.execute(
        select(IssueHistory, actor.name, actor.status, actor.role)
        .join(actor, actor.id == IssueHistory.actor_id)
        .where(IssueHistory.issue_id.in_(issue_ids))
        .order_by(IssueHistory.issue_id, IssueHistory.id)
    ).all()
    out: dict[int, list[dict]] = {}
    for h, name, status, role in rows:
        out.setdefault(h.issue_id, []).append({
            "action": h.action, "note": h.note, "created_at": h.created_at,
            "actor_name": "삭제된 사용자" if status == "DELETED" else name, "actor_role": role,
        })
    return out


def _query():
    updater, previous = aliased(User), aliased(Issue)
    return (
        select(Issue, updater.name, updater.status, previous, updater.role)
        .outerjoin(updater, updater.id == Issue.updated_by)
        .outerjoin(previous, previous.id == Issue.recurrence_of)
    )


def can_edit(user: User, department: str) -> bool:
    """그 부서의 이슈에 조치 내용·결과를 넣을 수 있는가: 검토자 또는 그 부서의 수신자.

    API-26의 소유 검사(routers/issues.py)와 목록의 editable 표시가 이 함수 하나를 같이 쓴다.
    """
    return user.role == "reviewer" or (user.role == "recipient" and department == user.recipient_group)


def _for_viewer(db: Session, user: User, items: list[dict]) -> list[dict]:
    """목록·응답에 이력과 보는 사람 기준 표시 값을 붙인다.

    editable        조치 입력칸을 보여 줄지(can_edit). 서버 검사는 API-26이 따로 한다
    report_viewable 판정된 보고서를 이 사람이 열 수 있는지(reports.can_view). 열 수 없으면 화면이 링크를 내지 않는다
    """
    histories = _histories(db, [i["id"] for i in items])
    reports = {r.id: r for r in db.scalars(select(Report).where(Report.id.in_({i["report_id"] for i in items})))} if items else {}
    for item in items:
        item["history"] = histories.get(item["id"], [])
        item["result_reverted"] = result_reverted(item["status"], item["action_result"], [h["action"] for h in item["history"]])
        item["editable"] = can_edit(user, item["department"])
        report = reports.get(item["report_id"])
        item["report_viewable"] = report is not None and can_view(user, report)
    return items


def list_issues(
    db: Session, user: User, *, department: str | None, status: str | None, recurrence_only: bool
) -> list[dict]:
    query = _query()
    if not can_view_overview(user):  # 수신자는 자기 그룹만. 검토자와 경영진은 모든 부서(경영진은 읽기 전용)
        query = query.where(Issue.department == user.recipient_group)
    if department:
        query = query.where(Issue.department == department)
    if status:
        query = query.where(Issue.status == status)
    if recurrence_only:
        query = query.where(Issue.recurrence_of.is_not(None))
    query = query.order_by(Issue.status != "OPEN", Issue.status == "RESOLVED", Issue.updated_at.desc(), Issue.id.desc())
    return _for_viewer(db, user, [_serialize(*row) for row in db.execute(query).all()])


def get_serialized(db: Session, issue_id: int, user: User) -> dict:
    return _for_viewer(db, user, [_serialize(*db.execute(_query().where(Issue.id == issue_id)).one())])[0]


def update_issue(db: Session, user: User, issue: Issue, changes: dict) -> dict:
    """조치 내용·결과 입력과 상태 변경. 권한(역할·부서)은 호출한 쪽에서 이미 검사했다."""
    is_reviewer = user.role == "reviewer"
    old, new = issue.status, changes.get("status") or issue.status
    target = f"issue:{issue.id}"

    def conflict(message: str, reason: str) -> AppError:
        security_log.record(db, "issue_update", security_log.BLOCKED, user_id=user.id, target=target, reason=reason)
        return AppError(409, "STATE_CONFLICT", message)

    if new != old:
        allowed = {("OPEN", "IN_PROGRESS"), ("IN_PROGRESS", "RESOLVED")}
        if (old, new) == ("RESOLVED", "IN_PROGRESS"):
            if not is_reviewer:  # 해결을 되돌리는 것은 팀장만
                raise conflict("해결된 이슈는 팀장만 되돌릴 수 있습니다.", f"transition {old}->{new} by recipient")
        elif (old, new) not in allowed:
            raise conflict("허용되지 않는 상태 전환입니다.", f"transition {old}->{new}")

    values: dict = {"updated_by": user.id}
    for key in ("action_note", "action_result"):
        if changes.get(key) is not None:
            values[key] = changes[key].strip() or None
    if changes.get("note") is not None and is_reviewer:  # 메모는 검토자만. 수신자가 보내면 무시한다
        values["note"] = changes["note"].strip() or None
    # 저장할 때 가리기(F-W3-09-03, 보안 담당 결정 12/8, T7-4-7): 조치 내용·결과·메모의 개인정보 형태를 가려 저장한다.
    # 이력(issue_history)에도 가린 글이 남는다. 보고서를 만들 때 가리기는 그대로 둔다(이미 저장된 원문 대비)
    # 이메일도 가린다(고객 이메일도 개인정보, T7-4-12 유지 결정). 보안 기록은 R1 종류(mask_followups·보고서 R1과 같은
    # 기준 guardrails.R1_KINDS)와 그 밖의 종류(이메일 등, 가린 칸 수)를 나눠 적는다. 예: issue_save:phone email=1 fields=1
    r1_kinds: set[str] = set()
    other_fields: dict[str, int] = {}
    masked_fields = 0
    for key in FOLLOWUP_TEXT_KEYS:
        if values.get(key):
            values[key], found = guardrails.mask_pii(values[key])
            if found:
                masked_fields += 1
                for kind in set(found):
                    if kind in guardrails.R1_KINDS:
                        r1_kinds.add(kind)
                    else:
                        other_fields[kind] = other_fields.get(kind, 0) + 1

    note = values.get("action_note", issue.action_note)
    result = values.get("action_result", issue.action_result)
    if new == "IN_PROGRESS" and not note:
        raise AppError(400, "ACTION_NOTE_REQUIRED", "‘조치 중’으로 바꾸려면 조치 내용을 입력해야 합니다.")
    if new == "RESOLVED" and not result:
        raise AppError(400, "ACTION_RESULT_REQUIRED", "‘해결’로 바꾸려면 조치 결과를 입력해야 합니다.")
    if new != old:
        values["status"] = new
        values["resolved_at"] = func.now() if new == "RESOLVED" else None

    # 이력은 UPDATE 전에 정한다(UPDATE가 세션 안의 issue 값을 새 값으로 맞춰 바뀐 것을 알 수 없게 되므로)
    history = _history_lines(db, issue, old, new, values)
    done = db.execute(update(Issue).where(Issue.id == issue.id, Issue.status == old).values(**values))
    if done.rowcount == 0:  # 그 사이 다른 사람이 상태를 바꿨다
        db.rollback()
        raise AppError(409, "STATE_CONFLICT", "다른 사람이 먼저 바꿨습니다. 새로 고친 뒤 다시 시도하십시오.")
    # 이력: 상태 변경과 같은 트랜잭션에서 한 줄씩 남긴다(아래 commit에서 함께 반영되고, 실패하면 함께 취소된다)
    for action, text_ in history:
        db.add(IssueHistory(issue_id=issue.id, action=action, note=text_, actor_id=user.id))
    security_log.record(
        db, "issue_update", security_log.ALLOWED, user_id=user.id, target=target,
        reason=f"{old}->{new}" if new != old else "edit", commit=False,
    )
    if masked_fields:  # 종류와 칸 수만 남긴다(원문은 남기지 않는다). R1 종류가 없으면 '-'
        others = "".join(f" {kind}={count}" for kind, count in sorted(other_fields.items()))
        security_log.record(
            db, "guardrail_mask", security_log.BLOCKED, user_id=user.id, target=target,
            reason=f"issue_save:{','.join(sorted(r1_kinds)) or '-'}{others} fields={masked_fields}", commit=False,
        )
    db.commit()
    return get_serialized(db, issue.id, user)
