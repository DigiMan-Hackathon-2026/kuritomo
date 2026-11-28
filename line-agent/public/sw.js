// Retire the old web app's service worker on browsers that still have it installed.
self.addEventListener("install", (event) => event.waitUntil(self.skipWaiting()));
self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(keys.filter((key) => /^(digiman|yeogiseoul)-shell-/.test(key)).map((key) => caches.delete(key)));
    await self.registration.unregister();
  })());
});
