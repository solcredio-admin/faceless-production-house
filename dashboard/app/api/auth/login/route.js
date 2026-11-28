import { NextResponse } from "next/server";
import { worker } from "../../../../lib/worker";
import { clientIp, sameOrigin } from "../../../../lib/session";

const safeNext = (n) => (typeof n === "string" && n.startsWith("/") && !n.startsWith("//") && !n.startsWith("/\\") ? n : "/");

export async function POST(request) {
  if (!sameOrigin(request)) return NextResponse.json({ error: "Bad origin." }, { status: 403 });
  const { username, password, next } = await request.json().catch(() => ({}));
  try {
    const r = await worker("/auth/login", {
      method: "POST",
      body: JSON.stringify({ username: String(username || ""), password: String(password || ""), ip: clientIp(request),
                             user_agent: request.headers.get("user-agent") || "" }),
    });
    const res = NextResponse.json({ ok: true, next: r.user.must_change ? "/account?first=1" : safeNext(next), role: r.user.role });
    res.cookies.set("fph_session", r.token, { httpOnly: true, secure: true, sameSite: "lax", path: "/", maxAge: r.max_age });
    return res;
  } catch (e) {
    return NextResponse.json({ error: e.message || "Sign-in failed." }, { status: e.status === 429 ? 429 : 401 });
  }
}
