import { worker } from "../../../../../lib/worker";
import { sameOrigin, userFromRequest } from "../../../../../lib/session";

export async function POST(request, { params }) {
  const user = userFromRequest(request);
  if (!user) return Response.json({ error: "Sign in first." }, { status: 401 });
  if (!sameOrigin(request)) return Response.json({ error: "Bad origin." }, { status: 403 });
  const { id } = await params;
  try {
    return Response.json(await worker(`/productions/${encodeURIComponent(id)}/manual-review`, {
      method: "POST",
      body: JSON.stringify({ actor: user.username }),
    }));
  } catch (e) {
    return Response.json({ error: e.message }, { status: e.status || 502 });
  }
}
