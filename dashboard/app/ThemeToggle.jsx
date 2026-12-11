"use client";

export default function ThemeToggle() {
  function toggle() {
    const root = document.documentElement;
    const now = root.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
    const next = now === "dark" ? "light" : "dark";
    root.dataset.theme = next;
    document.cookie = `theme=${next}; path=/; max-age=31536000; samesite=lax`;   // read by the layout, so pages load in the right theme
  }
  return <button type="button" className="link theme" onClick={toggle} aria-label="Switch between light and dark theme" title="Light / dark">◐</button>;
}
