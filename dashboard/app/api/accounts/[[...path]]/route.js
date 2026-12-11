import { NextResponse } from "next/server";
import { worker } from "../../../../lib/worker";
import { sameOrigin, userFromRequest } from "../../../../lib/session";

// Accounts page API, admin only (never on the review-only address). Writes must come from our own pages; secrets go one way (browser -> worker files).
const admin = (req) => userFromRequest(req)?.role === "admin" && req.headers.get("x-fph-public") !== "1";
const ALLOWED = [/^$/, /^\d+$/, /^\d+\/connect$/, /^apps\/(youtube|tiktok|instagram|facebook)$/];

async function relay(req, params, method) {
  const path = ((await params).path || []).join("/");
  if (!admin(req) || (method !== "GET" && !sameOrigin(req)) || !ALLOWED.some((r) => r.test(path))) {
    return NextResponse.json({ error: "Not allowed." }, { status: 403 });
  }
  const actor = encodeURIComponent(userFromRequest(req).username);
  const body = method === "GET" || method === "DELETE" ? undefined : JSON.stringify(await req.json().catch(() => ({})));
  try {
    return NextResponse.json(await worker(`/accounts${path ? `/${path}` : ""}?actor=${actor}`, { method, body }));
  } catch (e) {
    return NextResponse.json({ error: e.message }, { status: e.status || 400 });
  }
}

export async function GET(req, { params }) {
  const path = ((await params).path || []).join("/");
  if (path === "callback") {                      // the platform sends the browser back here after sign-in
    const u = new URL(req.url), back = (q) => NextResponse.redirect(new URL(`/accounts?${q}`, process.env.SITE_URL || "https://fphouse.ts.solcredio.net"));
    if (!admin(req)) return NextResponse.json({ error: "Not allowed." }, { status: 403 });
    if (u.searchParams.get("error")) return back(`error=${encodeURIComponent("Sign-in was cancelled.")}`);
    try {
      const out = await worker(`/accounts/oauth/callback?actor=${encodeURIComponent(userFromRequest(req).username)}`, {
        method: "POST", body: JSON.stringify({ state: u.searchParams.get("state") || "", code: u.searchParams.get("code") || "" }) });
      return back(`connected=${encodeURIComponent(out.title || "account")}`);
    } catch (e) {
      return back(`error=${encodeURIComponent(e.message)}`);
    }
  }
  return relay(req, params, "GET");
}
export const POST = (req, ctx) => relay(req, ctx.params, "POST");
export const PATCH = (req, ctx) => relay(req, ctx.params, "PATCH");
export const PUT = (req, ctx) => relay(req, ctx.params, "PUT");
export const DELETE = (req, ctx) => relay(req, ctx.params, "DELETE");
