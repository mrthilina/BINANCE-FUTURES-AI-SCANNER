const webpush = require("web-push");
const { readJson, writeJson } = require("../../lib/push-store");

const ORIGINS = new Set(["https://mrthilina.github.io", "https://binance-futures-ai-scanner-mrthilina.vercel.app"]);
const DASHBOARD_URL = "https://mrthilina.github.io/BINANCE-FUTURES-AI-SCANNER/";

module.exports = async function handler(req, res) {
  const origin = req.headers.origin || "";
  if (ORIGINS.has(origin)) {
    res.setHeader("Access-Control-Allow-Origin", origin);
    res.setHeader("Vary", "Origin");
  }
  res.setHeader("Access-Control-Allow-Methods", "POST, OPTIONS");
  res.setHeader("Access-Control-Allow-Headers", "Content-Type");
  if (req.method === "OPTIONS") return res.status(204).end();
  if (req.method !== "POST") return res.status(405).json({ error: "Method not allowed" });
  if (origin && !ORIGINS.has(origin)) return res.status(403).json({ error: "Origin not allowed" });
  if (!process.env.VAPID_PUBLIC_KEY || !process.env.VAPID_PRIVATE_KEY || !process.env.VAPID_SUBJECT) {
    return res.status(503).json({ error: "Push service is not configured" });
  }

  const supplied = req.body;
  if (!supplied || typeof supplied.endpoint !== "string" ||
      !supplied.keys || typeof supplied.keys.p256dh !== "string" ||
      typeof supplied.keys.auth !== "string") {
    return res.status(400).json({ error: "Invalid push subscription" });
  }

  try {
    const data = await readJson("push/subscriptions.json", { subscriptions: [] });
    const subscriptions = Array.isArray(data.subscriptions) ? data.subscriptions : [];
    const index = subscriptions.findIndex(item =>
      item && item.endpoint === supplied.endpoint &&
      item.keys && item.keys.p256dh === supplied.keys.p256dh &&
      item.keys.auth === supplied.keys.auth
    );
    if (index < 0) return res.status(403).json({ error: "This device is not registered. Enable alerts first." });

    const now = Date.now();
    const lastTest = Date.parse(subscriptions[index].lastTestAt || "");
    if (Number.isFinite(lastTest) && now - lastTest < 60000) {
      return res.status(429).json({ error: "Please wait one minute before sending another test." });
    }

    webpush.setVapidDetails(process.env.VAPID_SUBJECT, process.env.VAPID_PUBLIC_KEY, process.env.VAPID_PRIVATE_KEY);
    await webpush.sendNotification(supplied, JSON.stringify({
      title: "Binance Futures · Test",
      body: "Background push notifications are reaching this device. Live market alerts remain signal-dependent.",
      url: DASHBOARD_URL
    }), { TTL: 60 });

    subscriptions[index].lastTestAt = new Date(now).toISOString();
    await writeJson("push/subscriptions.json", { subscriptions });
    return res.status(200).json({ ok: true, sent: true });
  } catch (error) {
    console.error("Push test failed", error);
    return res.status(500).json({ error: "Test notification could not be sent" });
  }
};
