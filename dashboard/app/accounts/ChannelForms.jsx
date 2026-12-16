"use client";
import { useState } from "react";
import { useSend } from "../useSend";

// Deploy a new channel (niche) in place, no separate tab.
export function DeployChannel({ styles }) {
  const [send, error] = useSend();
  const [open, setOpen] = useState(false);
  async function create(e) {
    e.preventDefault();
    const form = e.currentTarget;
    if (await send("/api/niches", "POST", Object.fromEntries(new FormData(form)))) { form.reset(); setOpen(false); }
  }
  if (!open) return <button className="btn" onClick={() => setOpen(true)}>Deploy new channel</button>;
  return (
    <form className="panel inline-form" onSubmit={create}>
      <label className="field">Name<input name="name" required minLength={2} maxLength={60} /></label>
      <label className="field">Description<input name="description" maxLength={500} /></label>
      <label className="field">Default style<select name="default_style">{styles.map((s) => <option key={s} value={s}>{s}</option>)}</select></label>
      <label className="field">Language<input name="language" defaultValue="en" pattern="[a-z]{2,3}" size={4} required /></label>
      <button className="btn">Deploy</button>
      <button type="button" className="link" onClick={() => setOpen(false)}>Cancel</button>
      {error && <p className="error" role="alert">{error}</p>}
    </form>
  );
}

// How this niche writes captions: search keyword phrases, hashtags, and sample titles to write like. Empty = unchanged.
function CaptionRules({ niche, patch }) {
  const r = niche.caption_rules || {};
  const [keywords, setKeywords] = useState(r.keywords ?? 0);
  const [hashtags, setHashtags] = useState(r.hashtags ?? true);
  const [samples, setSamples] = useState((r.samples || []).join("\n"));
  return (
    <details className="caption-rules">
      <summary>Caption rules</summary>
      <label className="field">Search keyword phrases per video (0 = off)
        <input type="number" min="0" max="15" value={keywords} onChange={(e) => setKeywords(Number(e.target.value))} />
      </label>
      <label className="field"><span><input type="checkbox" checked={hashtags} onChange={(e) => setHashtags(e.target.checked)} /> Add hashtags</span></label>
      <label className="field">Sample titles to write like (one per line, up to 10)
        <textarea rows={4} value={samples} onChange={(e) => setSamples(e.target.value)} />
      </label>
      <button type="button" className="btn" onClick={() => patch({ caption_rules: { keywords, hashtags, samples: samples.split("\n").map((x) => x.trim()).filter(Boolean).slice(0, 10) } })}>Save caption rules</button>
    </details>
  );
}

// Style, rename, pause and resume for one channel.
export function ChannelControls({ niche, styles }) {
  const [send, error] = useSend();
  const patch = (body) => send(`/api/niches/${niche.id}`, "PATCH", body);
  return (
    <div className="inline-form">
      <label className="sr-label">Style
        <select value={niche.default_style} onChange={(e) => patch({ default_style: e.target.value })}>{styles.map((s) => <option key={s} value={s}>{s}</option>)}</select>
      </label>
      <button className="link" onClick={() => { const name = prompt("New name", niche.name); if (name && name !== niche.name) patch({ name }); }}>Rename</button>
      <button className="link" onClick={() => patch({ status: niche.status === "paused" ? "active" : "paused" })}>{niche.status === "paused" ? "Resume" : "Pause"}</button>
      <CaptionRules niche={niche} patch={patch} />
      {error && <p className="error" role="alert">{error}</p>}
    </div>
  );
}
