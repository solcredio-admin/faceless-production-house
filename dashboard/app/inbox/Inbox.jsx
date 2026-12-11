"use client";
import { useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";

const ACCEPT = [".mp4", ".mov", ".txt"];
const STATUS = { inbox: "Needs a niche", assigned: "In production", refused: "Refused", duplicate: "Refused: duplicate" };
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

async function sha256(file) {
  // shortcut: reads the whole file into memory (fine up to the 1 GB limit); hash in pieces if the limit grows
  const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

async function json(res) {
  const body = await res.json().catch(() => ({}));
  return { ok: res.ok, status: res.status, ...body };
}

// Sends the file in chunks. The server says where it is, so a dropped connection or a reload resumes.
async function upload(file, progress) {
  if (!ACCEPT.some((x) => file.name.toLowerCase().endsWith(x))) throw new Error("Only .mp4, .mov and .txt files are accepted.");
  progress("Checking the file…");
  const start = await json(await fetch("/api/uploads", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name: file.name, size: file.size, sha256: await sha256(file) }),
  }));
  if (!start.ok) throw new Error(start.error || "The upload was refused.");
  let offset = start.offset, failures = 0;
  for (;;) {
    progress(`Uploading ${Math.floor((offset / file.size) * 100)}%`);
    let res;
    try {
      res = await json(await fetch(`/api/uploads/${start.id}?offset=${offset}`, { method: "PUT", body: file.slice(offset, offset + start.chunk) }));
    } catch {
      res = { ok: false, status: 0 };
    }
    if (res.ok) {
      failures = 0;
      offset = res.offset;
      if (res.status === "receiving") continue;
      return;
    }
    if (res.status === 409 && Number.isInteger(res.offset)) { offset = res.offset; continue; }
    if (res.status && res.status < 500) throw new Error(res.error || "The upload was refused.");
    if (++failures > 30) throw new Error("The connection keeps failing. Drop the same file again to resume.");
    progress(`Connection lost, retrying at ${Math.floor((offset / file.size) * 100)}%…`);
    await wait(Math.min(1000 * failures, 10000));
  }
}

function Item({ item, niches, onError }) {
  const router = useRouter();
  const [niche, setNiche] = useState("");
  const [busy, setBusy] = useState(false);
  async function assign(e) {
    e.preventDefault();
    setBusy(true);
    onError(null);
    const out = await json(await fetch(`/api/uploads/${item.id}/assign`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ channel_id: niche }),
    }));
    setBusy(false);
    if (!out.ok) return onError(`${item.name}: ${out.error || "Couldn't start it."}`);
    router.refresh();
  }
  return (
    <li className="acc-row">
      <span className="acc-name">{item.name} <span className="note">{item.kind} · {(item.size / 1048576).toFixed(1)} MB{item.note ? ` · ${item.note}` : ""}</span></span>
      <span className={`status ${item.status === "assigned" ? "s-active" : item.status === "inbox" ? "s-hold" : "s-blocked"}`}>{STATUS[item.status]}</span>
      <span className="acc-actions">
        {item.status === "inbox" && (
          <form className="inline-form" onSubmit={assign}>
            <label className="sr-label">Niche
              <select value={niche} onChange={(e) => setNiche(e.target.value)} required>
                <option value="">Choose…</option>
                {niches.map((n) => <option key={n.id} value={n.id} disabled={n.status === "paused"}>{n.name}{n.status === "paused" ? " (paused)" : ""}</option>)}
              </select>
            </label>
            <button className="btn" disabled={busy || !niche}>{busy ? "Starting…" : "Start"}</button>
          </form>
        )}
        {item.production_id && <Link href={`/review/${item.production_id}`}>{item.production_id}</Link>}
      </span>
    </li>
  );
}

export default function Inbox({ items, niches }) {
  const router = useRouter();
  const picker = useRef(null);
  const [over, setOver] = useState(false);
  const [progress, setProgress] = useState(null);
  const [error, setError] = useState(null);

  async function send(files) {
    setError(null);
    const problems = [];
    for (const file of files) {
      try {
        await upload(file, (text) => setProgress(`${file.name}: ${text}`));
      } catch (e) {
        problems.push(`${file.name}: ${e.message}`);
      }
      router.refresh();
    }
    setProgress(null);
    setError(problems.join(" ") || null);
  }

  return (
    <>
      <div className={over ? "drop over" : "drop"} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
           onDrop={(e) => { e.preventDefault(); setOver(false); if (!progress) send([...e.dataTransfer.files]); }}>
        <p>Drop a video of yourself speaking (.mp4, .mov) or a finished script (.txt) here.</p>
        <button type="button" className="btn" disabled={!!progress} onClick={() => picker.current.click()}>Choose files</button>
        <input ref={picker} type="file" accept={ACCEPT.join(",")} multiple hidden onChange={(e) => { send([...e.target.files]); e.target.value = ""; }} />
      </div>
      <p className="note" role="status">{progress}</p>
      {error && <p className="error" role="alert">{error}</p>}
      <section>
        <h2>Inbox</h2>
        {items.length ? <ul className="rows">{items.map((i) => <Item key={i.id} item={i} niches={niches} onError={setError} />)}</ul>
          : <p className="note">Nothing here yet. Files copied into curated/inbox/ on the NAS show up within two minutes.</p>}
      </section>
    </>
  );
}
