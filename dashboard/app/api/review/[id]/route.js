import { worker } from "../../../../lib/worker";
import { sameOrigin, userFromRequest } from "../../../../lib/session";

// The reviewer is whoever is signed in; the browser can't choose the name recorded in the audit trail.
export async function POST(request, { params }) {
  const user = userFromRequest(request);
  if (!user) return Response.json({ error: "Sign in first." }, { status: 401 });
  if (!sameOrigin(request)) return Response.json({ error: "Bad origin." }, { status: 403 });
  const { id } = await params;
  const { decision, reasons, notes, publish_at } = await request.json().catch(() => ({}));
  try {
    return Response.json(await worker(`/productions/${encodeURIComponent(id)}/review`, {
      method: "POST",
      body: JSON.stringify({ decision, reasons: Array.isArray(reasons) ? reasons : [], notes: notes || null, reviewer: user.username, user_id: user.id, publish_at: publish_at || null }),
    }));
  } catch (e) {
    return Response.json({ error: e.message }, { status: e.status || 502 });
  }
}
