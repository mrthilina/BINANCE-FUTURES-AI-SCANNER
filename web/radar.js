(()=>{"use strict";
const $=id=>document.getElementById(id);
const API="https://www.okx.com/api/v5";
const fmt=(n,d=6)=>Number(n).toLocaleString(undefined,{maximumFractionDigits:d});
const pct=n=>(Number(n)>0?"+":"")+Number(n).toFixed(2)+"%";
let markets=[],filter="all",busy=false,lastUpdated=0;
const setStatus=(text,online)=>{$("radarStatus").textContent=text;$("radarDot").className=online?"online":"offline"};
async function getJSON(url){const response=await fetch(url,{cache:"no-store"});if(!response.ok)throw new Error("HTTP "+response.status);const data=await response.json();if(data.code!=="0")throw new Error(data.msg||"OKX API error");return data.data||[]}
async function inspectTicker(t){
 try{
  const raw=await getJSON(API+"/market/candles?instId="+encodeURIComponent(t.instId)+"&bar=15m&limit=30");
  const complete=raw.filter(c=>c[8]==="1").reverse();
  if(complete.length<22)return null;
  const latest=complete[complete.length-1],prior=complete.slice(-21,-1);
  const high=Math.max(...prior.map(c=>Number(c[2]))),low=Math.min(...prior.map(c=>Number(c[3])));
  const average=prior.reduce((sum,c)=>sum+Number(c[7]||0),0)/prior.length;
  const volume=Number(latest[7]||0),ratio=average>0?volume/average:0,close=Number(latest[4]);
  const breakout=close>high?"BREAKOUT":close<low?"BREAKDOWN":"";
  const change=Number(t.change24h);
  const spike=ratio>=1.8,mover=Math.abs(change)>=3;
  let score=(breakout?3:0)+(spike?2:0)+(mover?1:0);
  return {symbol:t.instId.replace("-USDT-SWAP",""),instId:t.instId,price:Number(t.last),change,volume24:Number(t.volCcy24h||0),ratio,breakout,spike,mover,score,close,high,low};
 }catch{return null}
}
function statusLabel(m){const tags=[];if(m.breakout)tags.push(m.breakout);if(m.spike)tags.push("VOL "+m.ratio.toFixed(1)+"×");if(m.mover)tags.push("24H MOVE");return tags.length?tags.join(" · "):"NORMAL"}
function render(){
 const shown=markets.filter(m=>filter==="all"||(filter==="breakout"&&m.breakout)||(filter==="volume"&&m.spike)||(filter==="movers"&&m.mover)).sort((a,b)=>b.score-a.score||b.volume24-a.volume24);
 $("radarCount").textContent=shown.length+" RESULTS";
 const body=$("radarRows");body.replaceChildren();
 if(!shown.length){const tr=document.createElement("tr"),td=document.createElement("td");td.colSpan=5;td.className="live-placeholder";td.textContent="No markets match this filter right now. That is normal.";tr.append(td);body.append(tr)}
 shown.forEach(m=>{const tr=document.createElement("tr");const coin=document.createElement("td");coin.innerHTML="<b>"+m.symbol+"</b><small>USDT PERP</small>";const price=document.createElement("td");price.textContent=fmt(m.price);const change=document.createElement("td");change.className=m.change>=0?"positive":"negative";change.textContent=pct(m.change);const vol=document.createElement("td");vol.textContent=m.ratio.toFixed(2)+"×";const status=document.createElement("td");status.textContent=statusLabel(m);status.className=m.breakout==="BREAKOUT"?"positive":m.breakout==="BREAKDOWN"?"negative":m.spike?"watch":"muted";tr.append(coin,price,change,vol,status);tr.tabIndex=0;tr.setAttribute("role","link");tr.setAttribute("aria-label","Open "+m.symbol+" market analysis");tr.addEventListener("click",()=>{location.href="./analysis.html?instId="+encodeURIComponent(m.instId)});tr.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();location.href="./analysis.html?instId="+encodeURIComponent(m.instId)}});body.append(tr)});
 const cards=$("radarCards");cards.replaceChildren();
 shown.forEach(m=>{const card=document.createElement("article");card.className="radar-card";const head=document.createElement("div");head.className="radar-card-head";const name=document.createElement("b");name.textContent=m.symbol+" / USDT";const ch=document.createElement("strong");ch.className=m.change>=0?"positive":"negative";ch.textContent=pct(m.change);head.append(name,ch);const detail=document.createElement("p");detail.textContent="Price "+fmt(m.price)+" · 15m volume "+m.ratio.toFixed(2)+"×";const badge=document.createElement("span");badge.className="radar-badge";badge.textContent=statusLabel(m);const link=document.createElement("a");link.href="./analysis.html?instId="+encodeURIComponent(m.instId);link.textContent="Open full chart & analysis →";link.className="radar-analysis-link";card.append(head,detail,badge,link);cards.append(card)});
 $("radarChecked").textContent=markets.length;$("radarBreakouts").textContent=markets.filter(m=>m.breakout).length;$("radarSpikes").textContent=markets.filter(m=>m.spike).length;$("radarMovers").textContent=markets.filter(m=>m.mover).length;
}
async function refresh(){
 if(busy)return;busy=true;$("radarRefresh").disabled=true;$("radarRefresh").textContent="Scanning…";setStatus("Updating",false);
 try{
  const tickers=await getJSON(API+"/market/tickers?instType=SWAP");
  const liquid=tickers.filter(t=>t.instId.endsWith("-USDT-SWAP")&&Number(t.last)>0&&Number(t.volCcy24h)>0).sort((a,b)=>Number(b.volCcy24h)-Number(a.volCcy24h)).slice(0,24);
  const results=await Promise.all(liquid.map(inspectTicker));
  // Prefer the exchange's 24h change derived from open24h when available.
  markets=results.filter(Boolean).map(m=>{const t=liquid.find(x=>x.instId===m.instId);const open=Number(t?.open24h);return {...m,change:open>0?((Number(t.last)-open)/open)*100:Number(t?.change24h??m.change)}});
  render();lastUpdated=Date.now();$("radarUpdated").textContent="Updated "+new Date(lastUpdated).toLocaleTimeString();setStatus("Live data",true);
 }catch(error){setStatus("Feed error",false);$("radarUpdated").textContent="Could not refresh: "+error.message;if(!markets.length){$("radarRows").innerHTML='<tr><td colspan="5" class="live-placeholder">Market data unavailable. Check your connection and retry.</td></tr>'}}
 finally{busy=false;$("radarRefresh").disabled=false;$("radarRefresh").textContent="Refresh now ↻"}
}
document.querySelectorAll(".radar-filter").forEach(button=>button.addEventListener("click",()=>{filter=button.dataset.filter;document.querySelectorAll(".radar-filter").forEach(b=>b.classList.toggle("active",b===button));render()}));
$("radarRefresh").addEventListener("click",refresh);refresh();setInterval(refresh,60000);
})();