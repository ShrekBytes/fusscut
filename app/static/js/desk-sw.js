/* Shows desktop notifications for app.js and opens what a clicked one is about. A worker, so a click still works
   after the page that showed it has gone to another. It does nothing else: no push, no caching, no requests held. */
addEventListener('install', () => skipWaiting());
addEventListener('notificationclick', ev => { ev.notification.close();
  ev.waitUntil(clients.openWindow(ev.notification.data.url)) });
