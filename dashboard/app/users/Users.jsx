"use client";
import { useState } from "react";

const ROLE = { admin: "Admin", reviewer: "Reviewer" };

export default function Users({ initial, me }) {
  const [users, setUsers] = useState(initial);
  const [secret, setSecret] = useState(null);   // a temporary password, shown once
  const [error, setError] = useState(null);

  async function refresh() {
    setUsers(await fetch("/api/users").then((r) => r.json()));
  }
  async function call(url, method, body) {
    setError(null);
    const res = await fetch(url, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) { setError(data.error || "That didn't work."); return null; }
    await refresh();
    return data;
  }
  async function create(e) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const d = await call("/api/users", "POST", { username: f.get("username"), role: f.get("role") });
    if (d) { setSecret({ username: d.username, password: d.temporary_password }); e.currentTarget.reset(); }
  }
  async function reset(u) {
    const d = await call(`/api/users/${u.id}`, "PATCH", { reset_password: true });
    if (d) setSecret({ username: u.username, password: d.temporary_password });
  }

  return (
    <>
      {secret && (
        <section className="panel waiting-note" role="status">
          <h2>Temporary password for {secret.username}</h2>
          <p><code className="secret">{secret.password}</code></p>
          <p className="note">Shown once. Send it privately (not in a group chat); they must change it at first sign-in.</p>
          <button className="btn" onClick={() => setSecret(null)}>I've saved it</button>
        </section>
      )}
      {error && <p className="error" role="alert">{error}</p>}
      <form className="panel user-form" onSubmit={create}>
        <h2>Add a user</h2>
        <label className="field">Username<input name="username" required pattern="[a-z0-9._-]{3,32}" title="3–32 lowercase letters, digits, dot, dash or underscore" autoCapitalize="none" spellCheck="false" /></label>
        <label className="field">Role
          <select name="role" defaultValue="reviewer"><option value="reviewer">Reviewer (Review tab only)</option><option value="admin">Admin (everything, tailnet only)</option></select>
        </label>
        <button className="btn">Add user</button>
      </form>
      <table className="users">
        <thead><tr><th>User</th><th>Role</th><th>Status</th><th>Last sign-in</th><th><span className="sr-only">Actions</span></th></tr></thead>
        <tbody>
          {users.map((u) => (
            <tr key={u.id}>
              <td>{u.username}{u.username === me ? " (you)" : ""}</td>
              <td>
                <select aria-label={`Role for ${u.username}`} value={u.role} onChange={(e) => call(`/api/users/${u.id}`, "PATCH", { role: e.target.value })}>
                  {Object.entries(ROLE).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select>
              </td>
              <td>{u.active ? (u.must_change ? "Must change password" : "Active") : "Disabled"}</td>
              <td>{u.last_login ? new Date(u.last_login).toLocaleString() : "Never"}</td>
              <td className="actions">
                <button className="link" onClick={() => reset(u)}>Reset password</button>
                <button className="link" onClick={() => call(`/api/users/${u.id}`, "PATCH", { active: !u.active })}>{u.active ? "Disable" : "Enable"}</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}
