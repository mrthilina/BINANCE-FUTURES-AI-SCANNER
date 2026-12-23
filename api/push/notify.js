const webpush = require("web-push");
const { readJson, writeJson } = require("../../lib/push-store");

function authorized(req) {
  const expected = process.env.PUSH_API_SECRET || "";
  const supplied = (req.headers.authorization || "").replace(/^Bearer\s+/i, "");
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
    const signal = Array.isArray(payload.signals) ? payload.signals[0] : null;
    const previous = await readJson("push/last-signal.json", { key: "" });
    if (!signal) {
      if (previous.key) await writeJson("push/last-signal.json", { key: "" });
      return res.status(200).json({ ok: true, sent: 0, reason: "No qualified signal" });
    }
    const key = [signal.symbol, signal.side, signal.stop_loss, signal.tp1].join("|");
    if (key === previous.key) return res.status(200).json({ ok: true, sent: 0, reason: "Signal already notified" });

    const data = await readJson("push/subscriptions.json", { subscriptions: [] });
    const subscriptions = Array.isArray(data.subscriptions) ? data.subscriptions : [];
    if (!subscriptions.length) {
      await writeJson("push/last-signal.json", { key });
      return res.status(200).json({ ok: true, sent: 0, reason: "No subscribed devices" });
    }

    webpush.setVapidDetails(process.env.VAPID_SUBJECT, process.env.VAPID_PUBLIC_KEY, process.env.VAPID_PRIVATE_KEY);
    const origin = "https://binance-futures-ai-scanner-mrthilina.vercel.app";
    const message = JSON.stringify({
      title: (signal.side || "NEW") + " · " + (signal.symbol || "OKX signal"),
      body: "Entry " + (signal.entry_reference ?? "—") + " | SL " + (signal.stop_loss ?? "—") + " | TP1 " + (signal.tp1 ?? "—"),
      url: origin + "/",
      image: signal.chart_url ? new URL(signal.chart_url, origin + "/").href : undefined
    });
    await writeJson("push/last-signal.json", { key, notifiedAt: new Date().toISOString() });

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
    await writeJson("push/subscriptions.json", { subscriptions: remaining });
    return res.status(200).json({ ok: true, sent, total: subscriptions.length });
  } catch (error) {
    console.error("Push notification dispatch failed", error);
    return res.status(500).json({ error: "Notification dispatch failed" });
  }
};
