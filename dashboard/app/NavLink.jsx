"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";

export default function NavLink({ href, children }) {
  const path = usePathname();
  const on = href === "/" ? path === "/" : path === href || path.startsWith(`${href}/`);
  return <Link href={href} className={on ? "on" : undefined} aria-current={on ? "page" : undefined}>{children}</Link>;
}
