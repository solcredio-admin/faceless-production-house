import { worker } from "../../lib/worker";
import { isPublicHost } from "../../lib/session";
import { notFound } from "next/navigation";
import TrendsView from "./TrendsView";

export const dynamic = "force-dynamic";
export const metadata = { title: "Trends & Formulas" };

export default async function TrendsPage() {
  if (await isPublicHost()) notFound();
  const data = await worker("/trends/overview");
  return (
    <main>
      <header className="masthead small">
        <h1>Trends &amp; Formulas</h1>
        <p className="lede">
          Multi-signal educational Trend Radar, breakout outlier patterns, and versioned Trending Formulas competing in the bandit.
        </p>
      </header>
      <TrendsView initial={data} />
    </main>
  );
}
