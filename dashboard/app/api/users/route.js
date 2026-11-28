import { NextResponse } from "next/server";
import { worker } from "../../../lib/worker";
import { sameOrigin, userFromRequest } from "../../../lib/session";

const adminOnly = (request) => userFromRequest(request)?.role === "admin" && request.headers.get("x-fph-public") !== "1";

export async function GET(request) {
  if (!adminOnly(request)) return NextResponse.json({ error: "Not allowed." }, { status: 403 });
  return NextResponse.json(await worker("/users"));
}

export async function POST(request) {
  if (!adminOnly(request) || !sameOrigin(request)) return NextResponse.json({ error: "Not allowed." }, { status: 403 });
  const { username, role } = await request.json().catch(() => ({}));
  const me = userFromRequest(request).username;
  try {
    return NextResponse.json(await worker(`/users?actor=${encodeURIComponent(me)}`, { method: "POST", body: JSON.stringify({ username: String(username || "").toLowerCase(), role }) }), { status: 201 });
  } catch (e) {
    return NextResponse.json({ error: e.message }, { status: e.status || 400 });
  }
}
