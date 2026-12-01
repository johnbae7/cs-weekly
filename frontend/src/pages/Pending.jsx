// 열람 승인 전·거절·비활성 계정에 보여 주는 안내. 이 계정이 쓸 수 있는 기능은 탈퇴(상단 메뉴)뿐이다.
import { useNavigate } from "react-router-dom";
import { useAuthStore } from "../store/authStore.js";

const MESSAGES = {
  PENDING: ["열람 승인 대기", "팀장이 열람을 승인하면 보고서를 볼 수 있습니다. 승인된 뒤 다시 로그인하십시오."],
  REJECTED: ["열람 승인 거절", "열람 승인이 거절되었습니다. 팀장에게 문의하십시오."],
  DISABLED: ["열람 비활성", "이 계정은 열람이 비활성화되었습니다. 팀장에게 문의하십시오."],
};

export default function Pending() {
  const { status, logout } = useAuthStore();
  const navigate = useNavigate();
  const [title, body] = MESSAGES[status] ?? MESSAGES.PENDING;
  return (
    <section className="card state-card">
      <span className="state-icon" aria-hidden="true">!</span>
      <h1>{title}</h1>
      <p className="muted">{body}</p>
      <button
        type="button"
        className="btn btn-primary"
        onClick={() => {
          navigate("/login", { replace: true });
          logout();
        }}
      >
        다시 로그인
      </button>
    </section>
  );
}
