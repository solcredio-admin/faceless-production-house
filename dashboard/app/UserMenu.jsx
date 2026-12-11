"use client";
import { useEffect, useRef, useState } from "react";

// The only thing in the top right is the signed-in name; everything else lives in this dropdown.
export default function UserMenu({ name, children }) {
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  useEffect(() => {
    if (!open) return;
    const away = (e) => { if (!box.current?.contains(e.target)) setOpen(false); };
    const esc = (e) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("pointerdown", away);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("pointerdown", away); document.removeEventListener("keydown", esc); };
  }, [open]);
  return (
    <div className="usermenu" ref={box}>
      <button type="button" className="user-btn" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)}>{name}</button>
      {open && <div className="menu" role="menu" onClick={(e) => { if (e.target.closest("a")) setOpen(false); }}>{children}</div>}
    </div>
  );
}
