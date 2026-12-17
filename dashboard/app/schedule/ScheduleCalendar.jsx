"use client";
import { useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  channelColor,
  dateKeyInZone,
  dateTimeInZone,
  groupByDate,
  monthGrid,
  postTimestamp,
  timeInZone,
  toLocalInputValue,
  weekGrid,
} from "../../lib/calendar.mjs";

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const PLAT_SHORT = { youtube: "YT", tiktok: "TT", instagram: "IG", facebook: "FB" };
const PLAT_NAME = { youtube: "YouTube", tiktok: "TikTok", instagram: "Instagram", facebook: "Facebook" };

function statusKind(p) {
  const s = p.publication_status || p.production_status;
  if (s === "published") return "published";
  if (s === "failed" || s === "blocked") return "failed";
  if (s === "processing" || s === "uploading") return "processing";
  return "scheduled";
}

function formatMonthTitle(year, month) {
  return new Intl.DateTimeFormat("en-US", { month: "long", year: "numeric", timeZone: "UTC" }).format(new Date(Date.UTC(year, month, 1)));
}

function formatDayHeading(dateKey) {
  const [y, m, d] = dateKey.split("-").map(Number);
  return new Intl.DateTimeFormat("en-US", { weekday: "short", month: "short", day: "numeric", year: "numeric", timeZone: "UTC" })
    .format(new Date(Date.UTC(y, m - 1, d)));
}

function shiftDateKey(dateKey, deltaDays) {
  const [y, m, d] = dateKey.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d + deltaDays));
  return `${dt.getUTCFullYear()}-${String(dt.getUTCMonth() + 1).padStart(2, "0")}-${String(dt.getUTCDate()).padStart(2, "0")}`;
}

export default function ScheduleCalendar({ initialPublications = [], initialUnscheduled = [], channels = [], canManage = true }) {
  const router = useRouter();
  const [tzMode, setTzMode] = useState("manila");
  const localTz = useMemo(() => {
    try { return Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Manila"; } catch { return "Asia/Manila"; }
  }, []);
  const timeZone = tzMode === "manila" ? "Asia/Manila" : localTz;

  const todayKey = useMemo(() => dateKeyInZone(new Date(), timeZone) || "2026-12-17", [timeZone]);
  const [todayY, todayM] = todayKey.split("-").map(Number);

  const [view, setView] = useState("month"); // month | week | agenda
  const [cursor, setCursor] = useState({ year: todayY, month: todayM - 1, anchor: todayKey });
  const [channelFilter, setChannelFilter] = useState("ALL");
  const [statusFilter, setStatusFilter] = useState("all");
  const [selectedPost, setSelectedPost] = useState(null);
  const [selectedDay, setSelectedDay] = useState(null);
  const [rescheduleVal, setRescheduleVal] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState(null);
  const [error, setError] = useState(null);

  const filtered = useMemo(() => {
    return initialPublications.filter((p) => {
      if (channelFilter !== "ALL" && p.channel_id !== channelFilter) return false;
      if (statusFilter !== "all" && statusKind(p) !== statusFilter) return false;
      return true;
    });
  }, [initialPublications, channelFilter, statusFilter]);

  const byDate = useMemo(() => groupByDate(filtered, timeZone), [filtered, timeZone]);

  const counts = useMemo(() => {
    let scheduled = 0, published = 0, failed = 0, today = 0;
    for (const p of initialPublications) {
      const k = statusKind(p);
      if (k === "scheduled" || k === "processing") scheduled++;
      else if (k === "published") published++;
      else if (k === "failed") failed++;
      if (dateKeyInZone(postTimestamp(p), timeZone) === todayKey) today++;
    }
    return { scheduled, published, failed, today, unscheduled: initialUnscheduled.length };
  }, [initialPublications, initialUnscheduled, timeZone, todayKey]);

  const perChannelCount = useMemo(() => {
    const m = {};
    for (const p of initialPublications) m[p.channel_id] = (m[p.channel_id] || 0) + 1;
    return m;
  }, [initialPublications]);

  const cells = useMemo(() => (
    view === "month"
      ? monthGrid(cursor.year, cursor.month, todayKey)
      : weekGrid(cursor.anchor, todayKey)
  ), [view, cursor, todayKey]);

  const agendaDays = useMemo(() => {
    const keys = [...byDate.keys()].sort();
    // Show upcoming first, or all sorted with today highlighted
    const upcoming = keys.filter((k) => k >= todayKey);
    const past = keys.filter((k) => k < todayKey).reverse().slice(0, 14);
    return { upcoming, past };
  }, [byDate, todayKey]);

  function openPost(p) {
    setSelectedPost(p);
    setSelectedDay(null);
    setRescheduleVal(toLocalInputValue(p.scheduled_for || p.published_at));
    setError(null);
    setNotice(null);
  }

  function stepNav(dir) {
    if (view === "month") {
      const dt = new Date(Date.UTC(cursor.year, cursor.month + dir, 1));
      setCursor((c) => ({ ...c, year: dt.getUTCFullYear(), month: dt.getUTCMonth() }));
    } else {
      const nextAnchor = shiftDateKey(cursor.anchor, dir * 7);
      const [y, m] = nextAnchor.split("-").map(Number);
      setCursor({ year: y, month: m - 1, anchor: nextAnchor });
    }
  }

  function goToday() {
    const [y, m] = todayKey.split("-").map(Number);
    setCursor({ year: y, month: m - 1, anchor: todayKey });
  }

  function quickShift(hours, fixedHour = null) {
    const base = rescheduleVal ? new Date(rescheduleVal) : new Date();
    const dt = Number.isNaN(base.getTime()) ? new Date() : new Date(base.getTime());
    if (fixedHour != null) {
      const now = new Date();
      dt.setFullYear(now.getFullYear(), now.getMonth(), now.getDate() + 1);
      dt.setHours(fixedHour, 0, 0, 0);
    } else {
      dt.setTime(Math.max(Date.now() + 15 * 60 * 1000, dt.getTime() + hours * 3600 * 1000));
    }
    setRescheduleVal(toLocalInputValue(dt));
  }

  async function saveReschedule(e) {
    e.preventDefault();
    if (!selectedPost?.publication_id || !rescheduleVal) return;
    setBusy(true); setError(null); setNotice(null);
    try {
      const res = await fetch(`/api/publications/${selectedPost.publication_id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ scheduled_for: new Date(rescheduleVal).toISOString() }),
      });
      const out = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(out.error || "Could not reschedule publication.");
      setNotice("Publication rescheduled.");
      setSelectedPost((p) => (p ? { ...p, scheduled_for: out.scheduled_for, publication_status: "scheduled", error: null } : null));
      router.refresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function retryPub() {
    if (!selectedPost?.publication_id) return;
    setBusy(true); setError(null); setNotice(null);
    try {
      const res = await fetch(`/api/publications/${selectedPost.publication_id}`, { method: "POST" });
      const out = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(out.error || "Could not retry publication.");
      setNotice("Publication queued for retry.");
      setSelectedPost((p) => (p ? { ...p, publication_status: "scheduled", error: null } : null));
      router.refresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function cancelPub() {
    if (!selectedPost?.publication_id) return;
    if (!confirm("Cancel this scheduled upload? The approved video will stay approved until rescheduled.")) return;
    setBusy(true); setError(null); setNotice(null);
    try {
      const res = await fetch(`/api/publications/${selectedPost.publication_id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ cancel: true }),
      });
      const out = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(out.error || "Could not cancel publication.");
      setNotice("Scheduled publication cancelled.");
      setSelectedPost(null);
      router.refresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function runFeeder() {
    setBusy(true); setError(null); setNotice(null);
    try {
      const res = await fetch("/api/ops", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "feed" }),
      });
      const out = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(out.error || "Could not trigger scheduler.");
      const n = Array.isArray(out.queued) ? out.queued.length : 0;
      setNotice(n > 0 ? `Feeder ran and queued ${n} job${n === 1 ? "" : "s"}.` : "Feeder ran: everything is already up to date.");
      router.refresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  const weekLabel = view === "week" && cells.length === 7
    ? `${formatDayHeading(cells[0].dateKey).replace(/, \d{4}$/, "")} – ${formatDayHeading(cells[6].dateKey)}`
    : formatMonthTitle(cursor.year, cursor.month);

  return (
    <div className="sched-wrap">
      <dl className="totals">
        <div><dt>Scheduled upcoming</dt><dd>{counts.scheduled}</dd></div>
        <div><dt>Posts today</dt><dd>{counts.today}</dd></div>
        <div><dt>Published (window)</dt><dd>{counts.published}</dd></div>
        <div><dt>Approved, waiting slot</dt><dd>{counts.unscheduled}</dd></div>
        <div><dt>Failed / blocked</dt><dd className={counts.failed ? "error" : undefined}>{counts.failed}</dd></div>
      </dl>

      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p className="ok-note" role="status">{notice}</p>}

      <div className="sched-toolbar">
        <div className="sched-nav">
          {view !== "agenda" && (
            <>
              <button type="button" className="tab" onClick={() => stepNav(-1)} aria-label="Previous">←</button>
              <button type="button" className="tab" onClick={goToday}>Today</button>
              <button type="button" className="tab" onClick={() => stepNav(1)} aria-label="Next">→</button>
            </>
          )}
          <strong className="sched-title">{view === "agenda" ? "Upcoming & Recent Schedule" : weekLabel}</strong>
        </div>

        <div className="sched-actions">
          <div className="tabs inline" role="tablist" aria-label="Calendar view">
            {[["month", "Month"], ["week", "Week"], ["agenda", "Agenda"]].map(([k, l]) => (
              <button key={k} type="button" role="tab" aria-selected={view === k} className={view === k ? "tab on" : "tab"} onClick={() => setView(k)}>{l}</button>
            ))}
          </div>
          <div className="tabs inline" aria-label="Timezone">
            <button type="button" className={tzMode === "manila" ? "tab on" : "tab"} onClick={() => setTzMode("manila")}>Manila</button>
            {localTz !== "Asia/Manila" && (
              <button type="button" className={tzMode === "local" ? "tab on" : "tab"} onClick={() => setTzMode("local")}>Local</button>
            )}
          </div>
          <button type="button" className="btn ghost compact" disabled={busy} onClick={runFeeder}>Run scheduler</button>
        </div>
      </div>

      <div className="sched-filters">
        <div className="chips" role="group" aria-label="Filter by channel">
          <button type="button" className={channelFilter === "ALL" ? "chip on" : "chip"} onClick={() => setChannelFilter("ALL")}>
            All channels ({initialPublications.length})
          </button>
          {channels.map((ch) => (
            <button key={ch.id} type="button" className={channelFilter === ch.id ? "chip on" : "chip"} onClick={() => setChannelFilter(ch.id)}>
              <i className="ch-dot" style={{ background: channelColor(ch.id) }} />
              {ch.id} {ch.name.split(" ")[0]} ({perChannelCount[ch.id] || 0})
            </button>
          ))}
        </div>
        <div className="chips" role="group" aria-label="Filter by status">
          {[["all", "All"], ["scheduled", "Scheduled"], ["published", "Published"], ["failed", "Failed"]].map(([k, l]) => (
            <button key={k} type="button" className={statusFilter === k ? "chip on" : "chip"} onClick={() => setStatusFilter(k)}>{l}</button>
          ))}
        </div>
      </div>

      <div className={`sched-layout${selectedPost || selectedDay ? " with-inspector" : ""}`}>
        <div className="sched-main">
          {view === "month" && (
            <div className="cal-grid" role="grid" aria-label={`Publishing calendar for ${weekLabel}`}>
              {WEEKDAYS.map((d) => <div key={d} className="cal-dow" role="columnheader">{d}</div>)}
              {cells.map((cell) => {
                const items = byDate.get(cell.dateKey) || [];
                const visible = items.slice(0, 4);
                const extra = items.length - visible.length;
                return (
                  <div
                    key={cell.dateKey}
                    role="gridcell"
                    className={`cal-cell${cell.inMonth ? "" : " muted"}${cell.isToday ? " today" : ""}${selectedDay === cell.dateKey ? " picked" : ""}`}
                    onClick={() => { if (items.length) { setSelectedDay(cell.dateKey); setSelectedPost(null); } }}
                  >
                    <header className="cal-day-head">
                      <span className="cal-day-num">{cell.day}</span>
                      {items.length > 0 && <span className="cal-day-count">{items.length}</span>}
                    </header>
                    <div className="cal-items">
                      {visible.map((p) => {
                        const kind = statusKind(p);
                        const active = selectedPost?.publication_id === p.publication_id && selectedPost?.production_id === p.production_id;
                        return (
                          <button
                            key={`${p.production_id}-${p.publication_id}`}
                            type="button"
                            className={`cal-chip st-${kind}${active ? " on" : ""}`}
                            style={{ "--ch": channelColor(p.channel_id) }}
                            onClick={(e) => { e.stopPropagation(); openPost(p); }}
                            title={`${timeInZone(postTimestamp(p), timeZone)} · ${p.channel_id} · ${p.video_title || p.topic}`}
                          >
                            <span className="cal-chip-time">{timeInZone(postTimestamp(p), timeZone)}</span>
                            <span className="cal-chip-plat">{PLAT_SHORT[p.platform] || p.platform?.slice(0, 2).toUpperCase() || "–"}</span>
                            <span className="cal-chip-title">{p.video_title || p.topic}</span>
                          </button>
                        );
                      })}
                      {extra > 0 && (
                        <button type="button" className="cal-more" onClick={(e) => { e.stopPropagation(); setSelectedDay(cell.dateKey); setSelectedPost(null); }}>
                          +{extra} more
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {view === "week" && (
            <div className="cal-week" role="grid" aria-label={`Weekly schedule ${weekLabel}`}>
              {cells.map((cell) => {
                const items = byDate.get(cell.dateKey) || [];
                return (
                  <div key={cell.dateKey} className={`cal-week-col${cell.isToday ? " today" : ""}`}>
                    <header className="cal-week-head">
                      <span>{WEEKDAYS[new Date(Date.UTC(cell.year, cell.month, cell.day)).getUTCDay()]}</span>
                      <strong>{cell.day}</strong>
                    </header>
                    <div className="cal-week-items">
                      {items.length === 0 ? <p className="cal-empty">Open day</p> : items.map((p) => {
                        const kind = statusKind(p);
                        return (
                          <button
                            key={`${p.production_id}-${p.publication_id}`}
                            type="button"
                            className={`cal-card st-${kind}`}
                            style={{ "--ch": channelColor(p.channel_id) }}
                            onClick={() => openPost(p)}
                          >
                            <div className="cal-card-top">
                              <span>{timeInZone(postTimestamp(p), timeZone)}</span>
                              <span>{p.channel_id} · {PLAT_SHORT[p.platform] || p.platform}</span>
                            </div>
                            <div className="cal-card-title">{p.video_title || p.topic}</div>
                            <div className="cal-card-meta">
                              <span className={`status s-${kind === "published" ? "done" : kind === "failed" ? "blocked" : "doing"}`}>
                                {p.publication_status || p.production_status}
                              </span>
                              {p.metrics?.views != null && <span>{Number(p.metrics.views).toLocaleString()} views</span>}
                            </div>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {view === "agenda" && (
            <div className="cal-agenda">
              {agendaDays.upcoming.length === 0 && agendaDays.past.length === 0 && (
                <p className="note">No scheduled or published posts match your current filters.</p>
              )}
              {agendaDays.upcoming.length > 0 && (
                <section className="agenda-group">
                  <h2>Upcoming &amp; Today</h2>
                  {agendaDays.upcoming.map((dk) => (
                    <div key={dk} className={`agenda-day${dk === todayKey ? " today" : ""}`}>
                      <h3>{formatDayHeading(dk)}{dk === todayKey ? " (Today)" : ""}</h3>
                      <ul className="agenda-list">
                        {(byDate.get(dk) || []).map((p) => {
                          const kind = statusKind(p);
                          return (
                            <li key={`${p.production_id}-${p.publication_id}`}>
                              <button type="button" className={`agenda-row st-${kind}`} style={{ "--ch": channelColor(p.channel_id) }} onClick={() => openPost(p)}>
                                <span className="ag-time">{timeInZone(postTimestamp(p), timeZone)}</span>
                                <span className="ag-ch"><i className="ch-dot" style={{ background: channelColor(p.channel_id) }} />{p.channel_id}</span>
                                <span className="ag-title">{p.video_title || p.topic}</span>
                                <span className="ag-plat">{PLAT_NAME[p.platform] || p.platform}{p.account ? ` · ${p.account}` : ""}</span>
                                <span className={`status s-${kind === "published" ? "done" : kind === "failed" ? "blocked" : "doing"}`}>
                                  {p.publication_status || p.production_status}
                                </span>
                              </button>
                            </li>
                          );
                        })}
                      </ul>
                    </div>
                  ))}
                </section>
              )}
              {agendaDays.past.length > 0 && (
                <section className="agenda-group">
                  <h2>Recently published</h2>
                  {agendaDays.past.map((dk) => (
                    <div key={dk} className="agenda-day">
                      <h3>{formatDayHeading(dk)}</h3>
                      <ul className="agenda-list">
                        {(byDate.get(dk) || []).map((p) => {
                          const kind = statusKind(p);
                          return (
                            <li key={`${p.production_id}-${p.publication_id}`}>
                              <button type="button" className={`agenda-row st-${kind}`} style={{ "--ch": channelColor(p.channel_id) }} onClick={() => openPost(p)}>
                                <span className="ag-time">{timeInZone(postTimestamp(p), timeZone)}</span>
                                <span className="ag-ch"><i className="ch-dot" style={{ background: channelColor(p.channel_id) }} />{p.channel_id}</span>
                                <span className="ag-title">{p.video_title || p.topic}</span>
                                <span className="ag-plat">{p.metrics?.views != null ? `${Number(p.metrics.views).toLocaleString()} views` : PLAT_NAME[p.platform] || p.platform}</span>
                                <span className={`status s-${kind === "published" ? "done" : kind === "failed" ? "blocked" : "todo"}`}>
                                  {p.publication_status || p.production_status}
                                </span>
                              </button>
                            </li>
                          );
                        })}
                      </ul>
                    </div>
                  ))}
                </section>
              )}
            </div>
          )}
        </div>

        {(selectedPost || selectedDay) && (
          <aside className="panel sched-inspector" aria-live="polite">
            <button type="button" className="insp-close" onClick={() => { setSelectedPost(null); setSelectedDay(null); }} aria-label="Close inspector">×</button>
            {selectedPost ? (
              <>
                <p className="note" style={{ marginTop: 0 }}>
                  <i className="ch-dot" style={{ background: channelColor(selectedPost.channel_id) }} />
                  {selectedPost.channel_id} {selectedPost.channel}
                </p>
                <h2>{selectedPost.video_title || selectedPost.topic}</h2>
                <dl className="worker-details">
                  <div>
                    <dt>Status</dt>
                    <dd>
                      <span className={`status s-${statusKind(selectedPost) === "published" ? "done" : statusKind(selectedPost) === "failed" ? "blocked" : "doing"}`}>
                        {selectedPost.publication_status || selectedPost.production_status}
                      </span>
                      {selectedPost.privacy ? ` · ${selectedPost.privacy}` : ""}
                    </dd>
                  </div>
                  <div>
                    <dt>Destination</dt>
                    <dd>{PLAT_NAME[selectedPost.platform] || selectedPost.platform || "Unscheduled"}{selectedPost.account ? ` (${selectedPost.account})` : ""}</dd>
                  </div>
                  <div>
                    <dt>{selectedPost.published_at ? "Published" : "Scheduled for"}</dt>
                    <dd>{dateTimeInZone(postTimestamp(selectedPost), timeZone)} ({timeZone === "Asia/Manila" ? "Manila" : timeZone})</dd>
                  </div>
                  {selectedPost.approved_by && (
                    <div><dt>Approved by</dt><dd>{selectedPost.approved_by}</dd></div>
                  )}
                  {selectedPost.style && (
                    <div><dt>Style</dt><dd>{selectedPost.style}{selectedPost.source && selectedPost.source !== "auto" ? ` · curated (${selectedPost.source})` : ""}</dd></div>
                  )}
                  {selectedPost.metrics && (
                    <div>
                      <dt>Performance ({selectedPost.metrics_bucket || "latest"})</dt>
                      <dd>
                        {Number(selectedPost.metrics.views || 0).toLocaleString()} views · {Number(selectedPost.metrics.likes || 0).toLocaleString()} likes
                        {selectedPost.metrics.avg_view_pct != null ? ` · ${Number(selectedPost.metrics.avg_view_pct).toFixed(0)}% avg viewed` : ""}
                        {selectedPost.performance_score != null ? ` · score ${Math.round(selectedPost.performance_score)}` : ""}
                      </dd>
                    </div>
                  )}
                </dl>
                {selectedPost.error && <p className="error">{selectedPost.error}</p>}

                {canManage && selectedPost.publication_id && ["scheduled", "failed", "blocked"].includes(selectedPost.publication_status) && (
                  <form className="sched-edit" onSubmit={saveReschedule}>
                    <label className="field">
                      Reschedule (local browser time)
                      <input type="datetime-local" value={rescheduleVal} onChange={(e) => setRescheduleVal(e.target.value)} required />
                    </label>
                    <div className="chips" style={{ marginTop: "0.5rem" }}>
                      <button type="button" className="chip" onClick={() => quickShift(3)}>+3 h</button>
                      <button type="button" className="chip" onClick={() => quickShift(24)}>+1 day</button>
                      <button type="button" className="chip" onClick={() => quickShift(0, 9)}>Tomorrow 09:00</button>
                      <button type="button" className="chip" onClick={() => quickShift(0, 18)}>Tomorrow 18:00</button>
                    </div>
                    <div className="insp-btns">
                      <button className="btn" disabled={busy}>Save new time</button>
                      {["failed", "blocked"].includes(selectedPost.publication_status) && (
                        <button type="button" className="btn ghost" disabled={busy} onClick={retryPub}>Retry now</button>
                      )}
                      {selectedPost.publication_status === "scheduled" && (
                        <button type="button" className="link" disabled={busy} onClick={cancelPub}>Cancel post</button>
                      )}
                    </div>
                  </form>
                )}

                <div className="insp-links">
                  <Link href={`/review/${selectedPost.production_id}`}>Open in Review Studio →</Link>
                  {selectedPost.url && <a href={selectedPost.url} target="_blank" rel="noreferrer">Open on {PLAT_NAME[selectedPost.platform] || "platform"} ↗</a>}
                </div>
              </>
            ) : (
              <>
                <h2>{formatDayHeading(selectedDay)}</h2>
                <p className="note">{(byDate.get(selectedDay) || []).length} posts on this day ({timeZone === "Asia/Manila" ? "Manila" : timeZone}).</p>
                <ul className="insp-day-list">
                  {(byDate.get(selectedDay) || []).map((p) => (
                    <li key={`${p.production_id}-${p.publication_id}`}>
                      <button type="button" className={`cal-card st-${statusKind(p)}`} style={{ "--ch": channelColor(p.channel_id) }} onClick={() => openPost(p)}>
                        <div className="cal-card-top">
                          <span>{timeInZone(postTimestamp(p), timeZone)}</span>
                          <span>{p.channel_id} · {PLAT_SHORT[p.platform] || p.platform}</span>
                        </div>
                        <div className="cal-card-title">{p.video_title || p.topic}</div>
                      </button>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </aside>
        )}
      </div>

      {initialUnscheduled.length > 0 && (
        <section className="panel">
          <h2>Approved &amp; waiting for a publishing slot ({initialUnscheduled.length})</h2>
          <p className="note">These videos are approved but do not have a scheduled upload yet (either waiting for the next scheduler tick or the channel has no enabled publishing account).</p>
          <ul className="queue">
            {initialUnscheduled.map((u) => (
              <li key={u.production_id}>
                <Link href={`/review/${u.production_id}`} className="queue-link">
                  <span className="q-channel"><i className="ch-dot" style={{ background: channelColor(u.channel_id) }} />{u.channel_id}</span>
                  <span className="q-title">{u.topic}</span>
                  <span className="q-meta">
                    {u.publish_at ? `Requested ${dateTimeInZone(u.publish_at, timeZone)}` : "Next free channel slot"}
                    {u.approved_by ? ` · approved by ${u.approved_by}` : ""}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}

      {channels.length > 0 && (
        <section>
          <h2>Channel posting cadences &amp; next free slots</h2>
          <div className="cadence-grid">
            {channels.map((ch) => {
              const enabled = (ch.accounts || []).filter((a) => a.enabled);
              return (
                <article key={ch.id} className="panel cadence-card">
                  <header className="chan-head">
                    <h3><i className="ch-dot" style={{ background: channelColor(ch.id) }} />{ch.id} {ch.name}</h3>
                    <span className={`status s-${ch.status === "active" ? "done" : ch.status === "paused" ? "blocked" : "todo"}`}>{ch.status}</span>
                  </header>
                  <p className="note">
                    {ch.daily_quota ? `Up to ${ch.daily_quota}/day` : "Cadence default"} · {ch.publish_times?.length ? ch.publish_times.join(", ") : "09:00–21:00"} ({ch.timezone || "Asia/Manila"})
                  </p>
                  <p className="note">
                    <strong>Next slot:</strong> {ch.next_slot ? dateTimeInZone(ch.next_slot, timeZone) : "No slot available"}
                  </p>
                  <p className="note">
                    {enabled.length > 0
                      ? `Publishing to: ${enabled.map((a) => PLAT_NAME[a.platform] || a.platform).join(", ")}`
                      : <>No enabled platform account · <Link href="/accounts">Connect on Accounts</Link></>}
                  </p>
                </article>
              );
            })}
          </div>
        </section>
      )}
    </div>
  );
}
