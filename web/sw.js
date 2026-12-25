const CACHE="binance-unified-indicator-v14";
const CORE=["./","./index.html","./manifest.webmanifest","./icon.svg"];
self.addEventListener("install",e=>e.waitUntil(caches.open(CACHE).then(c=>c.addAll(CORE)).then(()=>self.skipWaiting())));
self.addEventListener("activate",e=>e.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(k=>k!==CACHE).map(k=>caches.delete(k)))).then(()=>self.clients.claim())));
self.addEventListener("push",e=>{
 let data={title:"Binance Futures Indicator",body:"A new market update is available.",url:"./"};
 try{if(e.data)data={...data,...e.data.json()}}catch{}
 const options={body:data.body,icon:"./icon.svg",badge:"./icon.svg",tag:"binance-market-signal",renotify:true,data:{url:data.url||"./"}};
 if(data.image)options.image=data.image;
 e.waitUntil(self.registration.showNotification(data.title||"Binance Futures Indicator",options));
});
self.addEventListener("notificationclick",e=>{
 e.notification.close();
 const target=e.notification.data?.url||"./";
 e.waitUntil(clients.matchAll({type:"window",includeUncontrolled:true}).then(list=>{
  for(const c of list){if("focus"in c){c.navigate(target);return c.focus()}}
  return clients.openWindow(target)
 }));
});
self.addEventListener("fetch",e=>{
 const req=e.request;
 const u=new URL(req.url);
 // Never intercept third-party APIs, WebSockets, or other cross-origin requests.
 if(req.method!=="GET"||u.origin!==self.location.origin)return;
 if(u.pathname.endsWith("/data/latest.json"))return;
 e.respondWith(fetch(req).then(r=>{
  if(r.ok){const copy=r.clone();caches.open(CACHE).then(c=>c.put(req,copy))}
  return r;
 }).catch(async()=>{
  const cached=await caches.match(req);
  if(cached)return cached;
  return new Response("Offline: this page is not cached.",{status:503,headers:{"Content-Type":"text/plain"}});
 }));
});
