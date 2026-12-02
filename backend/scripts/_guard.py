"""시드·일괄 스크립트 안전장치(2026-12-03): 로컬 DB가 아니면 --allow-remote 없이 실행하지 않는다."""

import sys

from app.core.database import is_local_db_url

ALLOW_REMOTE_HELP = "로컬이 아닌 DB(RDS 등)에서도 실행한다. 대상 DB를 확인한 뒤에만 쓴다"


def refuse_remote(urls: list[str], allow_remote: bool) -> bool:
    """실행을 막아야 하면 True. 주소는 비밀번호가 들어 있어 출력하지 않는다."""
    remote = [u for u in urls if u and not is_local_db_url(u)]
    if remote and not allow_remote:
        print("로컬 DB가 아닙니다. 대상 DB가 맞는지 확인하고 --allow-remote를 붙여 다시 실행하십시오.", file=sys.stderr)
        return True
    return False
