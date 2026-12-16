import { sameOrigin, userFromRequest } from "../../../../../lib/session";

// Own picture as the thumbnail: admin only, tailnet only, PNG or JPEG up to 2 MB (YouTube's limit).
const MAX = 2 * 1024 * 1024;

export async function PUT(request, { params }) {
  const user = userFromRequest(request);
  if (user?.role !== "admin" || request.headers.get("x-fph-public") === "1" || !sameOrigin(request)) return Response.json({ error: "Not allowed." }, { status: 403 });
  if (!(Number(request.headers.get("content-length")) <= MAX)) return Response.json({ error: "The picture is over 2 MB." }, { status: 413 });
  const { id } = await params;
  try {
    const res = await fetch(`${process.env.WORKER_URL}/productions/${encodeURIComponent(id)}/thumbnail-upload?actor=${encodeURIComponent(user.username)}`, {
      method: "PUT", body: await request.arrayBuffer(), cache: "no-store",
      headers: { Authorization: `Bearer ${process.env.WORKER_TOKEN}`, "Content-Type": "application/octet-stream" },
    });
    const out = await res.json().catch(() => ({}));
    return Response.json(res.ok ? out : { error: typeof out.detail === "string" ? out.detail : "The picture was refused." }, { status: res.status });
  } catch {
    return Response.json({ error: "Couldn't reach the worker." }, { status: 502 });
  }
}
