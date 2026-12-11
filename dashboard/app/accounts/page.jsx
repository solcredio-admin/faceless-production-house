import { worker } from "../../lib/worker";
import Accounts from "./Accounts";

export const dynamic = "force-dynamic";
export const metadata = { title: "Publishing accounts" };

export default async function AccountsPage({ searchParams }) {
  const [data, { niches, styles }] = await Promise.all([worker("/accounts"), worker("/niches")]);
  const q = await searchParams;
  return (
    <main>
      <header className="masthead small">
        <h1>Publishing accounts</h1>
        <p className="lede">Deploy channels, add an account, connect it once, turn publishing on. Approved videos go to every account that is on for their channel.</p>
      </header>
      <Accounts initial={data} niches={niches} styles={styles} connected={q?.connected || null} error={q?.error || null} />
    </main>
  );
}
