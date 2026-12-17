import { NextResponse } from "next/server";
import { worker } from "../../../../lib/worker";
import { sameOrigin, userFromRequest } from "../../../../lib/session";

const admin = (req) => userFromRequest(req)?.role === "admin" && req.headers.get("x-fph-public") !== "1";

export async function PATCH(req, { params }) {
  const { id } = await params;
  if (!admin(req) || !sameOrigin(req) || !/^[A-Za-z0-9_-]{2,32}$/.test(id || "")) {
    return NextResponse.json({ error: "Not allowed." }, { status: 403 });
  }
  const body = JSON.stringify({ ...(await req.json().catch(() => ({}))), actor: userFromRequest(req).username });
  try {
    return NextResponse.json(await worker(`/channels/${id}/autonomy`, { method: "PATCH", body }));
  } catch (e) {
    return NextResponse.json({ error: e.message }, { status: e.status || 502 });
  }
}
