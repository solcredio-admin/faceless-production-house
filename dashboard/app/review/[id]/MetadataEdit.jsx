"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";

export default function MetadataEdit({ id, title, description, generated }) {
  const router = useRouter();
  const [message, setMessage] = useState(null);
  async function save(e) {
    e.preventDefault();
    const res = await fetch(`/api/review/${id}/metadata`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(Object.fromEntries(new FormData(e.currentTarget))),
    });
    const out = await res.json().catch(() => ({}));
    setMessage(res.ok ? "Saved. Approval now applies to this text." : out.error || "Couldn't save.");
    if (res.ok) router.refresh();
  }
  return (
    <form onSubmit={save} className="review-form">
      <p className="note">{generated ? "Generated: check and edit before you approve." : "Edited by you."}</p>
      <label className="field">Title<input name="title" defaultValue={title} required maxLength={100} /></label>
      <label className="field">Description<textarea name="description" defaultValue={description} rows={6} maxLength={4900} /></label>
      <button className="btn ghost">Save title and description</button>
      <p className="note" role="status">{message}</p>
    </form>
  );
}
