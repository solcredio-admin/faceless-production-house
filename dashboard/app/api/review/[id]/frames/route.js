import { worker } from "../../../../../lib/worker";
import { userFromRequest } from "../../../../../lib/session";

export async function GET(request, { params }) {
  if (!userFromRequest(request)) return Response.json({ error: "Sign in first." }, { status: 401 });
  const { id } = await params;
  try {
    return Response.json(await worker(`/productions/${encodeURIComponent(id)}/frames?n=8`));
  } catch (e) {
    return Response.json({ error: e.message }, { status: e.status || 502 });
  }
}
