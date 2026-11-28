"use client";
import { useEffect, useRef } from "react";

// Starts the next video by itself after a decision; if the browser blocks sound, it starts muted instead.
export default function Player({ src, autoplay }) {
  const ref = useRef(null);
  useEffect(() => {
    const v = ref.current;
    if (!autoplay || !v) return;
    v.play().catch(() => { v.muted = true; v.play().catch(() => {}); });
  }, [autoplay, src]);
  return (
    <video ref={ref} key={src} controls playsInline preload={autoplay ? "auto" : "metadata"} src={src}>
      Your browser can't play this video. <a href={src}>Download it</a>.
    </video>
  );
}
