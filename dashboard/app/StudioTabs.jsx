"use client";
import NavLink from "./NavLink";

const STUDIO_TABS = [
  ["/trends", "Trends"],
  ["/styles", "Styles"],
  ["/accounts", "Customization"],
];

export default function StudioTabs() {
  return (
    <nav className="tabs main studio-tabs" aria-label="Studio sections">
      {STUDIO_TABS.map(([href, label]) => (
        <NavLink key={href} href={href} className="tab">
          {label}
        </NavLink>
      ))}
    </nav>
  );
}
