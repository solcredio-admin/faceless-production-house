import { worker } from "../../lib/worker";
import { isPublicHost } from "../../lib/session";
import { notFound } from "next/navigation";
import StyleFromLink from "./StyleFromLink";

export const dynamic = "force-dynamic";
export const metadata = { title: "Styles from a reference" };

export default async function StylesPage() {
  if (await isPublicHost()) notFound();
  const { drafts, jobs } = await worker("/styles/drafts");
  return (
    <main>
      <header className="masthead small">
        <h1>Styles from a reference</h1>
        <p className="lede">Paste a public video link. The studio measures its pacing, cuts, transitions, colours and sound, and keeps only those numbers. No footage, words or faces are stored.</p>
      </header>
      <StyleFromLink drafts={drafts} jobs={jobs} />
    </main>
  );
}
