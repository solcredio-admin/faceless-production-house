import { Barlow_Condensed, IBM_Plex_Sans } from "next/font/google";
import Link from "next/link";
import "./globals.css";

const display = Barlow_Condensed({ subsets: ["latin"], weight: ["500", "700"], variable: "--font-display" });
const body = IBM_Plex_Sans({ subsets: ["latin"], weight: ["400", "500", "600"], variable: "--font-body" });

export const metadata = { title: "Production House build progress" };

export default function RootLayout({ children }) {
  return (
    <html lang="en" className={`${display.variable} ${body.variable}`}>
      <body>
        <nav className="site-nav" aria-label="Sections">
          <Link href="/">Build progress</Link>
          <Link href="/review">Review videos</Link>
          <Link href="/portfolio">Portfolio</Link>
          <Link href="/office">Worker office</Link>
          <Link href="/reports">Reports</Link>
        </nav>
        {children}
      </body>
    </html>
  );
}
