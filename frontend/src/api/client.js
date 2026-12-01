import { useAuthStore } from "../store/authStore.js";

// 항상 상대 경로 /api 로 호출 (개발: Vite 프록시, 배포: Ingress). 접두사는 이 파일 한 곳에만 둔다.
const API_PREFIX = "/api";

// 로그인 뒤 돌아갈 주소는 앱 안의 경로만 허용한다(외부 주소로 보내는 링크 차단).
export function safeNext(value) {
  if (typeof value !== "string" || !value.startsWith("/") || value.startsWith("//") || value.includes("\\")) {
    return "/";
  }
  return ["/login", "/signup", "/oauth"].some((p) => value.startsWith(p)) ? "/" : value;
}

export function loginPath(next) {
  const target = safeNext(next);
  return target === "/" ? "/login" : `/login?next=${encodeURIComponent(target)}`;
}

// 오류 응답 형식: {code, message} (잠정, 협의 3). 형식이 바뀌면 여기만 고친다.
export async function api(path, { method = "GET", body, headers = {}, redirectOn401 = true } = {}) {
  const { token, logout } = useAuthStore.getState();
  const isForm = body instanceof FormData;

  let res;
  try {
    res = await fetch(`${API_PREFIX}${path}`, {
      method,
      headers: {
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...(body && !isForm ? { "Content-Type": "application/json" } : {}),
        ...headers,
      },
      body: body ? (isForm ? body : JSON.stringify(body)) : undefined,
    });
  } catch {
    // 서버에 닿지 못했다(네트워크 끊김, 서버 중지)
    const err = new Error("서버에 연결할 수 없습니다. 네트워크를 확인한 뒤 다시 시도하십시오.");
    err.status = 0;
    throw err;
  }

  // 본문이 없는 응답(204: 로그아웃, 비밀번호 재설정, 목록에서 지우기)도 JSON 머리글을 달고 올 수 있다.
  // 글자로 읽은 뒤 내용이 있을 때만 JSON으로 해석한다
  let data = null;
  if (res.status !== 204 && res.headers.get("content-type")?.includes("application/json")) {
    const raw = await res.text();
    if (raw) {
      try {
        data = JSON.parse(raw);
      } catch {
        data = null;
      }
    }
  }

  if (res.status === 401 && redirectOn401) {
    // 토큰 만료, 중지·삭제된 계정: 로그인 정보를 지우고 로그인 화면으로
    logout();
    window.location.assign(loginPath(window.location.pathname + window.location.search));
    throw new Error("로그인이 필요합니다.");
  }
  if (!res.ok) {
    // 400 입력 오류, 403 권한 없음, 409 상태 오류 등은 화면에서 메시지로 표시
    const fallback =
      res.status === 413 ? "파일이 너무 큽니다." :
      res.status >= 500 ? "서버에서 오류가 발생했습니다. 잠시 뒤 다시 시도하십시오." :
      `요청에 실패했습니다. (${res.status})`;
    const err = new Error(data?.message ?? fallback);
    err.status = res.status;
    err.code = data?.code;
    err.errors = data?.errors;
    err.truncated = data?.truncated;
    throw err;
  }
  return data;
}
