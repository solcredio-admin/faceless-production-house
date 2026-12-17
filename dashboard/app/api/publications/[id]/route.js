import { NextResponse } from "next/server";
import { worker } from "../../../../lib/worker";
import { sameOrigin, userFromRequest } from "../../../../lib/session";

const admin = (req) => userFromRequest(req)?.role === "admin" && req.headers.get("x-fph-public") !== "1";

export async function PATCH(req, { params }) {
  const { id } = await params;
  if (!admin(req) || !sameOrigin(req) || !/^\d+$/.test(id)) {
    return NextResponse.json({ error: "Not allowed." }, { status: 403 });
  }
  const body = await req.json().catch(() => ({}));
  try {
    const out = await worker(`/publications/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ ...body, actor: userFromRequest(req).username }),
    });
    return NextResponse.json(out);
  } catch (e) {
    return NextResponse.json({ error: e.message }, { status: e.status || 400 });
  }
}

export async function POST(req, { params }) {
  const { id } = await params;
  if (!admin(req) || !sameOrigin(req) || !/^\d+$/.test(id)) {
    return NextResponse.json({ error: "Not allowed." }, { status: 403 });
  }
  const actor = encodeURIComponent(userFromRequest(req).username);
  try {
    const out = await worker(`/publications/${id}/retry?actor=${actor}`, { method: "POST" });
    return NextResponse.json(out);
  } catch (e) {
    return NextResponse.json({ error: e.message }, { status: e.status || 400 });
  }
}
