import { worker } from "../../../lib/worker";
import { sameOrigin, userFromRequest } from "../../../lib/session";

const isAdmin = (request) => userFromRequest(request)?.role === "admin" && request.headers.get("x-fph-public") !== "1";

export async function PUT(request) {
  const user = userFromRequest(request);
  if (!isAdmin(request)) return Response.json({ error: "Admin access on the private host is required." }, { status: 403 });
  if (!sameOrigin(request)) return Response.json({ error: "Bad origin." }, { status: 403 });
  const body = await request.json().catch(() => null);
  if (typeof body?.enabled !== "boolean") return Response.json({ error: "Choose whether the bot is enabled." }, { status: 400 });
  try {
    return Response.json(await worker(`/review-bot?actor=${encodeURIComponent(user.username)}`, {
      method: "PUT",
      body: JSON.stringify({ enabled: body.enabled }),
    }));
  } catch (e) {
    return Response.json({ error: e.message }, { status: e.status || 502 });
  }
}
