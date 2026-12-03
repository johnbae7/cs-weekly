import Brand from "./Brand.jsx";

// 로그인·회원가입 공통 틀. PC는 왼쪽에 서비스 소개, 휴대폰은 폼만.
export default function AuthShell({ children }) {
  return (
    <div className="auth">
      <aside className="auth-side">
        <Brand />
        <div>
          <h2>CS 현황을<br />한 장의 보고서로</h2>
          <p>상담기록을 등재하면 숫자는 서버가 집계하고<br />요약은 AI가 작성합니다.</p>
          <ul className="auth-points">
            <li>검토 필요한 보고서는 팀장 승인 후 게시</li>
            <li>판정된 이슈는 담당 부서가 조치 내용 입력</li>
            <li>열람 확인</li>
          </ul>
        </div>
        <small>존배몰 CS팀</small>
      </aside>
      <main className="auth-main">
        <div className="auth-form">
          <Brand className="auth-brand-mobile" />
          {children}
        </div>
      </main>
    </div>
  );
}
