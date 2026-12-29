const ALLOWED_ORIGINS = new Set([
  "https://mrthilina.github.io",
  "https://binance-futures-ai-scanner-mrthilina.vercel.app"
]);

module.exports = function handler(req, res) {
  const origin = req.headers.origin || "";
  if (ALLOWED_ORIGINS.has(origin)) {
    res.setHeader("Access-Control-Allow-Origin", origin);
    res.setHeader("Vary", "Origin");
  }
  if (req.method === "OPTIONS") {
    res.setHeader("Access-Control-Allow-Methods", "GET, OPTIONS");
    res.setHeader("Access-Control-Allow-Headers", "Content-Type");
    return res.status(204).end();
  }
  if (req.method !== "GET") return res.status(405).json({ error: "Method not allowed" });
  if (origin && !ALLOWED_ORIGINS.has(origin)) return res.status(403).json({ error: "Origin not allowed" });
  const key = process.env.VAPID_PUBLIC_KEY;
  if (!key) return res.status(503).json({ error: "Push service is not configured" });
  res.setHeader("Cache-Control", "public, max-age=3600");
  return res.status(200).json({ publicKey: key });
};
