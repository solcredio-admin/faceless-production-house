import { worker } from "../../../../../lib/worker";
import { sameOrigin, userFromRequest } from "../../../../../lib/session";

export async function POST(request, { params }) {
  const user = userFromRequest(request);
  if (user?.role !== "admin" || !sameOrigin(request)) return Response.json({ error: "Not allowed." }, { status: 403 });
  const { id } = await params;
  const { title, description } = await request.json().catch(() => ({}));
  try {
    return Response.json(await worker(`/productions/${encodeURIComponent(id)}/metadata`, {
      method: "POST", body: JSON.stringify({ title, description: description || "", actor: user.username }),
    }));
  } catch (e) {
    return Response.json({ error: e.message }, { status: e.status || 502 });
  }
}
