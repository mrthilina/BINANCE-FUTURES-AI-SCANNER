module.exports = function handler(req, res) {
  if (req.method !== "GET") return res.status(405).json({ error: "Method not allowed" });
  const key = process.env.VAPID_PUBLIC_KEY;
  if (!key) return res.status(503).json({ error: "Push service is not configured" });
  res.setHeader("Cache-Control", "public, max-age=3600");
  return res.status(200).json({ publicKey: key });
};
