"use client";
import { useEffect } from "react";
import { useRouter } from "next/navigation";

// While a video is being made or re-made, reload the page data every few seconds so the log and the step stay live.
export default function AutoRefresh({ active, every = 5000 }) {
  const router = useRouter();
  useEffect(() => {
    if (!active) return;
    const t = setInterval(() => router.refresh(), every);
    return () => clearInterval(t);
  }, [active, every, router]);
  return null;
}
