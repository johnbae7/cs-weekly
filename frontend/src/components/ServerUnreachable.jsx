// 새로고침했는데 서버에 닿지 못했을 때의 안내(2026-12-07). 로그인이 풀린 것이 아니므로 로그인 화면으로 보내지 않는다.
// 주소는 그대로 두고, 자동으로(간격을 늘려 가며) 또는 버튼으로 다시 시도한다. 연결되면 보던 화면이 열린다.
// [로그인 화면으로]는 막다른 화면이 되지 않게 둔 나가는 길이다
export default function ServerUnreachable({ busy, onRetry, onLogin }) {
  return (
    <div className="empty unreachable" role="alert">
      <strong>서버에 연결할 수 없습니다</strong>
      <p>잠시 뒤 자동으로 다시 연결합니다. 연결되면 보던 화면으로 돌아갑니다.</p>
      <div className="unreachable-actions">
        <button type="button" className="btn btn-primary" onClick={onRetry} disabled={busy}>
          {busy ? "연결하는 중…" : "지금 다시 시도"}
        </button>
        <button type="button" className="btn btn-ghost" onClick={onLogin}>
          로그인 화면으로
        </button>
      </div>
    </div>
  );
}
