"use client";
import { useEffect, useState } from "react";

// Off: the server renders and the Mac is left alone. A job running on the Mac is handed back to the server.
export default function MacToggle() {
  const [state, setState] = useState(null);
  const [failed, setFailed] = useState(false);

  async function call(options) {
    try {
      const res = await fetch("/api/mac-render", { cache: "no-store", ...options });
      if (!res.ok) throw new Error();
      setState(await res.json());
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }
  useEffect(() => {
    call();
    const timer = setInterval(() => call(), 20000);
    return () => clearInterval(timer);
  }, []);

  const note = !state ? "checking" : failed ? "not saved" : !state.enabled ? ("off") : state.online ? (state.busy ? "working" : "on") : "away";
  return (
    <button type="button" role="switch" aria-checked={!!state?.enabled} disabled={!state} aria-label={`Mac renderer: ${note}`} className="mac-toggle"
      title={state?.enabled ? "Mac renderer is on. Turn off when you need your Mac." : "Mac renderer is off. Turn on to let your Mac render with Blender."}
      onClick={() => state && call({ method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ enabled: !state?.enabled }) })}>
      <span className="dot" aria-hidden="true" />Mac: {note}
    </button>
  );
}
