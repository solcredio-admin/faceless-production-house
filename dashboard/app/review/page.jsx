import Link from "next/link";
import { currentUser, isPublicHost } from "../../lib/session";
import { worker, STATUS_LABELS } from "../../lib/worker";
import { channelColor } from "../../lib/calendar.mjs";
import ReviewBotToggle from "./ReviewBotToggle";
import Topics from "../topics/Topics";

export const dynamic = "force-dynamic";

export async function generateMetadata({ searchParams }) {
  const { status } = await searchParams;
  return { title: status === "posted" ? "Posted videos" : "Review videos" };
}

const TABS = ["awaiting_review", "approved", "rejected", "posted"];
const LABELS = { ...STATUS_LABELS, topics: "Topics" };
const formatDate = (value) => new Date(value).toLocaleString("en-PH", {
  dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Manila",
});

export default async function ReviewQueue({ searchParams }) {
  const { status = "awaiting_review", channel = "" } = await searchParams;
  const user = await currentUser();
  const botAdmin = user?.role === "admin" && !(await isPublicHost());
  const topicsTab = botAdmin && status === "topics";
  let items = [], error = null, queue = null;
  let botEnabled = false, botError = null;
  try {
    if (topicsTab) queue = await worker("/topic-queue");
    else items = status === "posted"
      ? await worker("/published?limit=500")
      : await worker(`/productions?status=${encodeURIComponent(status)}&limit=200`);
  } catch (e) {
    error = e.message;
  }
  if (botAdmin) {
    try {
      botEnabled = (await worker("/review-bot")).enabled;
    } catch (e) {
      botError = e.message;
    }
  }

  const channels = !topicsTab
    ? [...new Set(items.map((p) => p.channel_id).filter(Boolean))].sort()
    : [];
  const filtered = channel ? items.filter((p) => p.channel_id === channel) : items;

  return (
    <main>
      <header className="masthead small">
        <div className="panel-head">
          <h1>{status === "posted" ? "Posted videos" : topicsTab ? "Topics" : "Review videos"}</h1>
          {status === "awaiting_review" && filtered.length > 0 && (
            <Link className="btn compact" href={`/review/${filtered[0].id}?autoplay=1`}>Start reviewing ({filtered.length}) →</Link>
          )}
          {status === "posted" && botAdmin && (
            <Link className="btn ghost compact" href="/schedule">Open Publishing Calendar →</Link>
          )}
        </div>
        <p className="lede">{topicsTab ? "Approved topics are produced first. Rejected topics are never produced." : status === "posted"
          ? "Approved videos by channel and publishing destination, with posting status and available performance data."
          : "Rendered videos appear here as soon as they pass QA. When enabled, the quality bot waits five minutes for your review, then makes its approve or reject decision."}</p>
      </header>
      {botAdmin && (botError
        ? <p className="error">Couldn't load the quality bot setting: {botError}</p>
        : <ReviewBotToggle initialEnabled={botEnabled} />)}
      <nav className="tabs" aria-label="Filter">
        {(botAdmin ? [...TABS, "topics"] : TABS).map((t) => (
          <Link key={t} href={`/review?status=${t}`} className={t === status ? "tab on" : "tab"} aria-current={t === status ? "page" : undefined}>
            {LABELS[t]}{t === status && !topicsTab ? ` (${items.length})` : ""}
          </Link>
        ))}
      </nav>
      {!topicsTab && channels.length > 1 && (
        <div className="chips" style={{ marginTop: "0.85rem" }} role="group" aria-label="Filter by channel">
          <Link href={`/review?status=${status}`} className={!channel ? "chip on" : "chip"}>All ({items.length})</Link>
          {channels.map((ch) => (
            <Link key={ch} href={`/review?status=${status}&channel=${ch}`} className={channel === ch ? "chip on" : "chip"}>
              <i className="ch-dot" style={{ background: channelColor(ch) }} />
              {ch} ({items.filter((p) => p.channel_id === ch).length})
            </Link>
          ))}
        </div>
      )}
      {error && <p className="error">Couldn't reach the worker: {error}. Check that the fphouse worker container is running.</p>}
      {topicsTab && queue && <Topics required={queue.required} topics={queue.topics} />}
      {!error && !topicsTab && filtered.length === 0 && (
        <p className="note">{status === "awaiting_review" ? "Nothing waiting. New videos arrive here and in Telegram as soon as they pass QA." :
          status === "posted" ? "No approved or posted videos yet." : "None yet."}</p>
      )}
      {topicsTab ? null : status === "posted" ? (
        <ul className="posted-list">
          {filtered.map((p) => (
            <li className="panel posted-item" key={`${p.production_id}-${p.publication_id || "approved"}`}>
              <header>
                <h2><Link href={`/review/${p.production_id}`}>{p.video_title || p.topic}</Link></h2>
                <span className={`status ${p.publication_status === "failed" || p.publication_status === "blocked" ? "s-blocked" :
                  p.publication_status === "published" ? "s-done" : "s-todo"}`}>
                  {p.publication_status || p.production_status.replaceAll("_", " ")}
                </span>
              </header>
              <p className="note">
                <i className="ch-dot" style={{ background: channelColor(p.channel_id) }} />
                {p.channel} ({p.channel_id}) · {p.production_id} · {p.platform || "No destination scheduled"}{p.account ? ` · ${p.account}` : ""}
              </p>
              <p className="note">
                {p.published_at ? `Posted ${formatDate(p.published_at)}` :
                  p.scheduled_for ? `Scheduled ${formatDate(p.scheduled_for)}` :
                    p.approved_at ? `Approved ${formatDate(p.approved_at)}` : ""}
                {p.approved_by ? ` · approved by ${p.approved_by}` : ""}
                {p.privacy ? ` · visibility ${p.privacy}` : ""}
              </p>
              {p.error && <p className="error">{p.error}</p>}
              {p.url && <p><a href={p.url} target="_blank" rel="noreferrer">Open posted video</a></p>}
              {p.metrics ? (
                <p className="note">
                  {p.metrics_bucket} results: {Number(p.metrics.views || 0).toLocaleString()} views ·
                  {" "}{Number(p.metrics.likes || 0).toLocaleString()} likes · {Number(p.metrics.comments || 0).toLocaleString()} comments · {p.metrics.avg_view_pct != null
                    ? `${Number(p.metrics.avg_view_pct).toFixed(1)}% average viewed` : "retention unavailable"}
                  {p.metrics.estimatedRevenue != null ? ` · estimated revenue $${Number(p.metrics.estimatedRevenue).toFixed(2)}` : ""}
                  {p.performance_score != null ? ` · ${p.performance_score} percentile score` : ""}
                </p>
              ) : <p className="note">Analytics appear after the platform reports them (typically 24–72 hours).</p>}
            </li>
          ))}
        </ul>
      ) : (
        <ul className="queue">
          {filtered.map((p) => (
            <li key={p.id} className="queue-item">
              <Link href={`/review/${p.id}`} className="queue-link">
                <span className="q-channel"><i className="ch-dot" style={{ background: channelColor(p.channel_id) }} />{p.channel_id}</span>
                <span className="q-title">{p.source !== "auto" && <span className="status s-hold">Curated</span>} {p.topic}</span>
                <span className="q-meta">{p.id} · {p.template}{p.hook_type ? ` · ${p.hook_type}` : ""}{status === "awaiting_review" ? ` · arrived ${formatDate(p.updated_at)}` : ""}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}
