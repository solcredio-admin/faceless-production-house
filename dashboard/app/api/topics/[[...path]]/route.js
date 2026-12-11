import { NextResponse } from "next/server";
import { worker } from "../../../../lib/worker";
import { sameOrigin, userFromRequest } from "../../../../lib/session";

// Topic approval, admin only on the tailnet. No id = the "only approved topics" switch.
const admin = (req) => userFromRequest(req)?.role === "admin" && req.headers.get("x-fph-public") !== "1";

export async function POST(req, { params }) {
  const path = (await params).path || [];
  const ok = path.length === 0 || (path.length === 1 && /^\d+$/.test(path[0]));
  if (!admin(req) || !sameOrigin(req) || !ok) return NextResponse.json({ error: "Not allowed." }, { status: 403 });
  const body = JSON.stringify({ ...(await req.json().catch(() => ({}))), actor: userFromRequest(req).username });
  try {
    return NextResponse.json(path.length ? await worker(`/topics/${path[0]}`, { method: "POST", body }) : await worker("/topic-gate", { method: "PUT", body }));
  } catch (e) {
    return NextResponse.json({ error: e.message }, { status: e.status || 502 });
  }
}
