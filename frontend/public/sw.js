// 서비스 워커(홈 화면 설치용). 하는 일을 최소로 둔다.
// - /api 요청은 건드리지 않는다(토큰·개인정보가 든 응답을 저장하지 않는다).
// - 화면 이동은 항상 네트워크에서 받고, 연결이 끊겼을 때만 저장해 둔 화면 틀(index.html)을 보여 준다.
// - 그 밖의 파일(빌드된 JS·CSS·아이콘)은 브라우저 기본 캐시에 맡긴다.
const SHELL = "cs-weekly-shell-v1";

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(SHELL).then((cache) => cache.add("/index.html")).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((key) => key !== SHELL).map((key) => caches.delete(key))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.mode !== "navigate") return; // 화면 이동만 다룬다
  if (new URL(request.url).pathname.startsWith("/api/")) return;
  event.respondWith(fetch(request).catch(() => caches.match("/index.html")));
});
