"use client";
import { useEffect, useState } from "react";
import { ChannelControls, DeployChannel } from "./ChannelForms";

const NAME = { youtube: "YouTube", tiktok: "TikTok", instagram: "Instagram", facebook: "Facebook", dryrun: "Test (dry run)" };

export default function Accounts({ initial, niches, styles, connected, error: firstError }) {
  const [data, setData] = useState(initial);
  useEffect(() => setData(initial), [initial]);   // a channel deployed above shows up in the lists below
  const [error, setError] = useState(firstError);
  const [notice, setNotice] = useState(connected ? `Connected ${connected}. Turn publishing on when you're ready.` : null);

  async function call(path, method, body) {
    setError(null); setNotice(null);
    const res = await fetch(`/api/accounts${path}`, { method, headers: { "Content-Type": "application/json" }, body: body && JSON.stringify(body) });
    const out = await res.json().catch(() => ({}));
    if (!res.ok) { setError(out.error || "That didn't work."); return null; }
    setData(await fetch("/api/accounts").then((r) => r.json()));
    return out;
  }
  async function add(e) {
    e.preventDefault();
    const f = new FormData(e.currentTarget), form = e.currentTarget;
    if (await call("", "POST", { channel_id: f.get("channel"), platform: f.get("platform"), label: f.get("label") })) form.reset();
  }
  async function keys(e, platform) {
    e.preventDefault();
    const f = new FormData(e.currentTarget), form = e.currentTarget;
    if (await call(`/apps/${platform}`, "PUT", { client_id: f.get("client_id"), client_secret: f.get("client_secret") })) { form.reset(); setNotice(`${NAME[platform]} app keys saved.`); }
  }
  async function connect(a) {
    const home = new URL(data.redirect_uri);   // the login cookie is per address, so sign-in must start where the platform returns
    if (window.location.origin !== home.origin) {
      if (confirm(`Accounts can only be connected from ${home.host}. Open it now? Sign in there if asked, then press the button again.`)) window.location.assign(`${home.origin}/accounts`);
      return;
    }
    const out = await call(`/${a.id}/connect`, "POST", {});
    if (out?.url) window.location.assign(out.url);
  }

  const byChannel = data.channels.map((ch) => ({ ...ch, accounts: data.accounts.filter((a) => a.channel_id === ch.id) }));
  return (
    <>
      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p className="ok-note" role="status">{notice}</p>}

      <section>
        <h2>Channels</h2>
        <ul className="rows">
          {niches.map((n) => (
            <li key={n.id} className="acc-row">
              <span className="acc-name">{n.name} <span className="note">{n.id}{n.description ? ` · ${n.description}` : ""}</span></span>
              <span className={`status ${n.status === "active" ? "s-active" : n.status === "paused" ? "s-blocked" : "s-todo"}`}>{n.status}</span>
              <span className="acc-actions"><ChannelControls niche={n} styles={styles} /></span>
            </li>
          ))}
        </ul>
        <DeployChannel styles={styles} />
      </section>

      <section>
        <h2>Add an account</h2>
        <form className="inline-form" onSubmit={add}>
          <label className="field">Channel
            <select name="channel" required>{data.channels.map((c) => <option key={c.id} value={c.id}>{c.id} {c.name}</option>)}</select>
          </label>
          <label className="field">Platform
            <select name="platform" required>{Object.entries(NAME).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
          </label>
          <label className="field">Name (optional)
            <input name="label" maxLength={60} placeholder="e.g. Scale of Things main" />
          </label>
          <button className="btn">Add account</button>
        </form>
      </section>

      <section>
        <h2>Accounts</h2>
        {byChannel.map((ch) => (
          <div key={ch.id} className="acc-channel">
            <h3>{ch.id} {ch.name}</h3>
            {ch.accounts.length ? (
              <ul className="rows">
                {ch.accounts.map((a) => (
                  <li key={a.id} className="acc-row">
                    <span className="acc-name">{NAME[a.platform]}{a.label ? `, ${a.label}` : ""}{a.title ? <span className="note"> {a.title}</span> : null}</span>
                    <span className={`status ${a.enabled ? "s-active" : a.connected ? "s-hold" : "s-todo"}`}>
                      {a.enabled ? "Publishing" : !a.ready ? "Waiting for platform approval" : a.connected ? "Connected, off" : "Not connected"}
                    </span>
                    <span className="acc-actions">
                      {a.ready && a.platform !== "dryrun" && <button className="link" onClick={() => connect(a)}>{a.connected ? "Reconnect" : "Connect"}</button>}
                      {["youtube", "tiktok", "instagram"].includes(a.platform) && a.connected && (
                        <label className="sr-label">Privacy
                          <select value={a.privacy || "private"} onChange={(e) => call(`/${a.id}`, "PATCH", { privacy: e.target.value })}>
                            <option value="private">Private</option><option value="unlisted">Unlisted</option><option value="public">Public</option>
                          </select>
                        </label>
                      )}
                      {a.ready && a.connected && <button className="link" onClick={() => call(`/${a.id}`, "PATCH", { enabled: !a.enabled })}>{a.enabled ? "Turn off" : "Turn on"}</button>}
                      <button className="link" onClick={() => confirm(`Remove ${NAME[a.platform]}${a.label ? `, ${a.label}` : ""} from ${ch.id}?${a.publications ? " Videos already posted stay online, but their numbers stop updating and anything still scheduled for it is cancelled." : ""}`) && call(`/${a.id}`, "DELETE")}>Remove</button>
                    </span>
                  </li>
                ))}
              </ul>
            ) : <p className="note">No accounts yet.</p>}
          </div>
        ))}
      </section>

      <section>
        <h2>Platform apps</h2>
        <p className="note">Each platform needs one app (keys saved once, for every account). Keys are stored on the server only and never shown again.</p>
        <p className="note">Redirect URI to register with the platform: <code>{data.redirect_uri}</code></p>
        <ul className="rows">
          {Object.entries(data.apps).filter(([p]) => p !== "dryrun").map(([p, app]) => (
            <li key={p} className="app-row">
              <div>
                <strong>{NAME[p]}</strong> <span className={`status ${app.keys ? "s-active" : "s-todo"}`}>{app.keys ? "Keys saved" : "No keys"}</span>
                <p className="note">{app.setup}</p>
              </div>
              <form className="inline-form" onSubmit={(e) => keys(e, p)}>
                <label className="field">Client ID<input name="client_id" required autoComplete="off" /></label>
                <label className="field">Client secret<input name="client_secret" type="password" required autoComplete="new-password" /></label>
                <button className="btn ghost">{app.keys ? "Replace keys" : "Save keys"}</button>
              </form>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}
