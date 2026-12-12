// Only for the red card notification: Android Chrome refuses `new Notification` from a page. No caching here.
self.addEventListener('notificationclick', (e) => {
  e.notification.close()
  e.waitUntil(self.clients.matchAll({ type: 'window' }).then((open) => (open[0] ? open[0].focus() : self.clients.openWindow('./#red-card'))))
})
