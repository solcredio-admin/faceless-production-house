import { Geist } from "next/font/google";
import Link from "next/link";
import { cookies } from "next/headers";
import { currentUser, isPublicHost } from "../lib/session";
import MacToggle from "./MacToggle";
import NavLink from "./NavLink";
import SignOut from "./SignOut";
import Logo from "./Logo";
import ThemeToggle from "./ThemeToggle";
import "./globals.css";

const sans = Geist({ subsets: ["latin"], weight: ["400", "500", "600"], variable: "--font-sans" });

export const metadata = { title: { default: "Faceless Production House", template: "%s, Faceless Production House" } };

export default async function RootLayout({ children }) {
  const user = await currentUser();
  const admin = user?.role === "admin" && !(await isPublicHost());
  const theme = (await cookies()).get("theme")?.value;
  return (
    <html lang="en" className={sans.variable} data-theme={theme === "dark" || theme === "light" ? theme : undefined} suppressHydrationWarning>
      <body>
        <a className="skip" href="#content">Skip to content</a>
        <header className="top">
          <nav className="corner left" aria-label="Sections">
            {user && <NavLink href="/review">Review</NavLink>}
            {admin && <NavLink href="/inbox">Upload</NavLink>}
            {admin && <NavLink href="/niches">Niches</NavLink>}
            {admin && <NavLink href="/topics">Topics</NavLink>}
            {admin && <NavLink href="/portfolio">Portfolio</NavLink>}
            {admin && <NavLink href="/accounts">Accounts</NavLink>}
            {admin && <NavLink href="/reports">Reports</NavLink>}
          </nav>
          <Link href={admin ? "/" : "/review"} className="mark" aria-label="Faceless Production House, home"><Logo /></Link>
          <nav className="corner right" aria-label="Account">
            {admin && <MacToggle />}
            {admin && <NavLink href="/build">Build</NavLink>}
            {admin && <NavLink href="/users">Users</NavLink>}
            {user && <NavLink href="/account">{user.username}</NavLink>}
            {user && <SignOut />}
            <ThemeToggle />
          </nav>
        </header>
        <div id="content">{children}</div>
        <footer className="foot">
          <span>Faceless video studio, run by bots</span>
          <span><Link href="/privacy">Privacy</Link> · <Link href="/terms">Terms</Link></span>
        </footer>
      </body>
    </html>
  );
}
