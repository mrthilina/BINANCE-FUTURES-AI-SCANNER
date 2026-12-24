const $=id=>document.getElementById(id);
const fmt=(v,d=8)=>{if(v===null||v===undefined||v==="")return "—";const n=Number(v);return Number.isFinite(n)?n.toLocaleString(undefined,{maximumFractionDigits:d}):String(v)};
const pct=v=>v===null||v===undefined?"—":(Number(v)>0?"+":"")+fmt(v,3)+"%";
function el(tag,cls,txt){const n=document.createElement(tag);if(cls)n.className=cls;if(txt!==undefined)n.textContent=String(txt);return n}
function row(label,value){const n=el("div","check-row");n.append(el("span","",label),el("b","",value??"—"));return n}
function section(title,sub){const box=el("section","analysis-block");box.append(el("h4","",title));if(sub)box.append(el("p","analysis-note",sub));return box}
function renderFallbackMarketChart(root){
 const panel=el("section","fallback-chart-panel");
 const head=el("div","fallback-chart-head");
 const copy=el("div");copy.append(el("p","eyebrow","LIVE MARKET CHART"),el("h3","","Live chart · no signal required"));
 const select=el("select","fallback-chart-select");select.setAttribute("aria-label","Choose live chart market");
 [["BTC","OKX:BTCUSDT.P"],["ETH","OKX:ETHUSDT.P"],["SOL","OKX:SOLUSDT.P"],["XRP","OKX:XRPUSDT.P"],["BNB","OKX:BNBUSDT.P"],["DOGE","OKX:DOGEUSDT.P"],["ADA","OKX:ADAUSDT.P"],["LINK","OKX:LINKUSDT.P"]].forEach(([name,symbol])=>{const option=el("option","",name+" / USDT");option.value=symbol;select.append(option)});
 head.append(copy,select);
 const frame=el("iframe","fallback-tradingview");frame.title="Live TradingView market chart";frame.loading="lazy";frame.referrerPolicy="no-referrer-when-downgrade";
 const update=()=>{const symbol=select.value||"OKX:BTCUSDT.P";frame.src="https://www.tradingview.com/widgetembed/?symbol="+encodeURIComponent(symbol)+"&interval=15&theme=dark&style=1&timezone=Etc%2FUTC&withdateranges=1&hide_side_toolbar=0&allow_symbol_change=1&save_image=0&hideideas=1&locale=en"};
 select.addEventListener("change",update);update();
 const note=el("p","fallback-chart-note","Live chart provided by TradingView. Scanner signals are separate and may be empty; this chart does not itself create a trade recommendation.");
 panel.append(head,frame,note);root.append(panel);
}
function renderSignal(d){
 const root=$("signalContent");root.replaceChildren();const list=Array.isArray(d.signals)?d.signals:[];
 if(!list.length){const empty=el("div","empty");empty.append(el("div","empty-icon","◎"),el("h3","",d.scan_status==="FAILED"?"Scan failed — no conclusion":"NO TRADE · Wait for a valid setup"));empty.append(el("p","",d.scan_status==="FAILED"?"The latest scan could not establish reliable market conditions. Do not interpret this as NO TRADE.":d.analysis_error_count>0?"Some markets could not be analysed. The scanner withheld a market-wide best pick because coverage was incomplete.":"No setup passed every required filter in the latest completed scan. No entry is recommended; the next scan will check again."));root.append(empty);renderFallbackMarketChart(root);return}
 const s=list[0],head=el("div","signal-head"),title=el("div");title.append(el("p","eyebrow","TOP QUALIFIED LIVE-MARKET SETUP"),el("h3","symbol",s.symbol||"Unknown symbol"));head.append(title,el("span","side "+(s.side==="SHORT"?"short":"long"),s.side||"—"));
 const levels=el("div","levels");[["ENTRY REFERENCE",s.entry_reference,""],["STOP LOSS",s.stop_loss,"stop"],["TAKE PROFIT 1",s.tp1,"target"],["TAKE PROFIT 2",s.tp2,"target"],["TAKE PROFIT 3",s.tp3,"target"]].forEach(([label,value,cls])=>{const c=el("div","level "+cls);c.append(el("small","",label),el("strong","",fmt(value)));levels.append(c)});
 const detail=el("div","signal-details");[["Signal score · not win probability",fmt(s.score_9,0)+" / 9"],["Risk / reward · TP1",s.risk_reward_tp1||"—"],["RSI · 15m",fmt(s.rsi_15m,2)],["Volume ratio · 15m",fmt(s.volume_ratio_15m,2)+"x"],["ATR · % of price",fmt(s.atr_percent,3)+"%"],["Funding rate",s.funding_rate==null?"—":pct(Number(s.funding_rate)*100)],["Open interest trend",s.oi_trend||"—"],["OI change",pct(s.oi_change_pct)],["24h quote volume",s.quote_volume_24h==null?"—":fmt(s.quote_volume_24h,0)+" USDT"]].forEach(x=>detail.append(row(x[0],x[1])));
 const body=el("div","signal-body"),left=el("div"),right=el("div","chart-wrap");left.append(levels,detail);
 if(s.chart_url){const link=el("a","chart-link");link.href=s.chart_url;link.target="_blank";link.rel="noopener";const img=el("img","chart");img.src=s.chart_url;img.alt="Annotated "+s.symbol+" "+s.side+" chart with entry, stop loss, take profit, EMA, RSI and MACD";img.loading="lazy";link.append(img,el("span","chart-open","Open full chart ↗"));right.append(link)}else right.append(el("div","chart-missing","Chart unavailable for this scan"));
 body.append(right,left);root.append(body);
 const analysis=el("div","deep-analysis");analysis.append(el("h3","","Full technical analysis"));
 const trends=section("Multi-timeframe trend","Only completed candles are used by the scanner.");const trendGrid=el("div","trend-grid");
 [["15 MIN",s.trend_15m],["1 HOUR",s.trend_1h],["4 HOURS",s.trend_4h]].forEach(([tf,v])=>{const tile=el("div","trend-tile");tile.append(el("small","",tf),el("b","trend-"+String(v||"neutral").toLowerCase(),v||"UNKNOWN"));trendGrid.append(tile)});trends.append(trendGrid);
 const ema=section("EMA 20 / EMA 50","Price and moving-average alignment used to classify trend.");const emaGrid=el("div","ema-grid");
 [["15m",s.ema20_15m,s.ema50_15m],["1h",s.ema20_1h,s.ema50_1h],["4h",s.ema20_4h,s.ema50_4h]].forEach(([tf,a,b])=>{const tile=el("div","ema-tile");tile.append(el("b","",tf),row("EMA 20",fmt(a)),row("EMA 50",fmt(b)));emaGrid.append(tile)});ema.append(emaGrid);
 const momentum=section("Momentum & participation","Indicator readings from the latest completed candles.");
 momentum.append(row("RSI 14 · 15m",fmt(s.rsi_15m,2)),row("RSI 14 · 1h",fmt(s.rsi_1h,2)),row("RSI 14 · 4h",fmt(s.rsi_4h,2)),row("MACD histogram · 15m",fmt(s.macd_histogram_15m)),row("MACD histogram · 1h",fmt(s.macd_histogram_1h)),row("MACD histogram · 4h",fmt(s.macd_histogram_4h)),row("Relative volume · 15m",fmt(s.volume_ratio_15m,2)+"x"),row("ATR · 15m",fmt(s.atr_percent,3)+"%"));
 const context=section("Market, positioning & news","Context checks are disclosed separately; headlines are keyword-filtered, not AI-verified.");
 context.append(row("BTC regime",s.btc_market_bias||d.btc_market_bias||"—"),row("Funding rate",s.funding_rate==null?"—":pct(Number(s.funding_rate)*100)),row("Open interest USD",fmt(s.open_interest_usd,0)),row("OI trend",s.oi_trend||"—"),row("OI change",pct(s.oi_change_pct)),row("News check",s.news_status||d.news_status||"UNKNOWN"),row("News headlines",s.news_headlines||"No matched headline"));
 analysis.append(trends,ema,momentum,context);root.append(analysis);
 root.append(el("p","reason","Why this setup qualified: "+(s.reasons||"No rationale supplied.")),el("p","muted tiny","Signal timestamp (UTC): "+(s.time_utc||d.scan_time_utc||"—")+" · Reference prices only; verify live order book and spread before any manual decision."));
}
let swRegistration=null;let firstScanSeen=false;let lastSignalKey="";
function alertEnabled(){try{return localStorage.getItem("okx-alerts-enabled")==="yes"}catch{return false}}
function setAlertStatus(message){const n=$("alertStatus");if(n)n.textContent=message}
function decodeVapidKey(base64String){
 const padding="=".repeat((4-base64String.length%4)%4);
 const base64=(base64String+padding).replace(/-/g,"+").replace(/_/g,"/");
 const raw=atob(base64);const output=new Uint8Array(raw.length);
 for(let i=0;i<raw.length;i++)output[i]=raw.charCodeAt(i);
 return output;
}
async function enableAlerts(){
 if(!("Notification" in window)||!("serviceWorker" in navigator)||!("PushManager" in window)){
  setAlertStatus("Background notifications are not supported by this browser. Use the installed Safari/Chrome app.");
  return;
 }
 const isAppleMobile=/iPhone|iPad|iPod/.test(navigator.userAgent);
 if(isAppleMobile&&!navigator.standalone){
  setAlertStatus("On iPhone, first use Safari → Share → Add to Home Screen. Open the installed app, then enable alerts here.");
  return;
 }
 try{
  const permission=await Notification.requestPermission();
  if(permission!=="granted"){setAlertStatus("Notifications were not allowed. Enable them in iPhone Settings and try again.");return}
  swRegistration=swRegistration||await navigator.serviceWorker.ready;
  const keyResponse=await fetch("/api/push/public-key",{cache:"no-store"});
  if(!keyResponse.ok)throw Error("Push service is not ready yet");
  const keyData=await keyResponse.json();
  if(!keyData.publicKey)throw Error("Push public key is missing");
  let subscription=await swRegistration.pushManager.getSubscription();
  if(!subscription){
   subscription=await swRegistration.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:decodeVapidKey(keyData.publicKey)});
  }
  const save=await fetch("/api/push/subscribe",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(subscription.toJSON())});
  if(!save.ok){const error=await save.json().catch(()=>({}));throw Error(error.error||"Could not register this device")}
  localStorage.setItem("okx-alerts-enabled","yes");
  $("enableAlerts").textContent="Background alerts ON";
  $("testAlerts").hidden=false;
  setAlertStatus("Background alerts are enabled on this device. New qualified signals can arrive even when the app is closed, if your phone allows notifications.");
 }catch(e){setAlertStatus("Could not enable background alerts: "+e.message)}
}
async function sendTestAlert(){
 try{
  swRegistration=swRegistration||await navigator.serviceWorker.ready;
  const subscription=await swRegistration.pushManager.getSubscription();
  if(!subscription){setAlertStatus("This device is not registered yet. Tap Enable alerts first.");return}
  const response=await fetch("/api/push/test",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(subscription.toJSON())});
  const result=await response.json().catch(()=>({}));
  if(!response.ok)throw Error(result.error||"Test notification failed");
  setAlertStatus("Test push sent by the server. Check your iPhone Notification Centre; delivery can take a few seconds.");
 }catch(e){setAlertStatus("Test notification failed: "+e.message)}
}
async function notifyNewSignal(s,key){
 if(!alertEnabled()||!("Notification" in window)||Notification.permission!=="granted")return;
 const title=(s.side||"NEW")+" · "+(s.symbol||"OKX signal");
 const body="Entry "+fmt(s.entry_reference)+" | SL "+fmt(s.stop_loss)+" | TP1 "+fmt(s.tp1)+" · Check full chart and risk before acting.";
 try{
  swRegistration=swRegistration||await navigator.serviceWorker.ready;
  await swRegistration.showNotification(title,{body,icon:"./icon.svg",badge:"./icon.svg",tag:"okx-"+key,renotify:false,data:{url:"./"}});
 }catch(e){try{new Notification(title,{body,icon:"./icon.svg",tag:"okx-"+key})}catch{}}
}
function checkForNewSignal(d){
 const s=Array.isArray(d.signals)?d.signals[0]:null;
 if(!d.scan_time_utc)return;
 const key=s?[s.symbol,s.side,s.stop_loss,s.tp1].join("|"):"";
 if(!firstScanSeen){firstScanSeen=true;lastSignalKey=key;return}
 if(s&&key!==lastSignalKey){lastSignalKey=key;notifyNewSignal(s,key)}
 else if(!s){lastSignalKey=""}
}
function renderScannedCoins(d){
 const body=$("scannedCoins");if(!body)return;
 const coins=Array.isArray(d.scanned_coins)?d.scanned_coins:[];
 const search=($("coinSearch")?.value||"").trim().toUpperCase();
 const sort=$("coinSort")?.value||"volume";
 const filtered=coins.filter(c=>String(c.symbol||"").toUpperCase().includes(search));
 filtered.sort((a,b)=>sort==="name"?String(a.symbol).localeCompare(String(b.symbol)):Number(b.quote_volume_24h||0)-Number(a.quote_volume_24h||0));
 $("scannedCount").textContent=coins.length+" MARKETS";
 $("scannedMeta").textContent=coins.length?("Completed scan · "+(d.scan_time_utc?new Date(d.scan_time_utc).toLocaleString():"time unavailable")+" · Showing "+filtered.length+" of "+coins.length):"This scan artifact does not contain a coin list. It will appear after the next scanner run.";
 body.replaceChildren();
 if(!filtered.length){const tr=el("tr");const td=el("td","live-placeholder",coins.length?"No matching coins.":"No scanned coin list published yet.");td.colSpan=3;tr.append(td);body.append(tr);return}
 filtered.forEach((coin,i)=>{const tr=el("tr");const name=String(coin.symbol||"").replace("-USDT-SWAP","");const first=el("td","scanned-coin");first.append(el("b","",String(i+1).padStart(2,"0")),el("span","",name));const vol=el("td","scanned-volume",fmt(coin.quote_volume_24h,0)+" USDT");const status=el("td");status.append(el("span","scanned-badge","ANALYSED"));tr.append(first,vol,status);body.append(tr)});
}
$("coinSearch")?.addEventListener("input",()=>{if(window.latestScanData)renderScannedCoins(window.latestScanData)});
$("coinSort")?.addEventListener("change",()=>{if(window.latestScanData)renderScannedCoins(window.latestScanData)});
function render(d){
 window.latestScanData=d;renderScannedCoins(d);
 checkForNewSignal(d);$("connection").textContent="Data loaded";$("statusDot").className="online";$("scanStatus").textContent=d.scan_status||"—";$("scanTime").textContent=d.scan_time_utc?new Date(d.scan_time_utc).toLocaleString()+" local":"Time unavailable";$("btcBias").textContent=d.btc_market_bias||"—";$("setups").textContent=fmt(d.candidate_count??0,0);$("coverage").textContent=fmt(d.symbols_scanned,0);$("scanTag").textContent=d.scan_status||"UNKNOWN";$("newsTag").textContent="NEWS "+(d.news_status||"UNKNOWN");$("refreshed").textContent="Last refreshed: "+new Date().toLocaleTimeString();renderSignal(d);
 const checks=$("checks");checks.replaceChildren(row("News headlines",d.news_status||"UNKNOWN"),row("BTC 1H / 4H regime",d.btc_market_bias||"—"),row("Eligible liquid markets",fmt(d.symbols_scanned,0)),row("Qualified candidates",fmt(d.candidate_count,0)),row("Symbol analysis errors",fmt(d.analysis_error_count,0)),row("Chart generation",d.signals?.[0]?.chart_status||(d.signals?.length?"UNKNOWN":"No signal chart")),row("Execution","Manual only · no orders sent"));
 const context=$("context");context.replaceChildren(row("Scan completeness",d.scan_status||"UNKNOWN"),row("Data timestamp (UTC)",d.scan_time_utc||"—"),row("News coverage",d.news_status==="AVAILABLE"?"Recent RSS headlines found; keyword risk filter only":"UNAVAILABLE — not treated as clear"),row("OI baseline","Compared with previous scheduled scan"),row("Signal policy","Strict filters; no forced trade"));
}
async function load(){try{const r=await fetch("./data/latest.json?ts="+Date.now(),{cache:"no-store"});if(!r.ok)throw Error("Latest scan data is not available");const d=await r.json();if(!d||typeof d!=="object"||!Array.isArray(d.signals))throw Error("Scan data format is invalid");render(d)}catch(e){$("connection").textContent="Waiting for scan artifact";$("statusDot").className="offline";$("scanStatus").textContent="NO DATA";$("scanTime").textContent=e.message}}
const alertButton=$("enableAlerts");
if(alertButton){
 if("Notification" in window&&Notification.permission==="granted"){
  navigator.serviceWorker.ready.then(r=>r.pushManager.getSubscription()).then(async sub=>{
   if(sub){
    const saved=await fetch("/api/push/subscribe",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(sub.toJSON())});
    if(!saved.ok)throw Error("Device registration could not be confirmed");
    alertButton.textContent="Background alerts ON";$("testAlerts").hidden=false;setAlertStatus("This device is registered for background push. Send a test notification to verify delivery.");
   }else{
    alertButton.textContent="Enable background alerts";setAlertStatus("Notification permission is already allowed. Tap to register this device for background push.");
   }
  }).catch(e=>setAlertStatus("Push registration check failed: "+e.message));
 }
 alertButton.addEventListener("click",enableAlerts);
 const testButton=$("testAlerts");if(testButton)testButton.addEventListener("click",sendTestAlert);
}
load();setInterval(load,60000);
if("serviceWorker"in navigator)navigator.serviceWorker.register("./sw.js").then(r=>{swRegistration=r}).catch(()=>{});


// Live public OKX ticker stream: real-time market data only, separate from the scheduled strategy scan.
const LIVE_MARKETS=["BTC-USDT-SWAP","ETH-USDT-SWAP","SOL-USDT-SWAP","XRP-USDT-SWAP","DOGE-USDT-SWAP","ADA-USDT-SWAP","BNB-USDT-SWAP","LINK-USDT-SWAP"];
const liveTickerState=new Map();
let marketSocket=null,marketReconnectTimer=null,marketPingTimer=null,marketReconnectDelay=1500;
function setStreamState(state,message){
 const badge=$("streamState"),status=$("streamStatus"),headline=$("streamHeadline"),subline=$("streamSubline");
 if(!badge)return;
 badge.className="live-state "+state.toLowerCase();
 badge.querySelector("b").textContent=state;
 status.textContent=state;
 if(message)headline.textContent=message;
 subline.textContent=state==="LIVE"?"Connected to OKX public WebSocket · live ticker updates":state==="RECONNECTING"?"Connection interrupted · retrying automatically":state==="OFFLINE"?"Live feed unavailable · check connection":"Opening public WebSocket · waiting for market data";
}
function renderLiveMarkets(){
 const body=$("liveMarkets");if(!body)return;
 const rows=LIVE_MARKETS.map(symbol=>{
  const t=liveTickerState.get(symbol);if(!t)return null;
  const last=Number(t.last),open=Number(t.open24h),change=open>0?(last-open)/open*100:null;
  const volume=Number(t.volCcy24h||0);
  const tr=el("tr","live-market-row");
  tr.append(el("td","live-symbol",symbol.replace("-USDT-SWAP","")));
  tr.append(el("td","live-price",fmt(last,last>=100?2:6)));
  tr.append(el("td",change===null?"live-change":("live-change "+(change>=0?"up":"down")),change===null?"—":pct(change)));
  tr.append(el("td","live-volume",volume?fmt(volume,0)+" USDT":"—"));
  return tr;
 }).filter(Boolean);
 body.replaceChildren();
 if(!rows.length){const tr=el("tr");tr.append(el("td","live-placeholder","Waiting for first live ticker update…"));tr.firstChild.colSpan=4;body.append(tr);return}
 rows.forEach(r=>body.append(r));
 $("streamCount").textContent=liveTickerState.size+" / "+LIVE_MARKETS.length;
}
function stopMarketTimers(){
 if(marketPingTimer){clearInterval(marketPingTimer);marketPingTimer=null}
 if(marketReconnectTimer){clearTimeout(marketReconnectTimer);marketReconnectTimer=null}
}
function connectLiveMarketStream(){
 stopMarketTimers();
 try{if(marketSocket)marketSocket.close()}catch{}
 setStreamState("CONNECTING","Connecting to OKX live market feed…");
 try{marketSocket=new WebSocket("wss://ws.okx.com:8443/ws/v5/public")}catch(e){scheduleMarketReconnect();return}
 marketSocket.onopen=()=>{
  marketReconnectDelay=1500;
  marketSocket.send(JSON.stringify({op:"subscribe",args:LIVE_MARKETS.map(instId=>({channel:"tickers",instId}))}));
  setStreamState("LIVE","Live market stream connected");
  marketPingTimer=setInterval(()=>{if(marketSocket&&marketSocket.readyState===WebSocket.OPEN)marketSocket.send("ping")},20000);
 };
 marketSocket.onmessage=event=>{
  if(event.data==="pong")return;
  try{
   const msg=JSON.parse(event.data);
   if(msg.event==="error"){setStreamState("OFFLINE","OKX stream error: "+(msg.msg||"subscription rejected"));return}
   if(Array.isArray(msg.data)){
    msg.data.forEach(t=>{if(t.instId&&LIVE_MARKETS.includes(t.instId))liveTickerState.set(t.instId,t)});
    renderLiveMarkets();
    const last=msg.data[msg.data.length-1];
    if(last&&last.ts){$("streamLastTick").textContent=new Date(Number(last.ts)).toLocaleTimeString();$("streamHeadline").textContent="Streaming live prices across "+liveTickerState.size+" markets"}
   }
  }catch(e){}
 };
 marketSocket.onerror=()=>setStreamState("RECONNECTING","Live stream connection issue · reconnecting");
 marketSocket.onclose=()=>{setStreamState("RECONNECTING","Live stream disconnected · reconnecting");scheduleMarketReconnect()};
}
function scheduleMarketReconnect(){
 stopMarketTimers();
 marketReconnectTimer=setTimeout(connectLiveMarketStream,marketReconnectDelay);
 marketReconnectDelay=Math.min(marketReconnectDelay*2,30000);
}
document.addEventListener("visibilitychange",()=>{if(!document.hidden&&(!marketSocket||marketSocket.readyState===WebSocket.CLOSED))connectLiveMarketStream()});
connectLiveMarketStream();

/* Mobile tab bar interactions */
(()=>{
 const bar=document.querySelector(".mobile-tabbar");if(!bar)return;
 const menu=document.getElementById("tabMenuSheet"),backdrop=document.getElementById("tabMenuBackdrop"),transition=document.getElementById("pageTransition");
 const menuButton=bar.querySelector('[data-tab="menu"]');
 const close=()=>{menu?.classList.remove("open");menu?.setAttribute("aria-hidden","true");backdrop.hidden=true;menuButton?.setAttribute("aria-expanded","false")};
 const open=()=>{menu?.classList.add("open");menu?.setAttribute("aria-hidden","false");backdrop.hidden=false;menuButton?.setAttribute("aria-expanded","true")};
 menuButton?.addEventListener("click",()=>menu.classList.contains("open")?close():open());
 document.getElementById("closeTabMenu")?.addEventListener("click",close);backdrop?.addEventListener("click",close);
 bar.querySelectorAll("a[data-tab]").forEach(link=>link.addEventListener("click",()=>{
  bar.querySelectorAll(".tab-item").forEach(x=>x.classList.remove("is-active"));link.classList.add("is-active");close();
  if(link.href.includes("#")){const target=document.querySelector(link.getAttribute("href"));if(target){target.scrollIntoView({behavior:"smooth",block:"start"});}}
 }));
 menu?.querySelectorAll("a").forEach(link=>link.addEventListener("click",()=>{close();if(transition){transition.classList.add("show");setTimeout(()=>transition.classList.remove("show"),700)}}));
 bar.querySelectorAll('a[href$=".html"]').forEach(link=>link.addEventListener("click",()=>{if(transition)transition.classList.add("show")}));
})();
