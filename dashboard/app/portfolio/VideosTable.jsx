"use client";
import { useMemo, useState } from "react";
import Link from "next/link";
import { channelColor } from "../../lib/calendar.mjs";

const num = (x) => Number(x || 0).toLocaleString("en-US");
const age = (iso) => {
  const h = (Date.now() - new Date(iso)) / 36e5;
  return h < 24 ? `${Math.max(1, Math.round(h))} h ago` : `${Math.round(h / 24)} d ago`;
};

export default function VideosTable({ videos = [], channels = [] }) {
  const [query, setQuery] = useState("");
  const [ch, setCh] = useState("ALL");
  const [status, setStatus] = useState("all");
  const [sort, setSort] = useState("date");

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = videos.filter((p) => {
      if (ch !== "ALL" && p.channel_id !== ch) return false;
      const st = p.publication_status || p.production_status;
      if (status !== "all") {
        if (status === "failed" && st !== "failed" && st !== "blocked") return false;
        if (status !== "failed" && st !== status) return false;
      }
      if (q) {
        const hay = `${p.video_title || ""} ${p.topic || ""} ${p.channel || ""} ${p.channel_id || ""} ${p.production_id || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    return [...list].sort((a, b) => {
      if (sort === "views") return Number(b.metrics?.views || -1) - Number(a.metrics?.views || -1);
      if (sort === "retention") return Number(b.metrics?.avg_view_pct ?? -1) - Number(a.metrics?.avg_view_pct ?? -1);
      if (sort === "revenue") return Number(b.metrics?.estimatedRevenue ?? -1) - Number(a.metrics?.estimatedRevenue ?? -1);
      if (sort === "score") return Number(b.performance_score ?? -1) - Number(a.performance_score ?? -1);
      const ta = new Date(a.published_at || a.scheduled_for || a.approved_at || 0).getTime();
      const tb = new Date(b.published_at || b.scheduled_for || b.approved_at || 0).getTime();
      return tb - ta;
    });
  }, [videos, query, ch, status, sort]);

  return (
    <section className="panel">
      <header className="panel-head">
        <h2>Uploaded &amp; scheduled videos ({filtered.length}{filtered.length !== videos.length ? ` of ${videos.length}` : ""})</h2>
        <Link className="link compact" href="/schedule">Open Publishing Calendar →</Link>
      </header>

      <div className="table-controls">
        <input
          type="search"
          className="ctrl-search"
          placeholder="Search title, topic, or P-ID…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          aria-label="Search videos"
        />
        <select value={ch} onChange={(e) => setCh(e.target.value)} aria-label="Filter by channel">
          <option value="ALL">All channels</option>
          {channels.map((c) => <option key={c.id} value={c.id}>{c.id} {c.name}</option>)}
        </select>
        <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Filter by status">
          <option value="all">All statuses</option>
          <option value="published">Published</option>
          <option value="scheduled">Scheduled</option>
          <option value="approved">Approved</option>
          <option value="failed">Failed / blocked</option>
        </select>
        <select value={sort} onChange={(e) => setSort(e.target.value)} aria-label="Sort by">
          <option value="date">Sort: Most recent</option>
          <option value="views">Sort: Most views</option>
          <option value="retention">Sort: Highest retention</option>
          <option value="revenue">Sort: Est. revenue</option>
          <option value="score">Sort: Performance score</option>
        </select>
      </div>

      {filtered.length ? (
        <div className="scroll" tabIndex={0} role="region" aria-label="Uploaded videos table">
          <table className="users num">
            <thead>
              <tr><th>Video</th><th>Channel</th><th>Where</th><th>Status</th><th>When</th><th>Views</th><th>Likes</th><th>Avg viewed</th><th>Est. revenue</th><th>Score</th></tr>
            </thead>
            <tbody>
              {filtered.map((p) => {
                const m = p.metrics || {};
                const st = p.publication_status || p.production_status;
                const stCls = st === "published" ? "s-done" : st === "failed" || st === "blocked" ? "s-blocked" : st === "scheduled" ? "s-doing" : "s-todo";
                return (
                  <tr key={`${p.production_id}-${p.publication_id || "none"}`}>
                    <td>
                      {p.url ? <a href={p.url} target="_blank" rel="noreferrer">{p.video_title || p.topic}</a> : <Link href={`/review/${p.production_id}`}>{p.video_title || p.topic}</Link>}
                    </td>
                    <td><i className="ch-dot" style={{ background: channelColor(p.channel_id) }} />{p.channel}</td>
                    <td>{p.platform ? `${p.platform}${p.account ? ` · ${p.account}` : ""}` : "not scheduled"}</td>
                    <td>
                      <span className={`status ${stCls}`}>{st}</span>
                      {p.error ? <span className="error"> {p.error}</span> : ""}
                    </td>
                    <td>{p.published_at ? age(p.published_at) : p.scheduled_for ? `due ${new Date(p.scheduled_for).toLocaleString("en-US", { dateStyle: "short", timeStyle: "short" })}` : "–"}</td>
                    <td>{p.metrics ? num(m.views) : "–"}</td>
                    <td>{p.metrics ? num(m.likes) : "–"}</td>
                    <td>{m.avg_view_pct != null ? `${Number(m.avg_view_pct).toFixed(0)}%` : "–"}</td>
                    <td>{m.estimatedRevenue != null ? `$${Number(m.estimatedRevenue).toFixed(2)}` : "–"}</td>
                    <td>{p.performance_score != null ? Math.round(p.performance_score) : "–"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="note">{videos.length ? "No videos match your filter." : "Nothing approved or uploaded yet."}</p>
      )}
    </section>
  );
}
