"use client";
import { useEffect } from "react";

// The new theme spreads out as a circle from the sun/moon spot of the home sky while the sun or moon rises there.
function toggle() {
  const root = document.documentElement;
  const now = root.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  const next = now === "dark" ? "light" : "dark";
  const apply = () => {
    root.dataset.theme = next;
    document.cookie = `theme=${next}; path=/; max-age=31536000; samesite=lax`;   // read by the layout, so pages load in the right theme
  };
  if (!document.startViewTransition || matchMedia("(prefers-reduced-motion: reduce)").matches) return apply();
  const x = innerWidth * 0.8, y = innerHeight * 0.12;
  const r = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
  document.startViewTransition(() => {
    apply();
    const orb = document.createElement("div");
    orb.className = `orb ${next === "dark" ? "moon" : "sun"}`;
    orb.addEventListener("animationend", () => orb.remove());
    document.body.append(orb);
  }).ready.then(() => root.animate(
    { clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${r}px at ${x}px ${y}px)`] },
    { duration: 1100, easing: "ease-in-out", pseudoElement: "::view-transition-new(root)" },
  ));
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
