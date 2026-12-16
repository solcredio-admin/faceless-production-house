import { NextResponse } from "next/server";
import { worker } from "../../../../lib/worker";
import { sameOrigin, userFromRequest } from "../../../../lib/session";

// Styles page API: admin only, tailnet only. POST /api/styles starts an analysis; /<id>/approve and /<id>/discard act on a draft.
const admin = (req) => userFromRequest(req)?.role === "admin" && req.headers.get("x-fph-public") !== "1";

export async function POST(req, { params }) {
  const path = (await params).path || [];
  const ok = path.length === 0 || (path.length === 2 && /^ref-\d{8}-\d{6}$/.test(path[0]) && ["approve", "discard"].includes(path[1]));
  if (!admin(req) || !sameOrigin(req) || !ok) return NextResponse.json({ error: "Not allowed." }, { status: 403 });
  const body = JSON.stringify({ ...(await req.json().catch(() => ({}))), actor: userFromRequest(req).username });
  try {
    return NextResponse.json(await worker(path.length ? `/styles/${path[0]}/${path[1]}` : "/styles/reference", { method: "POST", body }));
  } catch (e) {
    return NextResponse.json({ error: e.message }, { status: e.status || 502 });
  }
}
