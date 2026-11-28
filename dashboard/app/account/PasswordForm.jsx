"use client";
import { useState } from "react";

export default function PasswordForm() {
  const [state, setState] = useState({ busy: false, error: null, done: false });
  async function submit(e) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    if (f.get("next") !== f.get("again")) return setState({ busy: false, error: "The two new passwords don't match.", done: false });
    setState({ busy: true, error: null, done: false });
    const res = await fetch("/api/auth/password", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ current: f.get("current"), next: f.get("next") }),
    });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) return setState({ busy: false, error: body.error || "Couldn't change the password.", done: false });
    setState({ busy: false, error: null, done: true });
    e.currentTarget.reset();
  }
  return (
    <form className="panel auth-form" onSubmit={submit}>
      <h2>Change password</h2>
      <label className="field">Current password<input name="current" type="password" autoComplete="current-password" required /></label>
      <label className="field">New password (12+ characters)<input name="next" type="password" autoComplete="new-password" minLength={12} required /></label>
      <label className="field">New password again<input name="again" type="password" autoComplete="new-password" minLength={12} required /></label>
      {state.error && <p className="error" role="alert">{state.error}</p>}
      {state.done && <p className="note" role="status">Password changed. Your other sessions were signed out. <a href="/review">Go to review</a></p>}
      <button className="btn" disabled={state.busy}>{state.busy ? "Saving…" : "Change password"}</button>
    </form>
  );
}
