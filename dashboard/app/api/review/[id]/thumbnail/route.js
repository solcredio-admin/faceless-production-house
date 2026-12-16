import { worker } from "../../../../../lib/worker";
import { sameOrigin, userFromRequest } from "../../../../../lib/session";

// Any signed-in reviewer may pick the frame; the name recorded is the session's, never the browser's.
export async function POST(request, { params }) {
  const user = userFromRequest(request);
  if (!user) return Response.json({ error: "Sign in first." }, { status: 401 });
  if (!sameOrigin(request)) return Response.json({ error: "Bad origin." }, { status: 403 });
  const { id } = await params;
  const { at_s } = await request.json().catch(() => ({}));
  try {
    return Response.json(await worker(`/productions/${encodeURIComponent(id)}/thumbnail`, {
      method: "POST", body: JSON.stringify({ at_s: Number(at_s), actor: user.username }),
    }));
  } catch (e) {
    return Response.json({ error: e.message }, { status: e.status || 502 });
  }
}
