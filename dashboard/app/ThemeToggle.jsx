"use client";
import { useEffect } from "react";

// The sky cross-fades to the new theme.
function toggle() {
  const root = document.documentElement;
  const now = root.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  const next = now === "dark" ? "light" : "dark";
  const apply = () => {
    root.dataset.theme = next;
    document.cookie = `theme=${next}; path=/; max-age=31536000; samesite=lax`;   // read by the layout, so pages load in the right theme
  };
  if (!document.startViewTransition || matchMedia("(prefers-reduced-motion: reduce)").matches) return apply();
  document.startViewTransition(apply);
}

// Pressing T anywhere except while typing flips the theme.
export function ThemeHotkey() {
  useEffect(() => {
    const onKey = (e) => {
      if (e.key.toLowerCase() !== "t" || e.metaKey || e.ctrlKey || e.altKey || e.repeat) return;
      const el = e.target;
      if (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName)) return;
      toggle();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);
  return null;
}

export default function ThemeToggle() {
  return <button type="button" className="link theme" onClick={toggle} aria-keyshortcuts="T">Switch theme (T)</button>;
}
