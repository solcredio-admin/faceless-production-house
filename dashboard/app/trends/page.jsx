import { worker } from "../../lib/worker";
import { isPublicHost } from "../../lib/session";
import { notFound } from "next/navigation";
import TrendsView from "./TrendsView";
import StudioTabs from "../StudioTabs";

export const dynamic = "force-dynamic";
export const metadata = { title: "Studio · Trends" };

export default async function TrendsPage() {
  if (await isPublicHost()) notFound();
  const data = await worker("/trends/overview");
  return (
    <main>
      <header className="masthead small">
        <h1>Studio</h1>
        <p className="lede">Trends, visual styles, and channel customization.</p>
      </header>
      <StudioTabs />
      <TrendsView initial={data} />
    </main>
  );
}
