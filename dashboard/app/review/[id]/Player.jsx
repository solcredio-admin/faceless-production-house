"use client";
import { useEffect, useRef, useState } from "react";

// Starts the next video by itself after a decision; if the browser blocks sound, it starts muted instead.
export default function Player({ src, autoplay, vertical }) {
  const ref = useRef(null);
  const [zone, setZone] = useState(false);
  useEffect(() => {
    const v = ref.current;
    if (!autoplay || !v) return;
    v.play().catch(() => { v.muted = true; v.play().catch(() => {}); });
  }, [autoplay, src]);
  return (
    <>
      <div className="player-frame">
        <video ref={ref} key={src} controls playsInline preload={autoplay ? "auto" : "metadata"} src={src}>
          Your browser can't play this video. <a href={src}>Download it</a>.
        </video>
        {zone && <div className="safe-zone" aria-hidden="true"><span>Buttons and caption area</span></div>}
      </div>
      {vertical && <button type="button" className="chip" aria-pressed={zone} onClick={() => setZone((z) => !z)}>Phone safe zone</button>}
    </>
  );
}
