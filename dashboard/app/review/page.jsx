import Link from "next/link";
import { worker, STATUS_LABELS } from "../../lib/worker";

export const dynamic = "force-dynamic";
export const metadata = { title: "Review videos" };

const TABS = ["awaiting_review", "approved", "rejected"];

export default async function ReviewQueue({ searchParams }) {
  const { status = "awaiting_review" } = await searchParams;
  let items = [], error = null;
  try {
    items = await worker(`/productions?status=${encodeURIComponent(status)}&limit=200`);
  } catch (e) {
    error = e.message;
  }
  return (
    <main>
      <header className="masthead small">
        <h1>Review videos</h1>
        <p className="lede">Every video needs your decision before it can be scheduled. Your reasons and comments shape the next batch.</p>
      </header>
      <nav className="tabs" aria-label="Filter">
        {TABS.map((t) => (
          <Link key={t} href={`/review?status=${t}`} className={t === status ? "tab on" : "tab"} aria-current={t === status ? "page" : undefined}>
            {STATUS_LABELS[t]}
          </Link>
        ))}
      </nav>
      {error && <p className="error">Couldn't reach the worker: {error}. Check that the fphouse worker container is running.</p>}
      {!error && items.length === 0 && (
        <p className="note">{status === "awaiting_review" ? "Nothing waiting. New videos arrive here and in Telegram as soon as they pass QA." : "None yet."}</p>
      )}
      <ul className="queue">
        {items.map((p) => (
          <li key={p.id}>
            <Link href={`/review/${p.id}`}>
              <span className="q-channel">{p.channel_id}</span>
              <span className="q-title">{p.topic}</span>
              <span className="q-meta">{p.id} · {p.template} · {p.hook_type}</span>
            </Link>
          </li>
        ))}
      </ul>
    </main>
  );
}
