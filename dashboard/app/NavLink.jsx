"use client";
import Link, { useLinkStatus } from "next/link";
import { usePathname } from "next/navigation";

function LinkIndicator() {
  const { pending } = useLinkStatus();
  if (!pending) return null;
  return (
    <>
      <span className="nav-pending-dot" aria-hidden="true" />
      <span className="nav-progress-bar" aria-hidden="true" />
    </>
  );
}

export default function NavLink({ href, children, className }) {
  const path = usePathname();
  const baseHref = typeof href === "string" ? href.split("?")[0] : href;
  const on = baseHref === "/" ? path === "/" : path === baseHref || path.startsWith(`${baseHref}/`);
  const cls = [className, on ? "on" : null].filter(Boolean).join(" ") || undefined;
  return (
    <Link href={href} prefetch={true} className={cls} aria-current={on ? "page" : undefined}>
      {children}
      <LinkIndicator />
    </Link>
  );
}
