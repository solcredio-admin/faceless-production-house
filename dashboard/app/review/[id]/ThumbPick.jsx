"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";

// Pause the video on the frame you like and use it as the thumbnail (cover) for the upload.
export default function ThumbPick({ id }) {
  const router = useRouter();
  const [s, setS] = useState({ busy: false, error: null, done: false });
  async function pick() {
    const t = document.querySelector(".player video")?.currentTime ?? 0;
    setS({ busy: true, error: null, done: false });
    const res = await fetch(`/api/review/${id}/thumbnail`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ at_s: t }) });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) return setS({ busy: false, error: body.error || "Couldn't change the thumbnail.", done: false });
    setS({ busy: false, error: null, done: true });
    router.refresh();
  }
  return (
    <div>
      <button type="button" className="chip" disabled={s.busy} onClick={pick}>{s.busy ? "Saving…" : "Use this frame as the thumbnail"}</button>
      {s.error && <p className="error" role="alert">{s.error}</p>}
      {s.done && <p className="note" role="status">Thumbnail changed.</p>}
    </div>
  );
}
