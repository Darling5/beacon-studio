const shell = "beacon-ui-3.1";
self.addEventListener("install", (e) =>
  e.waitUntil(
    (async () => {
      const cache = await caches.open(shell);
      const home = await fetch("/", { cache: "reload" });
      if (!home.ok) throw Error("No shell");
      const files = Array.from(
        (await home.clone().text()).matchAll(
          /(?:src|href)="(\/assets\/[^"]+)"/g,
        ),
        (m) => m[1],
      );
      if (!files.length) throw Error("Missing assets");
      await cache.addAll([...files, "/mark.svg", "/manifest.webmanifest"]);
      await cache.put("/", home);
      await self.skipWaiting();
    })(),
  ),
);
self.addEventListener("activate", (e) =>
  e.waitUntil(
    (async () => {
      for (const k of await caches.keys())
        if (k.startsWith("beacon-ui-") && k !== shell) await caches.delete(k);
      await self.clients.claim();
    })(),
  ),
);
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (
    e.request.method !== "GET" ||
    url.origin !== self.location.origin ||
    url.pathname.startsWith("/api/")
  )
    return;
  e.respondWith(
    fetch(e.request).catch(
      async () =>
        (await (await caches.open(shell)).match(e.request)) || Response.error(),
    ),
  );
});
