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
