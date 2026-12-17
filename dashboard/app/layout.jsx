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
  let awaitingReview = 0;
  if (user) {
    try {
      if (admin) {
        const [{ niches }, files, waiting] = await Promise.all([
          worker("/niches"),
          worker("/inbox"),
          worker("/productions?status=awaiting_review&limit=50"),
        ]);
        dock = { niches, inbox: files.filter((f) => f.status === "inbox") };
        awaitingReview = Array.isArray(waiting) ? waiting.length : 0;
      } else {
        const waiting = await worker("/productions?status=awaiting_review&limit=50");
        awaitingReview = Array.isArray(waiting) ? waiting.length : 0;
      }
    } catch {}   // worker down: no dock/badge, the pages show their own error
  }
  const theme = (await cookies()).get("theme")?.value;
  const reviewLabel = (
    <>Review{awaitingReview > 0 && <span className="nav-badge" aria-label={`${awaitingReview} waiting`}>{awaitingReview >= 50 ? "50+" : awaitingReview}</span>}</>
  );
  return (
    <html lang="en" className={sans.variable} data-theme={theme === "dark" || theme === "light" ? theme : undefined} suppressHydrationWarning>
      <body>
        <ThemeHotkey />
        <a className="skip" href="#content">Skip to content</a>
        <header className="top">
          <nav className="corner left" aria-label="Sections">
            {admin && <NavLink href="/portfolio">Overview</NavLink>}
            {admin && <NavLink href="/trends">Trends</NavLink>}
            {admin && <NavLink href="/schedule">Schedule</NavLink>}
            {user && <NavLink href="/review">{reviewLabel}</NavLink>}
            {admin && <NavLink href="/accounts">Accounts</NavLink>}
            {admin && <NavLink href="/styles">Styles</NavLink>}
            {admin && <NavLink href="/workers">Workers</NavLink>}
          </nav>
          {user && (
            <div className="nav-drop">
              <UserMenu id="nav-menu" side="left" label="Sections" name={<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><path d="M3 6l5 5 5-5" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" /></svg>}>
                {admin && <NavLink href="/portfolio">Overview</NavLink>}
                {admin && <NavLink href="/trends">Trends</NavLink>}
                {admin && <NavLink href="/schedule">Schedule</NavLink>}
                <NavLink href="/review">{reviewLabel}</NavLink>
                {admin && <NavLink href="/accounts">Accounts</NavLink>}
                {admin && <NavLink href="/styles">Styles</NavLink>}
                {admin && <NavLink href="/workers">Workers</NavLink>}
              </UserMenu>
            </div>
          )}
          <Link href={admin ? "/" : "/review"} className="mark" aria-label="Faceless Production House, home"><Logo /></Link>
          <nav className="corner right" aria-label="Account">
            {admin && <span className="top-mac"><MacToggle /></span>}
            {user && (
              <UserMenu name={user.username}>
                <NavLink href="/account">Account settings</NavLink>
                {admin && <NavLink href="/users">User management</NavLink>}
                {admin && <NavLink href="/build">Build progress</NavLink>}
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
