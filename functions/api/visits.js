export async function onRequestGet({ env }) {
  try {
    await env.VISITS_DB.batch([
      env.VISITS_DB.prepare("INSERT INTO site_stats (key, value) VALUES ('page_views', 0) ON CONFLICT(key) DO NOTHING"),
      env.VISITS_DB.prepare("UPDATE site_stats SET value = value + 1 WHERE key = 'page_views'"),
    ]);
    const result = await env.VISITS_DB.prepare("SELECT value FROM site_stats WHERE key = 'page_views'").first();
    return Response.json({ visits: result?.value ?? 0 }, { headers: { "Cache-Control": "no-store" } });
  } catch {
    return Response.json({ visits: null }, { status: 503 });
  }
}
