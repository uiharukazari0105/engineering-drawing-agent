/* 一次性清理旧的 Service Worker：
   历史版本曾注册过 SW 并缓存了旧静态资源，导致页面一直显示旧逻辑。
   这个文件会被作为新的 SW 安装并激活，随后立即注销自身并清空缓存。 */
self.addEventListener("install", () => {
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      const keys = await caches.keys();
      await Promise.all(keys.map((key) => caches.delete(key)));
      await self.registration.unregister();
      const clients = await self.clients.matchAll();
      await Promise.all(
        clients.map((client) => client.navigate(client.url)),
      );
    })(),
  );
});
