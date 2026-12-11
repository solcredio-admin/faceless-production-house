"use client";
import { useEffect, useRef, useState } from "react";

// The only thing in the top right is the signed-in name; everything else lives in this dropdown.
export default function UserMenu({ name, children, label, id = "user-menu", side = "right" }) {
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  useEffect(() => {
    if (!open) return;
    const away = (e) => { if (!box.current?.contains(e.target)) setOpen(false); };
    const esc = (e) => { if (e.key === "Escape") { setOpen(false); box.current?.querySelector("button")?.focus(); } };
    document.addEventListener("pointerdown", away);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("pointerdown", away); document.removeEventListener("keydown", esc); };
  }, [open]);
  return (
    <div className={`usermenu ${side}`} ref={box}>
      <button type="button" className="user-btn" aria-expanded={open} aria-controls={id} aria-label={label} onClick={() => setOpen(!open)}>{name}</button>
      {/* stays mounted so the Mac toggle keeps its state instead of vanishing and refetching on every open */}
      <div className={`menu ${side}`} id={id} hidden={!open} onClick={(e) => { if (e.target.closest("a")) setOpen(false); }}>{children}</div>
    </div>
  );
}
