import { worker } from "../../../../lib/worker";

export async function POST(request, { params }) {
  const { id } = await params;
  const body = await request.json();
  try {
    return Response.json(await worker(`/productions/${encodeURIComponent(id)}/review`, { method: "POST", body: JSON.stringify(body) }));
  } catch (e) {
    return Response.json({ error: e.message }, { status: e.status || 502 });
  }
}
