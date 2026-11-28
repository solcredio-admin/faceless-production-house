import { NextResponse } from "next/server";
import { worker } from "../../../../lib/worker";
import { sameOrigin } from "../../../../lib/session";

export async function POST(request) {
  if (!sameOrigin(request)) return NextResponse.json({ error: "Bad origin." }, { status: 403 });
  const token = request.cookies.get("fph_session")?.value;
  if (token) await worker("/auth/logout", { method: "POST", body: JSON.stringify({ token }) }).catch(() => {});
  const res = NextResponse.json({ ok: true });
  res.cookies.set("fph_session", "", { httpOnly: true, secure: true, sameSite: "lax", path: "/", maxAge: 0 });
  return res;
}
