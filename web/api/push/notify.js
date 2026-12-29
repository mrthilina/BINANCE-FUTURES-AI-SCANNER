const webpush = require("web-push");
const { readJson, writeJson } = require("../../lib/push-store");

function authorized(req) {
  const expected = process.env.PUSH_API_SECRET || "";
  const supplied = (req.headers.authorization || "").replace(/^Bearer\\s+/i, "");
  if (!expected || !supplied) return false;
  const a = Buffer.from(expected);
  const b = Buffer.from(supplied);
  return a.length === b.length && require("crypto").timingSafeEqual(a, b);
}

module.exports = async function handler(req, res) {
  if (req.method !== "POST") return res.status(405).json({ error: "Method not allowed" });
  if (!authorized(req)) return res.status(401).json({ error: "Unauthorized" });
  if (!process.env.VAPID_PUBLIC_KEY || !process.env.VAPID_PRIVATE_KEY || !process.env.VAPID_SUBJECT) {
    return res.status(503).json({ error: "VAPID is not configured" });
  }
  try {
    const payload = req.body && typeof req.body === "object" ? req.body : {};
    const daily = payload.status === "COMPLETE" && payload.symbol === "BTCUSDT" && payload.report_date_utc;
    const signal = Array.isArray(payload.signals) ? payload.signals[0] : null;
    const data = await readJson("push/subscriptions.json", { subscriptions: [] });
    const subscriptions = Array.isArray(data.subscriptions) ? data.subscriptions : [];
    if (!subscriptions.length) {
      return res.status(200).json({ ok: true, sent: 0, reason: "No subscribed devices" });
    }

    webpush.setVapidDetails(process.env.VAPID_SUBJECT, process.env.VAPID_PUBLIC_KEY, process.env.VAPID_PRIVATE_KEY);
    const dashboardOrigin = "https://mrthilina.github.io/BINANCE-FUTURES-AI-SCANNER";
    let dedupeKey;
    let message;

    if (daily) {
      const previous = await readJson("push/last-btc-daily.json", { date: "" });
      if (payload.report_date_utc === previous.date) {
        return res.status(200).json({ ok: true, sent: 0, reason: "BTC daily report already sent" });
      }
      const bias = payload.bias || "NO TRADE";
      const levels = payload.entry_reference == null
        ? "Reference " + (payload.price_reference ?? "—") + " | Support " + (payload.support_20d ?? "—") + " | Resistance " + (payload.resistance_20d ?? "—")
        : "Entry " + (payload.entry_reference ?? "—") + " | SL " + (payload.stop_loss ?? "—") + " | TP1 " + (payload.tp1 ?? "—");
      message = JSON.stringify({
        title: "Daily BTC · " + bias,
        body: levels + " | 1D " + (payload.trend_1d || "—") + " · 4H " + (payload.trend_4h || "—") + " · 1H " + (payload.trend_1h || "—"),
        url: dashboardOrigin + "/"
      });
      dedupeKey = payload.report_date_utc;
    } else if (signal) {
      const previous = await readJson("push/last-signal.json", { key: "" });
      const key = [signal.symbol, signal.side, signal.stop_loss, signal.tp1].join("|");
      if (key === previous.key) return res.status(200).json({ ok: true, sent: 0, reason: "Signal already notified" });
      message = JSON.stringify({
        title: (signal.side || "NEW") + " · " + (signal.symbol || "Binance Futures signal"),
        body: "Entry " + (signal.entry_reference ?? "—") + " | SL " + (signal.stop_loss ?? "—") + " | TP1 " + (signal.tp1 ?? "—"),
        url: dashboardOrigin + "/",
        image: signal.chart_url ? new URL(signal.chart_url, dashboardOrigin + "/").href : undefined
      });
      dedupeKey = key;
    } else {
      if (payload.scan_status !== "COMPLETE") {
        return res.status(200).json({ ok: true, sent: 0, reason: "Incomplete scan; notification dedupe retained" });
      }
      const previous = await readJson("push/last-signal.json", { key: "" });
      if (previous.key) await writeJson("push/last-signal.json", { key: "" });
      return res.status(200).json({ ok: true, sent: 0, reason: "Complete scan with no qualified signal" });
    }

    let sent = 0;
    const remaining = [];
    for (const subscription of subscriptions) {
      try {
        await webpush.sendNotification(subscription, message, { TTL: 3600 });
        sent++;
        remaining.push(subscription);
      } catch (error) {
        if (error.statusCode !== 404 && error.statusCode !== 410) remaining.push(subscription);
      }
    }
    if (sent > 0) {
      if (daily) {
        await writeJson("push/last-btc-daily.json", { date: dedupeKey, notifiedAt: new Date().toISOString() });
      } else {
        await writeJson("push/last-signal.json", { key: dedupeKey, notifiedAt: new Date().toISOString() });
      }
    }
    await writeJson("push/subscriptions.json", { subscriptions: remaining });
    return res.status(200).json({ ok: true, sent, total: subscriptions.length });
  } catch (error) {
    console.error("Push notification dispatch failed", error);
    return res.status(500).json({ error: "Notification dispatch failed" });
  }
};
