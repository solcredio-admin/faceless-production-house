import { Geist } from "next/font/google";
import Link from "next/link";
import { cookies } from "next/headers";
import { currentUser, isPublicHost } from "../lib/session";
import MacToggle from "./MacToggle";
import NavLink from "./NavLink";
import SignOut from "./SignOut";
import Logo from "./Logo";
import ThemeToggle, { ThemeHotkey } from "./ThemeToggle";
import UserMenu from "./UserMenu";
import UploadDock from "./UploadDock";
import { worker } from "../lib/worker";
import "./globals.css";

const sans = Geist({ subsets: ["latin"], weight: ["400", "500", "600"], variable: "--font-sans" });

export const metadata = { title: { default: "Faceless Production House", template: "%s, Faceless Production House" } };

export default async function RootLayout({ children }) {
  const user = await currentUser();
  const admin = user?.role === "admin" && !(await isPublicHost());
  let dock = null;
  if (admin) {
    try {
      const [{ niches }, files] = await Promise.all([worker("/niches"), worker("/inbox")]);
      dock = { niches, inbox: files.filter((f) => f.status === "inbox") };
    } catch {}   // worker down: no dock, the pages show their own error
  }
  const theme = (await cookies()).get("theme")?.value;
  return (
    <html lang="en" className={sans.variable} data-theme={theme === "dark" || theme === "light" ? theme : undefined} suppressHydrationWarning>
      <body>
        <ThemeHotkey />
        <a className="skip" href="#content">Skip to content</a>
        <header className="top">
          <nav className="corner left" aria-label="Sections">
            {admin && <NavLink href="/portfolio">Overview</NavLink>}
            {admin && <NavLink href="/accounts">Accounts</NavLink>}
            {admin && <NavLink href="/styles">Styles</NavLink>}
            {user && <NavLink href="/review">Review</NavLink>}
          </nav>
          {user && (
            <div className="nav-drop">
              <UserMenu id="nav-menu" side="left" label="Sections" name={<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><path d="M3 6l5 5 5-5" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" /></svg>}>
                {admin && <NavLink href="/portfolio">Overview</NavLink>}
                {admin && <NavLink href="/accounts">Accounts</NavLink>}
                {admin && <NavLink href="/styles">Styles</NavLink>}
                <NavLink href="/review">Review</NavLink>
              </UserMenu>
            </div>
          )}
          <Link href={admin ? "/" : "/review"} className="mark" aria-label="Faceless Production House, home"><Logo /></Link>
          <nav className="corner right" aria-label="Account">
            {user && (
              <UserMenu name={user.username}>
                <NavLink href="/account">Account settings</NavLink>
                {admin && <NavLink href="/users">User management</NavLink>}
                {admin && <NavLink href="/build">Build progress</NavLink>}
                {admin && <MacToggle />}
                <ThemeToggle />
                <SignOut />
              </UserMenu>
            )}
          </nav>
        </header>
        <div id="content">{children}</div>
        {dock && <UploadDock {...dock} />}
        <footer className="foot">
          <span>Faceless video studio, run by bots</span>
          <span><Link href="/privacy">Privacy</Link> · <Link href="/terms">Terms</Link></span>
        </footer>
      </body>
    </html>
  );
}
