import { worker } from "../../../lib/worker";
import { userFromRequest } from "../../../lib/session";

// Subscription limits and token use for the Overview panel, admin only (never on the review-only address).
export async function GET(req) {
  if (userFromRequest(req)?.role !== "admin" || req.headers.get("x-fph-public") === "1") return Response.json({ error: "Not allowed." }, { status: 403 });
  try {
    return Response.json(await worker("/usage"));
  } catch (e) {
    return Response.json({ error: e.message }, { status: e.status || 502 });
  }
}
