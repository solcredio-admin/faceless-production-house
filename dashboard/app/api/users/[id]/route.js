import { NextResponse } from "next/server";
import { worker } from "../../../../lib/worker";
import { sameOrigin, userFromRequest } from "../../../../lib/session";

export async function PATCH(request, { params }) {
  const me = userFromRequest(request);
  if (me?.role !== "admin" || request.headers.get("x-fph-public") === "1" || !sameOrigin(request)) {
    return NextResponse.json({ error: "Not allowed." }, { status: 403 });
  }
  const { id } = await params;
  const body = await request.json().catch(() => ({}));
  const patch = { role: body.role ?? null, active: typeof body.active === "boolean" ? body.active : null, reset_password: !!body.reset_password };
  try {
    return NextResponse.json(await worker(`/users/${Number(id)}?actor=${encodeURIComponent(me.username)}`, { method: "PATCH", body: JSON.stringify(patch) }));
  } catch (e) {
    return NextResponse.json({ error: e.message }, { status: e.status || 400 });
  }
}
