const { readJson, writeJson } = require("../../lib/push-store");

const ALLOWED_ORIGINS = new Set([
  "https://mrthilina.github.io",
  "https://binance-futures-ai-scanner-mrthilina.vercel.app"
]);

module.exports = async function handler(req, res) {
  const origin = req.headers.origin || "";
  if (ALLOWED_ORIGINS.has(origin)) {
    res.setHeader("Access-Control-Allow-Origin", origin);
    res.setHeader("Vary", "Origin");
  }
  res.setHeader("Access-Control-Allow-Methods", "POST, OPTIONS");
  res.setHeader("Access-Control-Allow-Headers", "Content-Type");
  if (req.method === "OPTIONS") return res.status(204).end();
  if (req.method !== "POST") return res.status(405).json({ error: "Method not allowed" });
  if (origin && !ALLOWED_ORIGINS.has(origin)) return res.status(403).json({ error: "Origin not allowed" });

  const sub = req.body;
  if (!sub || typeof sub.endpoint !== "string" || !sub.endpoint.startsWith("https://") ||
      !sub.keys || typeof sub.keys.p256dh !== "string" || typeof sub.keys.auth !== "string") {
    return res.status(400).json({ error: "Invalid push subscription" });
  }
  try {
    const data = await readJson("push/subscriptions.json", { subscriptions: [] });
    const items = Array.isArray(data.subscriptions) ? data.subscriptions : [];
    const filtered = items.filter(x => x && x.endpoint !== sub.endpoint);
    if (filtered.length >= 50) return res.status(429).json({ error: "Subscription limit reached" });
    filtered.push({ endpoint: sub.endpoint, keys: sub.keys, createdAt: new Date().toISOString() });
    await writeJson("push/subscriptions.json", { subscriptions: filtered });
    return res.status(201).json({ ok: true });
  } catch (error) {
    console.error("Push subscription save failed", error);
    return res.status(500).json({ error: "Could not save subscription" });
  }
};
