import { NextResponse } from "next/server";

// Route guard for every request (Next.js 16 "proxy", formerly middleware).
// - Privacy and terms are readable by anyone (Google's consent screen links to them).
// - Everyone must sign in, on Tailscale too, so a reviewer-only account really only sees Review.
// - review.solcredio.net (marked by Caddy with X-FPH-Public) serves ONLY review pages, whatever the role.
//   Admin tabs exist on fphouse.solcredio.net (public, sign-in required) and the tailnet address.
// - The signed-in user is passed to pages as a request header we set ourselves; any client copy is stripped.

const PUBLIC_HOST = process.env.PUBLIC_HOST || "review.solcredio.net";
const OPEN = [/^\/login$/, /^\/api\/auth\/login$/, /^\/(privacy|terms)$/];
const REVIEWER = [/^\/review(\/.*)?$/, /^\/api\/review\/[^/]+(\/(preflight|thumbnail|thumbnail-upload|frames|metadata))?$/, /^\/media\/.+$/, /^\/account$/, /^\/api\/auth\/(logout|password)$/];

async function sessionUser(token) {
  try {
    const r = await fetch(`${process.env.WORKER_URL}/auth/session`, {
      method: "POST", cache: "no-store",
      headers: { Authorization: `Bearer ${process.env.WORKER_TOKEN}`, "Content-Type": "application/json" },
      body: JSON.stringify({ token }),
    });
    return r.ok ? await r.json() : null;
  } catch {
    return null;
  }
}

// Absolute URL on the host the visitor actually used (Traefik and Caddy both send X-Forwarded-*).
const KNOWN_HOSTS = new Set([PUBLIC_HOST, "fphouse.solcredio.net", "fphouse.ts.solcredio.net"]);

function here(req, path) {
  const fwd = req.headers.get("x-forwarded-host") || req.headers.get("host") || "";
  const host = KNOWN_HOSTS.has(fwd) ? fwd : "fphouse.ts.solcredio.net";   // never redirect to an arbitrary host
  return new URL(path, `https://${host}`);
}

export async function proxy(req) {
  const path = req.nextUrl.pathname;
  const host = (req.headers.get("host") || "").split(":")[0];
  const isPublic = req.headers.get("x-fph-public") === "1" || host === PUBLIC_HOST;
  const allowed = (list) => list.some((r) => r.test(path));

  if (isPublic && !allowed(OPEN) && !allowed(REVIEWER)) {
    return new NextResponse("Not found", { status: 404 });
  }

  const headers = new Headers(req.headers);
  headers.delete("x-fph-user");                      // never trust a client-supplied identity
  headers.set("x-fph-public", isPublic ? "1" : "0");
  if (allowed(OPEN)) return NextResponse.next({ request: { headers } });

  const token = req.cookies.get("fph_session")?.value;
  const user = token ? await sessionUser(token) : null;
  if (!user) {
    if (path.startsWith("/api/") || path.startsWith("/media/")) return NextResponse.json({ error: "Sign in first." }, { status: 401 });
    const url = here(req, "/login");
    if (path !== "/") url.searchParams.set("next", path);
    return NextResponse.redirect(url);
  }
  if (user.must_change && path !== "/account" && path !== "/api/auth/password" && path !== "/api/auth/logout") {
    return NextResponse.redirect(here(req, "/account?first=1"));
  }
  if ((user.role !== "admin" || isPublic) && !allowed(REVIEWER)) {
    if (path.startsWith("/api/")) return NextResponse.json({ error: "Not allowed." }, { status: 403 });
    return NextResponse.redirect(here(req, "/review"));
  }
  headers.set("x-fph-user", JSON.stringify({ id: user.id, username: user.username, role: user.role }));
  return NextResponse.next({ request: { headers } });
}

export const config = { matcher: ["/((?!_next/static|_next/image|favicon.ico|icon.svg).*)"] };
