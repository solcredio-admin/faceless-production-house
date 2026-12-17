import { worker } from "../../lib/worker";
import Accounts from "./Accounts";
import StudioTabs from "../StudioTabs";

export const dynamic = "force-dynamic";
export const metadata = { title: "Studio · Customization" };

export default async function AccountsPage({ searchParams }) {
  const [data, { niches, styles }] = await Promise.all([worker("/accounts"), worker("/niches")]);
  const q = await searchParams;
  return (
    <main>
      <header className="masthead small">
        <h1>Studio</h1>
        <p className="lede">Trends, visual styles, and channel customization.</p>
      </header>
      <StudioTabs />
      <Accounts initial={data} niches={niches} styles={styles} connected={q?.connected || null} error={q?.error || null} />
    </main>
  );
}
