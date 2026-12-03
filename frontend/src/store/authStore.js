import { create } from "zustand";

// 토큰·역할·그룹·계정 상태만 메모리에 둔다(브라우저 저장소에 넣지 않음).
// 상담 내용·보고서 본문은 저장하지 않는다. 새로고침하면 App.jsx가 HttpOnly 세션 쿠키로 로그인을 되살린다.
const empty = { token: null, userId: null, name: null, role: null, group: null, status: null, hasPassword: true };

export const useAuthStore = create((set) => ({
  ...empty,
  login: ({ access_token, user, has_password }) =>
    set({
      hasPassword: has_password !== false, // false면 Google로만 로그인하는 계정
      token: access_token,
      userId: user.id,
      name: user.name,
      role: user.role, // uploader | reviewer | recipient | null(승인 전)
      group: user.recipient_group, // cs | ops | exec (수신자만)
      status: user.status,
    }),
  logout: () => set({ ...empty }),
}));
