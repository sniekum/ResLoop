// The phone's service worker: shows Sloop's notifications and opens the app when you tap one.
// No caching: the page always comes from your Mac, so it's never out of date.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
self.addEventListener("push", (e) => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (err) { d = {body: e.data ? e.data.text() : ""}; }
  e.waitUntil(self.registration.showNotification(d.title || "Sloop",
    {body: d.body || "", icon: "/web/icon-192.png", badge: "/web/icon-192.png", data: {url: d.url || "/"}}));
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const url = (e.notification.data && e.notification.data.url) || "/";
  e.waitUntil(self.clients.matchAll({type: "window", includeUncontrolled: true}).then((cs) => {
    for (const c of cs) { c.postMessage({open: url}); return c.focus(); }
    return self.clients.openWindow(url);
  }));
});
