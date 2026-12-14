/* #3965 the console's own service worker, served at /sw.js by the console site (the page registers it from the notifications button).
   Only what the owner console needs: a push (no body) shows one neutral Hebrew line; a tap opens or focuses /console. The game's sw.js is not used here (it has no route on this site). */
self.addEventListener('install', e => e.waitUntil(self.skipWaiting()));
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
self.addEventListener('push', e => e.waitUntil(self.registration.showNotification('יש עדכון בקונסולה', { body: 'פתח את הקונסולה לפרטים', tag: 'oren-console', renotify: true, dir: 'rtl', lang: 'he', data: { url: '/console' } })));
self.addEventListener('notificationclick', e => {
  e.notification.close();
  const url = (e.notification.data || {}).url || '/console';
  e.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(ws => {
    const w = ws.find(x => new URL(x.url).pathname === url);
    return w && w.focus ? w.focus() : self.clients.openWindow(url);
  }));
});
