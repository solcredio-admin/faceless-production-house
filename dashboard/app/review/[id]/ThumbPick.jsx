"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";

// Choose the thumbnail (cover) for the upload: the frame you paused on, one of several frames, or your own picture.
export default function ThumbPick({ id, canUpload }) {
  const router = useRouter();
  const [s, setS] = useState({ busy: false, error: null, done: false });
  const [frames, setFrames] = useState(null);

  async function send(url, init, then) {
    setS({ busy: true, error: null, done: false });
    const res = await fetch(url, init);
    const body = await res.json().catch(() => ({}));
    if (!res.ok) return setS({ busy: false, error: body.error || "Couldn't change the thumbnail.", done: false });
    then?.(body);
    setS({ busy: false, error: null, done: true });
    router.refresh();
  }
  const pick = (at) => send(`/api/review/${id}/thumbnail`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ at_s: at }) }, () => setFrames(null));
  const here = () => pick(document.querySelector(".player video")?.currentTime ?? 0);
  const load = () => send(`/api/review/${id}/frames`, {}, (b) => { setFrames(b.frames); }).then(() => setS((x) => ({ ...x, done: false })));
  const upload = (file) => send(`/api/review/${id}/thumbnail-upload`, { method: "PUT", body: file });

  return (
    <div className="thumb-pick">
      <div className="chips">
        <button type="button" className="chip" disabled={s.busy} onClick={here}>Use this frame</button>
        <button type="button" className="chip" disabled={s.busy} onClick={load}>Choose from frames</button>
        {canUpload && (
          <label className="chip">Upload your own
            <input type="file" accept="image/png,image/jpeg" hidden onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) upload(f); }} />
          </label>
        )}
      </div>
      {frames && (
        <div className="frame-grid">
          {frames.map((f) => (
            <button type="button" key={f.at_s} className="frame" disabled={s.busy} onClick={() => pick(f.at_s)} aria-label={`Use the frame at ${f.at_s} seconds`}>
              <img src={f.data} alt="" />
            </button>
          ))}
        </div>
      )}
      {s.error && <p className="error" role="alert">{s.error}</p>}
      {s.done && <p className="note" role="status">Thumbnail changed.</p>}
    </div>
  );
}
