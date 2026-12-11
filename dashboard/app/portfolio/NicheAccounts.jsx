"use client";
import Link from "next/link";
import { useSend } from "../niches/Niches";

const NAME = { youtube: "YouTube", tiktok: "TikTok", instagram: "Instagram", facebook: "Facebook", dryrun: "Test (dry run)" };
const STATUS = { active: ["s-active", "Publishing"], connected: ["s-hold", "Connected, off"], pending: ["s-todo", "Pending token"] };

export default function NicheAccounts({ niche }) {
  const [send, error] = useSend();
  async function add(e) {
    e.preventDefault();
    const form = e.currentTarget, f = new FormData(form);
    if (await send("/api/accounts", "POST", { channel_id: niche.id, platform: f.get("platform"), label: f.get("handle") })) form.reset();
  }
  return (
    <>
      <h3>Accounts</h3>
      {niche.accounts.length ? (
        <ul className="plain small">
          {niche.accounts.map((a) => (
            <li key={a.id}>
              {NAME[a.platform]}{a.handle ? `, ${a.handle}` : ""} <span className={`status ${STATUS[a.status][0]}`}>{STATUS[a.status][1]}</span>
              {a.status === "pending" && a.platform === "youtube" && (
                <span className="note"> import the token: <code>python3 scripts/youtube_auth.py {a.credential_ref.replace("youtube-", "")}</code></span>
              )}
            </li>
          ))}
        </ul>
      ) : <p className="note">No accounts yet.</p>}
      <form className="inline-form" onSubmit={add}>
        <label className="field">Platform
          <select name="platform">{Object.entries(NAME).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
        </label>
        <label className="field">Handle<input name="handle" required maxLength={60} placeholder="@yourchannel" /></label>
        <button className="btn ghost">Add account</button>
      </form>
      <p className="note">Turn publishing on and off on the <Link href="/accounts">Accounts</Link> page.</p>
      {error && <p className="error" role="alert">{error}</p>}
    </>
  );
}
