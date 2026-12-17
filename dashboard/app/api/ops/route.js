import { NextResponse } from "next/server";
import { worker } from "../../../lib/worker";
import { sameOrigin, userFromRequest } from "../../../lib/session";

const admin = (req) => userFromRequest(req)?.role === "admin" && req.headers.get("x-fph-public") !== "1";

export async function GET(req) {
  if (!admin(req)) return NextResponse.json({ error: "Not allowed." }, { status: 403 });
  const status = new URL(req.url).searchParams.get("status") || "dead";
  if (!["dead", "failed", "queued", "running"].includes(status)) {
    return NextResponse.json({ error: "Invalid status." }, { status: 400 });
  }
  try {
    return NextResponse.json(await worker(`/jobs?status=${status}&limit=50`));
  } catch (e) {
    return NextResponse.json({ error: e.message }, { status: e.status || 502 });
  }
}

export async function POST(req) {
  if (!admin(req) || !sameOrigin(req)) return NextResponse.json({ error: "Not allowed." }, { status: 403 });
  const body = await req.json().catch(() => ({}));
  try {
    if (body.action === "feed") {
      return NextResponse.json({ queued: await worker("/pipeline/feed", { method: "POST" }) });
    }
    if (body.action === "report" && (body.kind === "daily" || body.kind === "weekly")) {
      return NextResponse.json(await worker(`/reports/${body.kind}`, { method: "POST" }));
    }
    if (body.action === "notify_test") {
      return NextResponse.json(await worker("/notify/test", { method: "POST" }));
    }
    if (body.action === "retry_job" && /^\d+$/.test(String(body.job_id || ""))) {
      return NextResponse.json(await worker(`/jobs/${body.job_id}/retry`, { method: "POST" }));
    }
    if (body.action === "reset_channel" && /^CH\d{2,}$/.test(String(body.channel_id || ""))) {
      return NextResponse.json(await worker(`/channels/${body.channel_id}/reset`, { method: "POST" }));
    }
    return NextResponse.json({ error: "Unknown action." }, { status: 400 });
  } catch (e) {
    return NextResponse.json({ error: e.message }, { status: e.status || 502 });
  }
}
