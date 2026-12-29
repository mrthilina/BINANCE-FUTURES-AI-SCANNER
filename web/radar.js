(()=>{"use strict";
const $=id=>document.getElementById(id);
const API="https://fapi.binance.com/fapi/v1";
const fmt=(n,d=6)=>Number(n).toLocaleString(undefined,{maximumFractionDigits:d});
const pct=n=>(Number(n)>0?"+":"")+Number(n).toFixed(2)+"%";
let markets=[],filter="all",busy=false,lastUpdated=0;
const setStatus=(text,online)=>{$("radarStatus").textContent=text;$("radarDot").className=online?"online":"offline"};
async function getJSON(url){
 const response=await fetch(url,{cache:"no-store"});
 if(!response.ok){if(response.status===451)throw new Error("Binance Futures API denied access from this network/region (HTTP 451). No proxy or VPN fallback is used.");throw new Error("Binance Futures HTTP "+response.status)}
 return response.json();
}
async function inspectTicker(t){
 try{
  const raw=await getJSON(API+"/klines?symbol="+encodeURIComponent(t.symbol)+"&interval=15m&limit=35");
  const now=Date.now(),complete=raw.filter(c=>Number(c[6])<now);
  if(complete.length<22)return null;
  const latest=complete.at(-1),prior=complete.slice(-21,-1);
  const high=Math.max(...prior.map(c=>Number(c[2]))),low=Math.min(...prior.map(c=>Number(c[3])));
  const average=prior.reduce((sum,c)=>sum+Number(c[7]||0),0)/prior.length;
  const volume=Number(latest[7]||0),ratio=average>0?volume/average:0,close=Number(latest[4]);
  const breakout=close>high?"BREAKOUT":close<low?"BREAKDOWN":"";
  const change=Number(t.priceChangePercent);
  const spike=ratio>=1.8,mover=Math.abs(change)>=3;
  const score=(breakout?3:0)+(spike?2:0)+(mover?1:0);
  return {symbol:t.symbol,price:Number(t.lastPrice),change,volume24:Number(t.quoteVolume||0),ratio,breakout,spike,mover,score,close,high,low};
 }catch{return null}
}
function statusLabel(m){const tags=[];if(m.breakout)tags.push(m.breakout);if(m.spike)tags.push("VOL "+m.ratio.toFixed(1)+"×");if(m.mover)tags.push("24H MOVE");return tags.length?tags.join(" · "):"NORMAL"}
function render(){
 const shown=markets.filter(m=>filter==="all"||(filter==="breakout"&&m.breakout)||(filter==="volume"&&m.spike)||(filter==="movers"&&m.mover)).sort((a,b)=>b.score-a.score||b.volume24-a.volume24);
 $("radarCount").textContent=shown.length+" RESULTS";
 const body=$("radarRows");body.replaceChildren();
 if(!shown.length){const tr=document.createElement("tr"),td=document.createElement("td");td.colSpan=5;td.className="live-placeholder";td.textContent="No markets match this filter right now. That is normal.";tr.append(td);body.append(tr)}
 shown.forEach(m=>{const tr=document.createElement("tr"),coin=document.createElement("td");coin.innerHTML="<b>"+m.symbol.replace(/USDT$/,"")+"</b><small>BINANCE USDT PERP</small>";const price=document.createElement("td");price.textContent=fmt(m.price);const change=document.createElement("td");change.className=m.change>=0?"positive":"negative";change.textContent=pct(m.change);const vol=document.createElement("td");vol.textContent=fmt(m.volume24,0)+" USDT";const status=document.createElement("td");status.textContent=statusLabel(m);status.className=m.breakout==="BREAKOUT"?"positive":m.breakout==="BREAKDOWN"?"negative":m.spike?"watch":"muted";tr.append(coin,price,change,vol,status);tr.tabIndex=0;tr.setAttribute("role","link");tr.setAttribute("aria-label","Open "+m.symbol+" market analysis");tr.addEventListener("click",()=>{location.href="./analysis.html?symbol="+encodeURIComponent(m.symbol)});tr.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();location.href="./analysis.html?symbol="+encodeURIComponent(m.symbol)}});body.append(tr)});
 const cards=$("radarCards");cards.replaceChildren();
 shown.forEach(m=>{const card=document.createElement("article");card.className="radar-card";const head=document.createElement("div");head.className="radar-card-head";const name=document.createElement("b");name.textContent=m.symbol.replace(/USDT$/,"")+" / USDT";const ch=document.createElement("strong");ch.className=m.change>=0?"positive":"negative";ch.textContent=pct(m.change);head.append(name,ch);const detail=document.createElement("p");detail.textContent="Price "+fmt(m.price)+" · 15m relative quote volume "+m.ratio.toFixed(2)+"×";const badge=document.createElement("span");badge.className="radar-badge";badge.textContent=statusLabel(m);const link=document.createElement("a");link.href="./analysis.html?symbol="+encodeURIComponent(m.symbol);link.textContent="Open full chart & analysis →";link.className="radar-analysis-link";card.append(head,detail,badge,link);cards.append(card)});
 $("radarChecked").textContent=markets.length;$("radarBreakouts").textContent=markets.filter(m=>m.breakout).length;$("radarSpikes").textContent=markets.filter(m=>m.spike).length;$("radarMovers").textContent=markets.filter(m=>m.mover).length;
}
async function refresh(){
 if(busy)return;busy=true;$("radarRefresh").disabled=true;$("radarRefresh").textContent="Scanning…";setStatus("Updating",false);
 try{
  const [exchange,tickers]=await Promise.all([getJSON(API+"/exchangeInfo"),getJSON(API+"/ticker/24hr")]);
  const active=new Set(exchange.symbols.filter(s=>s.status==="TRADING"&&s.contractType==="PERPETUAL"&&s.quoteAsset==="USDT").map(s=>s.symbol));
  const liquid=tickers.filter(t=>active.has(t.symbol)&&Number(t.lastPrice)>0&&Number(t.quoteVolume)>=10000000).sort((a,b)=>Number(b.quoteVolume)-Number(a.quoteVolume)).slice(0,24);
  const results=await Promise.all(liquid.map(inspectTicker));
  markets=results.filter(Boolean);
  render();lastUpdated=Date.now();$("radarUpdated").textContent="Updated "+new Date(lastUpdated).toLocaleTimeString();setStatus("Binance Futures live data",true);
 }catch(error){setStatus("Feed error",false);$("radarUpdated").textContent="Could not refresh: "+error.message;if(!markets.length){$("radarRows").innerHTML='<tr><td colspan="5" class="live-placeholder">Binance Futures market data unavailable. Check your connection and retry.</td></tr>'}}
 finally{busy=false;$("radarRefresh").disabled=false;$("radarRefresh").textContent="Refresh now ↻"}
}
document.querySelectorAll(".radar-filter").forEach(button=>button.addEventListener("click",()=>{filter=button.dataset.filter;document.querySelectorAll(".radar-filter").forEach(b=>b.classList.toggle("active",b===button));render()}));
$("radarRefresh").addEventListener("click",refresh);refresh();setInterval(refresh,60000);
})();