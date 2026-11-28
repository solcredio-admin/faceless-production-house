import { headers } from "next/headers";

// The route guard (proxy.js) sets these headers after checking the session; clients can't forge them.
export async function currentUser() {
  const h = await headers();
  try {
    return JSON.parse(h.get("x-fph-user") || "null");
  } catch {
    return null;
  }
}

export async function isPublicHost() {
  return (await headers()).get("x-fph-public") === "1";
}

export function userFromRequest(request) {
  try {
    return JSON.parse(request.headers.get("x-fph-user") || "null");
  } catch {
    return null;
  }
}

// Writes must come from our own pages (blocks cross-site form posts on top of SameSite cookies).
export function sameOrigin(request) {
  const origin = request.headers.get("origin");
  const host = request.headers.get("x-forwarded-host") || request.headers.get("host");
  if (!origin) return false;
  try {
    return new URL(origin).host === host;
  } catch {
    return false;
  }
}

export function clientIp(request) {
  return (request.headers.get("x-forwarded-for") || "").split(",")[0].trim() || request.headers.get("x-real-ip") || "unknown";
}
