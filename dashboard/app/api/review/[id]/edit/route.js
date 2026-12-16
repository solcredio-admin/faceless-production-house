import { worker } from "../../../../../lib/worker";
import { sameOrigin, userFromRequest } from "../../../../../lib/session";

// Admin only, like the title editor. The worker checks the edit the same way it checks Claude's reply.
export async function POST(request, { params }) {
  const user = userFromRequest(request);
  if (user?.role !== "admin" || !sameOrigin(request)) return Response.json({ error: "Not allowed." }, { status: 403 });
  const { id } = await params;
  const { reply, fixes } = await request.json().catch(() => ({}));
  try {
    return Response.json(await worker(`/productions/${encodeURIComponent(id)}/edit`, {
      method: "POST", body: JSON.stringify({ reply, fixes: fixes || {}, actor: user.username }),
    }));
  } catch (e) {
    return Response.json({ error: e.message }, { status: e.status || 502 });
  }
}
