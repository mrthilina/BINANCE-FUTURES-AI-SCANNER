const ALLOWED_BARS = new Set(["1m","5m","15m","1H","4H","1D"]);
const ALLOWED_ORIGINS = new Set([
  "https://mrthilina.github.io",
  "https://binance-futures-ai-scanner-mrthilina.vercel.app",
  "https://binance-futures-ai-scanner-eight.vercel.app"
]);

module.exports = async function handler(req, res) {
  const origin = req.headers.origin || "";
  if (ALLOWED_ORIGINS.has(origin)) {
    res.setHeader("Access-Control-Allow-Origin", origin);
    res.setHeader("Vary", "Origin");
  }
  res.setHeader("Access-Control-Allow-Methods", "GET, OPTIONS");
  res.setHeader("Access-Control-Allow-Headers", "Content-Type");
  res.setHeader("Cache-Control", "public, s-maxage=8, stale-while-revalidate=15");

  if (req.method === "OPTIONS") return res.status(204).end();
  if (req.method !== "GET") return res.status(405).json({ ok: false, error: "Method not allowed" });

  const instId = String(req.query.instId || "");
  const bar = String(req.query.bar || "");
  const limit = Math.min(300, Math.max(60, Number(req.query.limit) || 120));

  if (!/^[A-Z0-9]{2,15}-USDT-SWAP$/.test(instId)) {
    return res.status(400).json({ ok: false, error: "Invalid USDT perpetual instrument" });
  }
  if (!ALLOWED_BARS.has(bar)) {
    return res.status(400).json({ ok: false, error: "Unsupported timeframe" });
  }

  const hosts = ["https://us.okx.com", "https://www.okx.com"];
  const errors = [];

  for (const host of hosts) {
    try {
      const url = new URL("/api/v5/market/candles", host);
      url.searchParams.set("instId", instId);
      url.searchParams.set("bar", bar);
      url.searchParams.set("limit", String(limit));

      const upstream = await fetch(url, { signal: AbortSignal.timeout(9000) });
      if (!upstream.ok) throw new Error("Upstream HTTP " + upstream.status);

      const payload = await upstream.json();
      if (payload.code !== "0" || !Array.isArray(payload.data)) {
        throw new Error(payload.msg || "Invalid OKX response");
      }

      const data = payload.data
        .filter(row => row[8] === "1")
        .map(row => ({
          time: Number(row[0]),
          open: Number(row[1]),
          high: Number(row[2]),
          low: Number(row[3]),
          close: Number(row[4]),
          volume: Number(row[7]),
          confirmed: true
        }))
        .reverse()
        .filter(row => [row.time,row.open,row.high,row.low,row.close,row.volume].every(Number.isFinite));

      if (data.length < 60) throw new Error("Only " + data.length + " confirmed candles returned");

      return res.status(200).json({
        ok: true,
        source: "OKX",
        instrument: instId,
        timeframe: bar,
        count: data.length,
        fetchedAt: new Date().toISOString(),
        data
      });
    } catch (error) {
      errors.push(host.replace("https://", "") + ": " + (error && error.message ? error.message : String(error)));
    }
  }

  return res.status(502).json({
    ok: false,
    error: "Unable to retrieve market candles from OKX.",
    details: errors
  });
};
