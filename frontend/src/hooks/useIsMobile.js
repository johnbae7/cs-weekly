// 휴대폰 폭인지 판단한다(2026-12-02 팀장 지시: 열람 화면 /view는 휴대폰 전용, PC(웹)는 이전 화면 그대로).
// 기준은 styles.css의 휴대폰 배치(사이드바가 [메뉴] 버튼으로 바뀌는 폭)와 같은 760px.
// 화면 정리일 뿐 보안 장치가 아니다. 권한 검사는 서버가 한다.
import { useSyncExternalStore } from "react";

export const MOBILE_QUERY = "(max-width: 760px)";

export function isMobileViewport() {
  return typeof window !== "undefined" && window.matchMedia(MOBILE_QUERY).matches;
}

function subscribe(onChange) {
  const mq = window.matchMedia(MOBILE_QUERY);
  mq.addEventListener("change", onChange);
  return () => mq.removeEventListener("change", onChange);
}

export function useIsMobile() {
  return useSyncExternalStore(subscribe, isMobileViewport, () => false);
}
