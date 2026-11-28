// Authenticated video/subtitle proxy: the route guard has already checked the session.
// Streams from the internal media server (TrueNAS-backed, not reachable from outside) and keeps seeking working.
export const dynamic = "force-dynamic";

const SAFE = /^P-\d{4}-\d{2}-\d{4}\/(renders|subtitles|assets)\/[a-z0-9-]+\.(mp4|vtt|png)$/;

export async function GET(request, { params }) {
  const rel = (await params).path.join("/");
  if (!SAFE.test(rel)) return new Response("Not found", { status: 404 });
  const upstream = await fetch(`${process.env.MEDIA_URL}/media/${rel}`, {
    headers: request.headers.get("range") ? { Range: request.headers.get("range") } : {},
    cache: "no-store",
  });
  const headers = new Headers();
  for (const h of ["content-type", "content-length", "content-range", "accept-ranges", "last-modified", "etag"]) {
    const v = upstream.headers.get(h);
    if (v) headers.set(h, v);
  }
  headers.set("cache-control", "private, max-age=3600");
  headers.set("x-content-type-options", "nosniff");
  return new Response(upstream.body, { status: upstream.status, headers });
}
