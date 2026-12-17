import { worker } from "../../../lib/worker";
import { sameOrigin, userFromRequest } from "../../../lib/session";

// Global Claude & Agy CLI subscription kill switch, admin only.
const admin = (req) => userFromRequest(req)?.role === "admin" && req.headers.get("x-fph-public") !== "1";

async function relay(req, options) {
  try {
    return Response.json(await worker("/cli-subs", options));
  } catch (e) {
    return Response.json({ error: e.message }, { status: e.status || 502 });
  }
}

export async function GET(req) {
  if (!admin(req)) return Response.json({ error: "Not allowed." }, { status: 403 });
  return relay(req);
}

export async function POST(req) {
  if (!admin(req) || !sameOrigin(req)) return Response.json({ error: "Not allowed." }, { status: 403 });
  const { enabled } = await req.json().catch(() => ({}));
  return relay(req, { method: "POST", body: JSON.stringify({ enabled: enabled === true, actor: userFromRequest(req).username }) });
}
