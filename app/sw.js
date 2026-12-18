/* Service worker: the app itself is cached so it opens in the shop without signal; price files are cached per day. */
const SHELL = 'shell-v1', DATA = 'data';
const CORE = ['./', 'index.html', 'manifest.webmanifest', 'vendor/zxing.min.js', 'icon-192.png', 'icon-512.png'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(SHELL).then(c => c.addAll(CORE)).then(() => self.skipWaiting()));
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== SHELL && k !== DATA).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});
// the app says which day's price files to keep once they have loaded: other days are deleted and any of
// that day's files still missing (fetched before this worker took over, on the first visit) are stored
self.addEventListener('message', e => {
  const v = e.data && e.data.keep;
  if (!v) return;
  e.waitUntil(caches.open(DATA).then(async c => {
    for (const r of await c.keys()) if (new URL(r.url).searchParams.get('v') !== v) await c.delete(r);
    for (const f of ['brands.json', 'base.csv', 'tail.csv']) {
      const u = new URL('data/' + f + '?v=' + encodeURIComponent(v), self.registration.scope).href;
      if (await c.match(u)) continue;
      try { const r = await fetch(u); if (r.ok) await c.put(u, r); } catch (err) {}
    }
  }));
});
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin) return;
  if (u.pathname.endsWith('/data/meta.json')) return; // always from the network: it names the day; offline the app has its own copy
  if (u.pathname.includes('/data/') && u.searchParams.has('v')) { e.respondWith(cacheFirst(e.request)); return; }
  e.respondWith(netFirst(e.request));
});
async function cacheFirst(req) {
  const c = await caches.open(DATA);
  const hit = await c.match(req);
  if (hit) return hit;
  const r = await fetch(req);
  if (r.ok) c.put(req, r.clone());
  return r;
}
async function netFirst(req) {
  const c = await caches.open(SHELL);
  try {
    const r = await Promise.race([fetch(req), new Promise((_, rej) => setTimeout(() => rej(new Error('timeout')), 3000))]);
    if (r.ok) c.put(req, r.clone());
    return r;
  } catch (e) {
    return (await c.match(req, { ignoreSearch: true })) || (req.mode === 'navigate' ? c.match('index.html') : Response.error());
  }
}
