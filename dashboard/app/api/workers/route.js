import { worker } from "../../../lib/worker";

export const dynamic = "force-dynamic";

export async function GET() {
  try {
    return Response.json(await worker("/workers"));
  } catch (e) {
    return Response.json({ error: e.message }, { status: 502 });
  }
}
