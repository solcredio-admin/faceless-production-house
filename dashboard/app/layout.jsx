import { Barlow_Condensed, IBM_Plex_Sans } from "next/font/google";
import Link from "next/link";
import { currentUser, isPublicHost } from "../lib/session";
import SignOut from "./SignOut";
import "./globals.css";

const display = Barlow_Condensed({ subsets: ["latin"], weight: ["500", "700"], variable: "--font-display" });
const body = IBM_Plex_Sans({ subsets: ["latin"], weight: ["400", "500", "600"], variable: "--font-body" });

export const metadata = { title: "Production House build progress" };

export default async function RootLayout({ children }) {
  const user = await currentUser();
  const admin = user?.role === "admin" && !(await isPublicHost());
  return (
    <html lang="en" className={`${display.variable} ${body.variable}`}>
      <body>
        {user && (
          <nav className="site-nav" aria-label="Sections">
            {admin && <Link href="/">Build progress</Link>}
            <Link href="/review">Review videos</Link>
            {admin && <Link href="/portfolio">Portfolio</Link>}
            {admin && <Link href="/office">Worker office</Link>}
            {admin && <Link href="/reports">Reports</Link>}
            {admin && <Link href="/users">Users</Link>}
            <span className="nav-user">
              <Link href="/account">{user.username}</Link>
              <SignOut />
            </span>
          </nav>
        )}
        {children}
      </body>
    </html>
  );
}
