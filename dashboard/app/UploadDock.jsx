"use client";
import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { json, upload } from "../lib/upload";

// Drop a file anywhere (the worker town included). Bottom-right card: progress bar, then a niche picker.
// An entry can't be closed until a niche is picked; refused files can be dismissed. Unassigned inbox files come back on reload.
export default function UploadDock({ niches, inbox }) {
  const router = useRouter();
  const [items, setItems] = useState(() => inbox.map((i) => ({ key: i.id, id: i.id, name: i.name, stage: "pick", pct: 100 })));
  const [over, setOver] = useState(false);
  const busy = useRef(false), queue = useRef([]), depth = useRef(0);
  const patch = (key, p) => setItems((all) => all.map((i) => (i.key === key ? { ...i, ...p } : i)));

  async function drain() {
    if (busy.current) return;
    busy.current = true;
    for (let file; (file = queue.current.shift());) {
      const key = `${file.name}-${Date.now()}-${Math.random()}`;
      setItems((all) => [...all, { key, name: file.name, stage: "up", pct: 0, text: "Starting" }]);
      try {
        const id = await upload(file, (text, pct) => patch(key, { text, pct }));
        patch(key, { id, stage: "pick", pct: 100 });
      } catch (e) {
        patch(key, { stage: "error", error: e.message });
      }
      router.refresh();
    }
    busy.current = false;
  }

  useEffect(() => {
    const files = (e) => [...(e.dataTransfer?.types || [])].includes("Files");
    const on = {
      dragenter: (e) => { if (files(e)) { depth.current++; setOver(true); } },
      dragover: (e) => { if (files(e)) e.preventDefault(); },
      dragleave: (e) => { if (files(e) && --depth.current <= 0) { depth.current = 0; setOver(false); } },
      drop: (e) => {
        if (!files(e)) return;
        e.preventDefault(); depth.current = 0; setOver(false);
        queue.current.push(...e.dataTransfer.files); drain();
      },
    };
    Object.entries(on).forEach(([k, f]) => window.addEventListener(k, f));
    return () => Object.entries(on).forEach(([k, f]) => window.removeEventListener(k, f));
  }, []);

  // Block closing the tab while a file still needs a niche
  useEffect(() => {
    const warn = (e) => { if (items.some((i) => i.stage !== "error")) e.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [items]);

  return (
    <>
      {over && <div className="drop-veil" aria-hidden><p>Drop to upload</p><p className="note">.mp4 or .mov of you speaking, or a .txt script</p></div>}
      {items.length > 0 && (
        <aside className="dock" aria-label="Uploads">
          {items.map((i) => <Entry key={i.key} item={i} niches={niches}
            done={() => { setItems((all) => all.filter((x) => x.key !== i.key)); router.refresh(); }} />)}
        </aside>
      )}
    </>
  );
}

function Entry({ item, niches, done }) {
  const [niche, setNiche] = useState("");
  const [state, setState] = useState({ busy: false, error: null });
  async function start(e) {
    e.preventDefault();
    setState({ busy: true, error: null });
    const out = await json(await fetch(`/api/uploads/${item.id}/assign`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ channel_id: niche }),
    }));
    if (out.ok) return done();
    const error = out.error || "Couldn't start it.";
    if (out.status === 422) {   // the file itself is unsuitable: delete it so it can't sit here forever
      await fetch(`/api/uploads/${item.id}/discard`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
      return setState({ busy: false, error, discarded: true });
    }
    setState({ busy: false, error });
  }
  return (
    <div className="dock-item">
      <p className="dock-name">{item.name}</p>
      {item.stage === "up" && (
        <>
          <div className="bar" role="progressbar" aria-valuenow={item.pct} aria-valuemin={0} aria-valuemax={100}><span className="bar-done" style={{ width: `${item.pct}%` }} /></div>
          <p className="note">{item.text} {item.pct}%</p>
        </>
      )}
      {item.stage === "pick" && !state.discarded && (
        <form className="inline-form" onSubmit={start}>
          <label className="sr-label">Niche
            <select value={niche} onChange={(e) => setNiche(e.target.value)} required>
              <option value="">Pick a niche to continue…</option>
              {niches.map((n) => <option key={n.id} value={n.id} disabled={n.status === "paused"}>{n.name}{n.status === "paused" ? " (paused)" : ""}</option>)}
            </select>
          </label>
          <button className="btn" disabled={state.busy || !niche}>{state.busy ? "Starting…" : "Start"}</button>
        </form>
      )}
      {item.stage === "error" && (
        <>
          <p className="error" role="alert">{item.error}</p>
          <button className="link" onClick={done}>Dismiss</button>
        </>
      )}
      {state.error && <p className="error" role="alert">{state.error}</p>}
      {state.discarded && <><p className="note">The file was deleted.</p><button className="link" onClick={done}>Dismiss</button></>}
    </div>
  );
}
