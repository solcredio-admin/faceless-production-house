import { NextResponse } from "next/server";
import { worker } from "../../../../lib/worker";
import { sameOrigin, userFromRequest } from "../../../../lib/session";

// Niches page API, admin only on the tailnet.
const admin = (req) => userFromRequest(req)?.role === "admin" && req.headers.get("x-fph-public") !== "1";

async function relay(req, method, { params }) {
  const path = (await params).path || [];
  const ok = method === "POST" ? path.length === 0 : path.length === 1 && /^CH\d{2,}$/.test(path[0]);
  if (!admin(req) || !sameOrigin(req) || !ok) return NextResponse.json({ error: "Not allowed." }, { status: 403 });
  const body = JSON.stringify({ ...(await req.json().catch(() => ({}))), actor: userFromRequest(req).username });
  try {
    return NextResponse.json(await worker(`/niches${path.length ? `/${path[0]}` : ""}`, { method, body }));
  } catch (e) {
    return NextResponse.json({ error: e.message }, { status: e.status || 502 });
  }
}

export const POST = (req, ctx) => relay(req, "POST", ctx);
export const PATCH = (req, ctx) => relay(req, "PATCH", ctx);
