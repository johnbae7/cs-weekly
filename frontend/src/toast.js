// 저장·처리 결과를 알리는 짧은 알림(2026-12-03). 화면마다 달랐던 '됐는지 알 수 없는' 동작을 한 가지로 맞춘다.
// - api(path, { done: "저장했습니다." })처럼 부르면 성공했을 때 이 알림이 뜬다(api/client.js).
// - 실패는 지금처럼 그 자리의 빨간 안내로 보여 준다(무엇을 고쳐야 하는지 입력칸 옆에 있어야 해서).
// 여기에는 화면 요소가 없다(시험에서도 불러올 수 있게). 그리는 쪽은 components/Toaster.jsx
const listeners = new Set();
let seq = 0;

export function toast(message, tone = "ok") {
  if (!message) return;
  seq += 1;
  const item = { id: seq, message, tone };
  listeners.forEach((fn) => fn(item));
}

export function onToast(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}
