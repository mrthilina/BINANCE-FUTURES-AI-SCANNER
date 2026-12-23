async function readJson(pathname, fallback) {
  const { get } = await import("@vercel/blob");
  const blob = await get(pathname, { access: "private" });
  if (!blob) return fallback;
  const text = await new Response(blob.stream).text();
  try { return JSON.parse(text); } catch { return fallback; }
}

async function writeJson(pathname, value) {
  const { put } = await import("@vercel/blob");
  await put(pathname, JSON.stringify(value), {
    access: "private",
    allowOverwrite: true,
    contentType: "application/json",
    cacheControlMaxAge: 60
  });
}

module.exports = { readJson, writeJson };
