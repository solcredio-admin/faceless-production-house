"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";

async function post(url, body) {
  const res = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const out = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(out.error || "That didn't work.");
  return out;
}

function Draft({ d }) {
  const router = useRouter();
  const [tags, setTags] = useState("");
  const [suits, setSuits] = useState("");
  const [s, setS] = useState({ busy: false, error: null });
  async function act(kind) {
    setS({ busy: true, error: null });
    try {
      await post(`/api/styles/${d.id}/${kind}`, kind === "approve" ? { tags: tags.split(",").map((t) => t.trim().toLowerCase()).filter(Boolean), suits } : {});
      router.refresh();
    } catch (e) { setS({ busy: false, error: e.message }); }
  }
  return (
    <section className="panel">
      <h2>{d.id}</h2>
      <pre className="desc">{d.analysis}</pre>
      <label className="field">Which topics does this look suit? (one line)
        <input value={suits} maxLength={200} onChange={(e) => setSuits(e.target.value)} placeholder="e.g. fast explainers about money and tech" />
      </label>
      <label className="field">Tags (comma separated, lowercase)
        <input value={tags} onChange={(e) => setTags(e.target.value)} placeholder="e.g. punchy, finance" />
      </label>
      {s.error && <p className="error" role="alert">{s.error}</p>}
      <button className="btn" type="button" disabled={s.busy || suits.trim().length < 10 || !tags.trim()} onClick={() => act("approve")}>Approve this style</button>{" "}
      <button className="chip" type="button" disabled={s.busy} onClick={() => act("discard")}>Discard</button>
      <p className="note">Once approved it appears in the style list for each channel. If the Mac renderer is on, update the Mac worker (pull and restart it) before using a new style there.</p>
    </section>
  );
}

export default function StyleFromLink({ drafts, jobs }) {
  const router = useRouter();
  const [url, setUrl] = useState("");
  const [rights, setRights] = useState(false);
  const [s, setS] = useState({ busy: false, error: null });
  const waiting = jobs.some((j) => ["queued", "running"].includes(j.status));
  useEffect(() => {  // while one is being analysed, reload the list every few seconds
    if (!waiting) return;
    const t = setInterval(() => router.refresh(), 5000);
    return () => clearInterval(t);
  }, [waiting, router]);

  // A file instead of a link: sent in 8 MB pieces (the proxy's body limit), then analysed like a downloaded video.
  async function sendFile(file) {
    setS({ busy: true, error: null });
    try {
      const made = await post("/api/styles/file", { name: file.name, size: file.size, rights });
      for (let at = 0; at < file.size; at += made.chunk) {
        const res = await fetch(`/api/styles/file/${made.style_id}?offset=${at}`, { method: "PUT", body: file.slice(at, at + made.chunk) });
        if (!res.ok) throw new Error((await res.json().catch(() => ({}))).error || "The upload failed.");
      }
      await post(`/api/styles/file/${made.style_id}/finish`, {});
      setRights(false); setS({ busy: false, error: null }); router.refresh();
    } catch (err) { setS({ busy: false, error: err.message }); }
  }

  async function start(e) {
    e.preventDefault();
    setS({ busy: true, error: null });
    try { await post("/api/styles", { url: url.trim(), rights }); setUrl(""); setRights(false); setS({ busy: false, error: null }); router.refresh(); }
    catch (err) { setS({ busy: false, error: err.message }); }
  }
  return (
    <>
      <form className="panel" onSubmit={start}>
        <label className="field">Video link (public, up to 2.5 minutes)
          <input type="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://" />
        </label>
        <label className="field"><span><input type="checkbox" checked={rights} onChange={(e) => setRights(e.target.checked)} /> I may analyse this video. Only measurements are kept, never its footage, words or faces.</span></label>
        {s.error && <p className="error" role="alert">{s.error}</p>}
        <button className="btn" disabled={s.busy || !rights || !url.trim()}>{s.busy ? "Starting…" : "Measure this video"}</button>
        <label className="field">Or choose a video file (mp4, mov, webm or mkv, up to 150 MB and 2.5 minutes)
          <input type="file" accept=".mp4,.mov,.webm,.mkv,video/*" disabled={s.busy || !rights}
            onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) sendFile(f); }} />
        </label>
        {!rights && <p className="note">Tick the box first to enable the file picker.</p>}
      </form>
      {jobs.length > 0 && (
        <section className="panel">
          <h2>Recent analyses</h2>
          <ul className="plain small">
            {jobs.map((j) => <li key={j.id}>{j.style_id}: {j.status}{j.error ? ` (${j.error.slice(0, 200)})` : ""}</li>)}
          </ul>
        </section>
      )}
      {drafts.map((d) => <Draft key={d.id} d={d} />)}
    </>
  );
}
