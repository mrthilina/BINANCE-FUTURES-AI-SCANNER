const ALLOWED_BARS = new Set(["1m", "5m", "15m", "1h", "4h", "1d"]);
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

  const symbol = String(req.query.symbol || req.query.instId || "").toUpperCase();
  const interval = String(req.query.interval || req.query.bar || "").toLowerCase();
  const limit = Math.min(300, Math.max(60, Number(req.query.limit) || 120));

  if (!/^[A-Z0-9]{2,20}USDT$/.test(symbol)) {
    return res.status(400).json({ ok: false, error: "Use a Binance USDⓈ-M USDT perpetual symbol, e.g. BTCUSDT." });
  }
  if (!ALLOWED_BARS.has(interval)) {
    return res.status(400).json({ ok: false, error: "Unsupported Binance kline interval." });
  }

  try {
    const url = new URL("/fapi/v1/klines", "https://fapi.binance.com");
    url.searchParams.set("symbol", symbol);
    url.searchParams.set("interval", interval);
    url.searchParams.set("limit", String(limit));
    const upstream = await fetch(url, { signal: AbortSignal.timeout(9000) });
    if (!upstream.ok) throw new Error("Binance Futures HTTP " + upstream.status);
    const rows = await upstream.json();
    if (!Array.isArray(rows)) throw new Error("Invalid Binance Futures kline response");

    const now = Date.now();
    const data = rows
      .filter(row => Array.isArray(row) && Number(row[6]) < now)
      .map(row => ({
        time: Number(row[0]),
        open: Number(row[1]),
        high: Number(row[2]),
        low: Number(row[3]),
        close: Number(row[4]),
        volume: Number(row[7]),
        baseVolume: Number(row[5]),
        closeTime: Number(row[6]),
        confirmed: true
      }))
      .filter(row => [row.time, row.open, row.high, row.low, row.close, row.volume].every(Number.isFinite));

    if (data.length < 60) throw new Error("Only " + data.length + " completed candles returned");
    return res.status(200).json({
      ok: true,
      source: "BINANCE_USDM_FUTURES",
      symbol,
      interval,
      count: data.length,
      fetchedAt: new Date().toISOString(),
      data
    });
  } catch (error) {
    return res.status(502).json({
      ok: false,
      error: "Unable to retrieve Binance USDⓈ-M Futures candles.",
      details: error && error.message ? error.message : String(error)
    });
  }
};
