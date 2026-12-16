import { NextResponse } from "next/server";
import { sameOrigin, userFromRequest } from "../../../../../lib/session";

// Reference-file upload proxy (chunks), admin only on the tailnet. The browser never sees the worker token.
const MAX_CHUNK = 8 * 1024 * 1024;
const admin = (req) => userFromRequest(req)?.role === "admin" && req.headers.get("x-fph-public") !== "1";
const ID = /^ref-\d{8}-\d{6}$/;

async function relay(req, method, { params }) {
  const path = (await params).path || [];
  const [id, action] = path;
  const ok = (method === "POST" && path.length === 0) || (method === "PUT" && path.length === 1 && ID.test(id)) ||
    (method === "POST" && path.length === 2 && ID.test(id) && action === "finish");
  if (!admin(req) || !sameOrigin(req) || !ok) return NextResponse.json({ error: "Not allowed." }, { status: 403 });
  let target = `/styles/reference-file${path.length ? `/${path.join("/")}` : ""}`, body, type = "application/json";
  if (method === "PUT") {
    if (!(Number(req.headers.get("content-length")) <= MAX_CHUNK)) return NextResponse.json({ error: "Chunk too large." }, { status: 413 });
    body = await req.arrayBuffer();
    type = "application/octet-stream";
    target += `?offset=${Number(new URL(req.url).searchParams.get("offset")) || 0}`;
  } else if (path.length === 0) {
    body = JSON.stringify({ ...(await req.json().catch(() => ({}))), actor: userFromRequest(req).username });
  }
  try {
    const res = await fetch(`${process.env.WORKER_URL}${target}`, {
      method, body, cache: "no-store", headers: { Authorization: `Bearer ${process.env.WORKER_TOKEN}`, "Content-Type": type },
    });
    const out = await res.json().catch(() => ({}));
    if (res.ok) return NextResponse.json(out);
    return NextResponse.json({ error: typeof out.detail === "string" ? out.detail : "The upload was refused." }, { status: res.status });
  } catch {
    return NextResponse.json({ error: "Couldn't reach the worker." }, { status: 502 });
  }
}

export const POST = (req, ctx) => relay(req, "POST", ctx);
export const PUT = (req, ctx) => relay(req, "PUT", ctx);
