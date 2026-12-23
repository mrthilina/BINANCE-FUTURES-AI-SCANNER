const $=id=>document.getElementById(id);
const fmt=v=>v===null||v===undefined?"—":Number.isFinite(Number(v))?Number(v).toLocaleString(undefined,{maximumFractionDigits:8}):String(v);
const date=v=>v?new Date(v).toLocaleString():"—";
function item(t){
 const card=document.createElement("article");card.className="record";
 const head=document.createElement("div");head.className="record-head";
 const title=document.createElement("h3");title.textContent=(t.symbol||"Unknown")+" · "+(t.side||"—");
 const status=document.createElement("span");status.className="status-chip "+(String(t.status||"").includes("SL")?"stop":String(t.status||"").includes("TP3")?"done":String(t.status||"").includes("OPEN")||String(t.status||"").includes("TP1")||String(t.status||"").includes("TP2")?"open":"");status.textContent=t.status||"UNKNOWN";head.append(title,status);card.append(head);
 const meta=document.createElement("p");meta.textContent="Signal time: "+date(t.opened_at_utc)+" · Last checked: "+date(t.closed_at_utc||t.last_checked_at_utc||t.opened_at_utc||t.time_utc);card.append(meta);
 const levels=document.createElement("div");levels.className="record-levels";
 [["Entry",t.entry_reference],["Stop Loss",t.stop_loss],["TP1",t.tp1],["TP2",t.tp2],["TP3",t.tp3],["Exit / last target",t.exit_reference??t.last_target_touched]].forEach(([k,v])=>{const d=document.createElement("div");d.textContent=k;const b=document.createElement("b");b.textContent=fmt(v);d.append(b);levels.append(d)});card.append(levels);
 const detail=document.createElement("p");detail.textContent="Targets touched: "+((t.target_hits||[]).map(x=>"TP"+x).join(", ")||"None")+" · "+(t.outcome_note||"");card.append(detail);
 const hitTimes=t.target_hit_times||{};
 ["1","2","3"].forEach(n=>{if(hitTimes[n]){const reached=document.createElement("p");reached.textContent="TP"+n+" touched at: "+date(hitTimes[n]);reached.style.color="var(--green)";card.append(reached)}});
 if(t.closed_at_utc){const closed=document.createElement("p");closed.textContent="Outcome closed at: "+date(t.closed_at_utc);card.append(closed)}
 if(t.same_candle_sl_tp_ambiguous){const warn=document.createElement("p");warn.textContent="Conservative assumption applied: SL counted before target in the same candle.";warn.style.color="var(--amber)";card.append(warn)}
 if(t.chart_url){const img=document.createElement("img");img.src=t.chart_url;img.alt="Saved signal chart for "+t.symbol;img.loading="lazy";card.append(img)}
 const rationale=document.createElement("p");rationale.textContent="Reason: "+(t.reasons||"—")+" · Tracking: "+(t.tracking_status||"—");card.append(rationale);
 return card;
}
async function load(){try{const r=await fetch("./data/trade-history.json?ts="+Date.now(),{cache:"no-store"});if(!r.ok)throw Error("No history file published yet. It appears after the next scheduled scan.");const d=await r.json(),a=d.trades||[];$("count").textContent=a.length;$("active").textContent=a.filter(t=>["OPEN","TP1_HIT","TP2_HIT"].includes(t.status)).length;$("tp3").textContent=a.filter(t=>t.status==="TP3_HIT").length;$("stops").textContent=a.filter(t=>String(t.status||"").startsWith("SL")).length;$("updated").textContent="Updated "+date(d.updated_at_utc);$("tracking").textContent="CANDLE TRACKING";const root=$("records");root.replaceChildren();if(!a.length){root.textContent="No signals have been recorded yet."}else a.forEach(t=>root.append(item(t)));$("statusDot").className="online"}catch(e){$("records").textContent=e.message;$("tracking").textContent="NOT READY";$("updated").textContent="Waiting for first history publish"}}
load();setInterval(load,60000);