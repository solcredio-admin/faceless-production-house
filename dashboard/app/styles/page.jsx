import { worker } from "../../lib/worker";
import { isPublicHost } from "../../lib/session";
import { notFound } from "next/navigation";
import StyleFromLink from "./StyleFromLink";
import StudioTabs from "../StudioTabs";

export const dynamic = "force-dynamic";
export const metadata = { title: "Studio · Styles" };

export default async function StylesPage() {
  if (await isPublicHost()) notFound();
  const { drafts, jobs } = await worker("/styles/drafts");
  return (
    <main>
      <header className="masthead small">
        <h1>Studio</h1>
        <p className="lede">Trends, visual styles, and channel customization.</p>
      </header>
      <StudioTabs />
      <StyleFromLink drafts={drafts} jobs={jobs} />
    </main>
  );
}
