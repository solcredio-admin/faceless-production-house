"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";

export function useSend() {
  const router = useRouter();
  const [error, setError] = useState(null);
  async function send(url, method, body) {
    setError(null);
    const res = await fetch(url, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const out = await res.json().catch(() => ({}));
    if (!res.ok) { setError(out.error || "That didn't work."); return false; }
    router.refresh();
    return true;
  }
  return [send, error];
}

export default function Niches({ niches, styles }) {
  const [send, error] = useSend();
  const options = styles.map((s) => <option key={s} value={s}>{s}</option>);
  async function create(e) {
    e.preventDefault();
    const form = e.currentTarget;
    if (await send("/api/niches", "POST", Object.fromEntries(new FormData(form)))) form.reset();
  }
  function rename(n) {
    const name = prompt("New name", n.name);
    if (name && name !== n.name) send(`/api/niches/${n.id}`, "PATCH", { name });
  }
  return (
    <>
      {error && <p className="error" role="alert">{error}</p>}
      <section>
        <h2>New niche</h2>
        <form className="inline-form" onSubmit={create}>
          <label className="field">Name<input name="name" required minLength={2} maxLength={60} /></label>
          <label className="field">Description<input name="description" maxLength={500} /></label>
          <label className="field">Default style<select name="default_style">{options}</select></label>
          <label className="field">Language<input name="language" defaultValue="en" pattern="[a-z]{2,3}" size={4} required /></label>
          <button className="btn">Create niche</button>
        </form>
      </section>
      <section>
        <h2>Niches</h2>
        <ul className="rows">
          {niches.map((n) => (
            <li key={n.id} className="acc-row">
              <span className="acc-name">{n.name} <span className="note">{n.id} · {n.slug}{n.description ? ` · ${n.description}` : ""}</span></span>
              <span className={`status ${n.status === "active" ? "s-active" : n.status === "paused" ? "s-blocked" : "s-todo"}`}>{n.status}</span>
              <span className="acc-actions">
                <label className="sr-label">Style
                  <select value={n.default_style} onChange={(e) => send(`/api/niches/${n.id}`, "PATCH", { default_style: e.target.value })}>{options}</select>
                </label>
                <button className="link" onClick={() => rename(n)}>Rename</button>
                {n.status === "paused"
                  ? <button className="link" onClick={() => send(`/api/niches/${n.id}`, "PATCH", { status: "active" })}>Resume</button>
                  : <button className="link" onClick={() => send(`/api/niches/${n.id}`, "PATCH", { status: "paused" })}>Pause</button>}
              </span>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}
