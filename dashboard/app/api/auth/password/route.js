import { NextResponse } from "next/server";
import { worker } from "../../../../lib/worker";
import { sameOrigin } from "../../../../lib/session";

export async function POST(request) {
  if (!sameOrigin(request)) return NextResponse.json({ error: "Bad origin." }, { status: 403 });
  const token = request.cookies.get("fph_session")?.value;
  const { current, next } = await request.json().catch(() => ({}));
  try {
    await worker("/auth/password", { method: "POST", body: JSON.stringify({ token, current: String(current || ""), new: String(next || "") }) });
    return NextResponse.json({ ok: true });
  } catch (e) {
    return NextResponse.json({ error: e.message }, { status: e.status || 400 });
  }
}
