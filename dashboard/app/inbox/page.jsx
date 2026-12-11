import { worker } from "../../lib/worker";
import Inbox from "./Inbox";

export const dynamic = "force-dynamic";
export const metadata = { title: "Curated uploads" };

export default async function InboxPage() {
  let items = [], niches = [], error = null;
  try {
    [items, { niches }] = await Promise.all([worker("/inbox"), worker("/niches")]);
  } catch (e) {
    error = e.message;
  }
  return (
    <main>
      <header className="masthead small">
        <h1>Curated uploads</h1>
        <p className="lede">Your own video becomes a finished 16:9 long-form video, and a script becomes a short. Pick its niche to start; it always comes back to you for review, never to the bot.</p>
      </header>
      {error ? <p className="error">Couldn't reach the worker: {error}</p> : <Inbox items={items} niches={niches} />}
    </main>
  );
}
