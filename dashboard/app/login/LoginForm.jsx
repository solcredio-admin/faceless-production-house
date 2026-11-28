"use client";
import { useState } from "react";

export default function LoginForm({ next }) {
  const [state, setState] = useState({ busy: false, error: null });
  async function submit(e) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setState({ busy: true, error: null });
    const res = await fetch("/api/auth/login", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: f.get("username"), password: f.get("password"), next }),
    });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) return setState({ busy: false, error: body.error || "Sign-in failed." });
    window.location.assign(body.next || "/");
  }
  return (
    <form className="panel auth-form" onSubmit={submit}>
      <label className="field">Username<input name="username" autoComplete="username" required autoCapitalize="none" spellCheck="false" /></label>
      <label className="field">Password<input name="password" type="password" autoComplete="current-password" required /></label>
      {state.error && <p className="error" role="alert">{state.error}</p>}
      <button className="btn" disabled={state.busy}>{state.busy ? "Signing in…" : "Sign in"}</button>
    </form>
  );
}
