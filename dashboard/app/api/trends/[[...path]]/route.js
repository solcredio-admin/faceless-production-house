import { NextResponse } from "next/server";
import { worker } from "../../../../lib/worker";
import { sameOrigin, userFromRequest } from "../../../../lib/session";

// Trends & Formulas API proxy: admin only, tailnet only.
const admin = (req) => userFromRequest(req)?.role === "admin" && req.headers.get("x-fph-public") !== "1";

function resolveWorkerPath(method, path) {
  if (method === "GET" && path.length === 0) return "/trends/overview";
  if (method === "POST") {
    if (path.length === 2 && path[0] === "radar" && path[1] === "run") return "/trends/radar/run";
    if (path.length === 2 && path[0] === "outliers" && path[1] === "run") return "/trends/outliers/run";
    if (path.length === 2 && /^\d+$/.test(path[0]) && ["promote", "dismiss"].includes(path[1])) {
      return `/trends/${path[0]}/${path[1]}`;
    }
    if (path.length === 3 && path[0] === "outliers" && /^\d+$/.test(path[1]) && path[2] === "analyze-style") {
      return `/trends/outliers/${path[1]}/analyze-style`;
    }
    if (path.length === 1 && path[0] === "formulas") return "/formulas";
  }
  if (method === "PATCH") {
    if (path.length === 2 && path[0] === "formulas" && /^[a-z0-9][a-z0-9-]{2,60}$/.test(path[1])) {
      return `/formulas/${path[1]}`;
    }
  }
  return null;
}

export async function GET(req, { params }) {
  const path = (await params).path || [];
  const target = resolveWorkerPath("GET", path);
  if (!admin(req) || !target) return NextResponse.json({ error: "Not allowed." }, { status: 403 });
  try {
    return NextResponse.json(await worker(target));
  } catch (e) {
    return NextResponse.json({ error: e.message }, { status: e.status || 502 });
  }
}

export async function POST(req, { params }) {
  const path = (await params).path || [];
  const target = resolveWorkerPath("POST", path);
  if (!admin(req) || !sameOrigin(req) || !target) return NextResponse.json({ error: "Not allowed." }, { status: 403 });
  const body = JSON.stringify({ ...(await req.json().catch(() => ({}))), actor: userFromRequest(req).username });
  try {
    return NextResponse.json(await worker(target, { method: "POST", body }));
  } catch (e) {
    return NextResponse.json({ error: e.message }, { status: e.status || 502 });
  }
}

export async function PATCH(req, { params }) {
  const path = (await params).path || [];
  const target = resolveWorkerPath("PATCH", path);
  if (!admin(req) || !sameOrigin(req) || !target) return NextResponse.json({ error: "Not allowed." }, { status: 403 });
  const body = JSON.stringify({ ...(await req.json().catch(() => ({}))), actor: userFromRequest(req).username });
  try {
    return NextResponse.json(await worker(target, { method: "PATCH", body }));
  } catch (e) {
    return NextResponse.json({ error: e.message }, { status: e.status || 502 });
  }
}
