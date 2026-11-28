"use client";

export default function SignOut() {
  async function out() {
    await fetch("/api/auth/logout", { method: "POST" });
    window.location.assign("/login");
  }
  return <button className="link" onClick={out}>Sign out</button>;
}
