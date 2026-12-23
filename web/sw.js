const CACHE="okx-signal-desk-v8";const CORE=["./","./index.html","./styles.css","./app.js","./tools.html","./tools.js","./history.html","./history.js","./daily.html","./daily.js","./news.html","./news.js","./performance.html","./performance.js","./manifest.webmanifest","./icon.svg"];
self.addEventListener("install",e=>e.waitUntil(caches.open(CACHE).then(c=>c.addAll(CORE)).then(()=>self.skipWaiting())));
self.addEventListener("activate",e=>e.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(k=>k!==CACHE).map(k=>caches.delete(k)))).then(()=>self.clients.claim())));
self.addEventListener("push",e=>{
 let data={title:"OKX Signal Desk",body:"A new market update is available.",url:"./"};
 try{if(e.data)data={...data,...e.data.json()}}catch{}
 const options={body:data.body,icon:"./icon.svg",badge:"./icon.svg",tag:"okx-background-signal",renotify:true,data:{url:data.url||"./"}};
 if(data.image)options.image=data.image;
 e.waitUntil(self.registration.showNotification(data.title||"OKX Signal Desk",options));
});
self.addEventListener("notificationclick",e=>{
 e.notification.close();
 const target=e.notification.data?.url||"./";
 e.waitUntil(clients.matchAll({type:"window",includeUncontrolled:true}).then(list=>{
  for(const c of list){if("focus"in c){c.navigate(target);return c.focus()}}
  return clients.openWindow(target)
 }));
});
self.addEventListener("fetch",e=>{const u=new URL(e.request.url);if(u.pathname.endsWith("/data/latest.json")||e.request.method!=="GET")return;e.respondWith(fetch(e.request).then(r=>{if(r.ok&&u.origin===self.location.origin){const copy=r.clone();caches.open(CACHE).then(c=>c.put(e.request,copy))}return r}).catch(()=>caches.match(e.request).then(c=>c||Response.error())))});