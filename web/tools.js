const $=id=>document.getElementById(id);
const n=id=>Number($(id).value);
const money=v=>Number.isFinite(v)?v.toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:4})+" USDT":"—";
const price=v=>Number.isFinite(v)?v.toLocaleString(undefined,{maximumFractionDigits:10}):"—";
const set=(id,v)=>$(id).textContent=v;
function calculate(){
 const balance=n("balance"),riskPct=n("riskPct"),lev=n("leverage"),entry=n("entry"),stop=n("stop"),feePct=n("feePct"),side=$("direction").value;
 const error=$("calcError");error.textContent="";
 if(!(balance>0&&riskPct>0&&riskPct<=100&&lev>=1&&lev<=125&&entry>0&&stop>0&&feePct>=0&&feePct<=2)){error.textContent="Please enter positive, valid values. Leverage must be between 1x and 125x.";return null}
 if((side==="LONG"&&stop>=entry)||(side==="SHORT"&&stop<=entry)){error.textContent="Stop-loss must be below entry for LONG and above entry for SHORT.";return null}
 const distance=Math.abs(entry-stop),risk=balance*riskPct/100,qty=risk/distance,notional=qty*entry,margin=notional/lev,fees=notional*(feePct/100)*2,lossAtStop=risk+fees,sign=side==="LONG"?1:-1;
 set("riskAmount",money(risk));set("notional",money(notional));set("quantity",price(qty));set("margin",money(margin));set("fees",money(fees));set("netStopLoss",money(lossAtStop));
 [1,2,3].forEach(r=>set("target"+r,price(entry+sign*distance*r)));
 const warn=margin>balance?"Estimated margin exceeds your entered account balance. Reduce size or leverage only after checking exchange margin rules.":margin>balance*.8?"This position would use more than 80% of the entered balance as estimated initial margin. This is a high capital concentration.":"Estimated margin is within the entered balance. Actual exchange margin and liquidation depend on account mode, maintenance tiers and other positions.";
 set("marginWarning",warn);return {balance,riskPct,lev,entry,stop,feePct,side,risk,qty,notional,margin,fees,lossAtStop,distance};
}
async function importLatestSignal(){
 const status=$("signalImportStatus");status.textContent="Checking the latest scanner report…";
 try{const response=await fetch("./data/latest.json?ts="+Date.now(),{cache:"no-store"});if(!response.ok)throw Error("Latest scanner data is unavailable");const data=await response.json();const signal=Array.isArray(data.signals)?data.signals[0]:null;
 if(data.scan_status!=="COMPLETE")throw Error("Latest scan is not COMPLETE. Do not import a partial or failed scan.");
 if(!data.scan_time_utc||Date.now()-Date.parse(data.scan_time_utc)>45*60*1000)throw Error("Latest scan is older than 45 minutes. Wait for a fresh scan.");
 if(!signal||!(Number(signal.entry_reference)>0&&Number(signal.stop_loss)>0))throw Error("There is no qualified setup with valid entry and stop levels. NO TRADE is valid.");
 $("direction").value=signal.side;$("entry").value=signal.entry_reference;$("stop").value=signal.stop_loss;$("journalSymbol").value=signal.symbol||"";$("journalSide").value=signal.side;$("journalEntry").value=signal.entry_reference;$("journalFee").value=$("feePct").value;calculate();dailyGuard();status.textContent="Loaded "+signal.side+" "+signal.symbol+" from scan at "+new Date(data.scan_time_utc).toLocaleString()+". Verify current Binance Futures price, spread and contract details before using it.";
 }catch(error){status.textContent=error.message}
}
function dailyGuard(){
 const balance=n("balance"),loss=n("dailyLoss"),pct=n("dailyLimitPct");
 if(!(balance>0&&loss>=0&&pct>0&&pct<=100)){set("dailyBudget","—");set("dailyStatus","Enter valid balance, realized loss and limit.");return}
 const budget=balance*pct/100,remaining=Math.max(0,budget-loss);set("dailyBudget",money(budget));
 const status=$("dailyStatus");
 if(loss>=budget){status.textContent="DAILY LOSS LIMIT REACHED — stop opening new trades and review your plan.";status.className="danger-text"}
 else{status.textContent=money(remaining)+" remaining before the configured daily limit. This is a manual tracker; it does not read your exchange account.";status.className="safe-text"}
}
["balance","riskPct","direction","leverage","entry","stop","feePct"].forEach(id=>$(id).addEventListener("input",()=>{const r=calculate();dailyGuard();if(r){$("journalEntry").value=r.entry;$("journalSide").value=r.side;$("journalQty").value=r.qty.toPrecision(8);$("journalFee").value=r.feePct}}));
["dailyLoss","dailyLimitPct"].forEach(id=>$(id).addEventListener("input",dailyGuard));
const STORAGE_KEY="okx-signal-desk-journal-v1";
function loadJournal(){try{const rows=JSON.parse(localStorage.getItem(STORAGE_KEY)||"[]");return Array.isArray(rows)?rows:[]}catch{return []}}
function renderJournal(){
 const body=$("journalRows");body.replaceChildren();const rows=loadJournal();
 if(!rows.length){const tr=document.createElement("tr"),td=document.createElement("td");td.colSpan=6;td.textContent="No saved trades yet.";tr.append(td);body.append(tr);return}
 rows.forEach(t=>{const tr=document.createElement("tr");[new Date(t.time).toLocaleDateString(),t.symbol,t.side,price(t.entry)+" → "+price(t.exit),(t.pnl>=0?"+":"")+money(t.pnl),t.notes||"—"].forEach((v,i)=>{const td=document.createElement("td");td.textContent=v;if(i===4)td.className=t.pnl>=0?"profit":"loss";tr.append(td)});body.append(tr)})
}
function saveTrade(){
 const symbol=$("journalSymbol").value.trim().toUpperCase(),side=$("journalSide").value,entry=Number($("journalEntry").value),exit=Number($("journalExit").value),qty=Number($("journalQty").value),fee=Number($("journalFee").value),notes=$("journalNotes").value.trim();
 if(!symbol||!(entry>0&&exit>0&&qty>0&&fee>=0&&fee<=2)){set("journalStatus","Enter a symbol, positive entry/exit/quantity and a valid fee rate.");return}
 const gross=(side==="LONG"?exit-entry:entry-exit)*qty,fees=(entry+exit)*qty*fee/100,pnl=gross-fees;
 const rows=loadJournal();rows.unshift({time:new Date().toISOString(),symbol,side,entry,exit,qty,fee,pnl,notes});
 try{localStorage.setItem(STORAGE_KEY,JSON.stringify(rows.slice(0,500)));set("journalStatus","Trade saved on this device. Estimated net P/L: "+(pnl>=0?"+":"")+money(pnl));$("journalNotes").value="";renderJournal()}catch{set("journalStatus","Could not save. Device browser storage may be full or disabled. Export or remove older browser data.")}}
function exportJournal(){
 const rows=loadJournal();if(!rows.length){set("journalStatus","There are no journal entries to export.");return}
 const cols=["time","symbol","side","entry","exit","qty","fee_percent_per_side","estimated_net_pnl_usdt","notes"];
 const q=v=>'"'+String(v??"").replace(/"/g,'""')+'"';
 const csv=[cols.join(","),...rows.map(r=>[r.time,r.symbol,r.side,r.entry,r.exit,r.qty,r.fee,r.pnl,r.notes].map(q).join(","))].join("\r\n");
 const url=URL.createObjectURL(new Blob([csv],{type:"text/csv;charset=utf-8"}));const a=document.createElement("a");a.href=url;a.download="okx-trade-journal.csv";a.click();URL.revokeObjectURL(url);set("journalStatus","CSV export created. Keep it as a backup of this device's journal.")
}
$("importSignal").addEventListener("click",importLatestSignal);
$("saveTrade").addEventListener("click",saveTrade);$("exportJournal").addEventListener("click",exportJournal);
calculate();dailyGuard();renderJournal();