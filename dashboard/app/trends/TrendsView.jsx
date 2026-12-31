"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";

async function api(url, method = "POST", body = {}) {
  const res = await fetch(url, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const out = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(out.error || "Request failed.");
  return out;
}

const fmtPct = (v) => (v == null ? "—" : `${v}%`);
const fmtNum = (v) => (v == null ? "—" : Number(v).toLocaleString());

export default function TrendsView({ initial }) {
  const router = useRouter();
  const [tab, setTab] = useState("trends");
  const [busy, setBusy] = useState(null);
  const [msg, setMsg] = useState(null);
  const [err, setErr] = useState(null);
  const [pickCh, setPickCh] = useState({});
  const [showNew, setShowNew] = useState(false);
  const [nf, setNf] = useState({
    id: "",
    name: "",
    topic_archetype: "breaking_discovery",
    hook_pattern: "question",
    narrative_arc: "explainer",
    visual_style: "vox-explainer",
    title_pattern: "mystery_object",
    audio_mood: "curious",
  });

  const { trends = [], formulas = [], outliers = [], channels = [], quota = {}, jobs = {} } = initial || {};

  async function runAction(key, fn, okMsg) {
    setBusy(key);
    setErr(null);
    setMsg(null);
    try {
      await fn();
      if (okMsg) setMsg(okMsg);
      router.refresh();
    } catch (e) {
      setErr(e.message);
    } finally {
      setBusy(null);
    }
  }

  async function createFormula(e) {
    e.preventDefault();
    await runAction(
      "create-formula",
      () => api("/api/trends/formulas", "POST", nf),
      `Saved formula "${nf.id}".`
    );
    setShowNew(false);
    setNf({ ...nf, id: "", name: "" });
  }

  return (
    <>
      <section className="panel" style={{ display: "flex", flexWrap: "wrap", gap: "12px", alignItems: "center", justifyContent: "space-between" }}>
        <div role="tablist" aria-label="Trends sections" style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
          <button type="button" role="tab" aria-selected={tab === "trends"} className={tab === "trends" ? "tab on" : "tab"} onClick={() => setTab("trends")}>
            Rising Trends ({trends.length})
          </button>
          <button type="button" role="tab" aria-selected={tab === "formulas"} className={tab === "formulas" ? "tab on" : "tab"} onClick={() => setTab("formulas")}>
            Formulas &amp; Win Rates ({formulas.length})
          </button>
          <button type="button" role="tab" aria-selected={tab === "outliers"} className={tab === "outliers" ? "tab on" : "tab"} onClick={() => setTab("outliers")}>
            Educational Outliers ({outliers.length})
          </button>
        </div>
        <div style={{ display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap" }}>
          <span className="note" style={{ margin: 0 }}>
            YouTube quota (24h): {quota.youtube_used_24h ?? 0} / {quota.youtube_daily_budget ?? 400} units
          </span>
          <button
            type="button"
            className="chip"
            disabled={busy === "radar"}
            onClick={() => runAction("radar", () => api("/api/trends/radar/run"), "Queued Trend Radar scan.")}
          >
            {busy === "radar" ? "Queuing…" : "Run Radar"}
          </button>
          <button
            type="button"
            className="chip"
            disabled={busy === "outliers"}
            onClick={() => runAction("outliers", () => api("/api/trends/outliers/run"), "Queued Outlier scan.")}
          >
            {busy === "outliers" ? "Queuing…" : "Scan Outliers"}
          </button>
        </div>
      </section>

      {msg && <p className="note" role="status">{msg}</p>}
      {err && <p className="error" role="alert">{err}</p>}

      {tab === "trends" && (
        <section className="panel">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: "12px", flexWrap: "wrap" }}>
            <h2>Rising Educational Signals</h2>
            {jobs.trend_radar && (
              <span className="note" style={{ margin: 0 }}>
                Last radar: {jobs.trend_radar.status}
                {jobs.trend_radar.result?.clusters != null ? ` · ${jobs.trend_radar.result.clusters} clusters, ${jobs.trend_radar.result.promoted ?? 0} promoted` : ""}
              </span>
            )}
          </div>
          {trends.length === 0 ? (
            <p className="note">No rising trends in the pool yet. Click &ldquo;Run Radar&rdquo; to pull from Google Trends, Hacker News, Reddit, NASA, Smithsonian, ScienceDaily, and arXiv.</p>
          ) : (
            <div style={{ display: "grid", gap: "12px", marginTop: "12px" }}>
              {trends.map((t) => {
                const defaultCh = pickCh[t.id] || (t.matched_channels && t.matched_channels[0]) || (channels[0]?.id ?? "");
                return (
                  <article key={t.id} style={{ border: "1px solid var(--line, #333)", borderRadius: "8px", padding: "12px" }}>
                    <div style={{ display: "flex", justifyContent: "space-between", gap: "12px", alignItems: "flex-start", flexWrap: "wrap" }}>
                      <div>
                        <strong>{t.title}</strong>{" "}
                        <span className="chip" style={{ fontSize: "0.8em" }}>{t.trend_score.toFixed(0)} pts</span>{" "}
                        {t.status === "promoted" && <span className="chip" style={{ fontSize: "0.8em" }}>promoted</span>}
                        {t.matched_formula_id && (
                          <span className="chip" style={{ fontSize: "0.8em" }}>formula: {t.matched_formula_id}</span>
                        )}
                      </div>
                      <div style={{ display: "flex", gap: "6px", alignItems: "center", flexWrap: "wrap" }}>
                        {t.status !== "promoted" && channels.length > 0 && (
                          <>
                            <select
                              aria-label="Channel to promote to"
                              value={defaultCh}
                              onChange={(e) => setPickCh({ ...pickCh, [t.id]: e.target.value })}
                            >
                              {channels.map((c) => (
                                <option key={c.id} value={c.id}>{c.id} · {c.name}</option>
                              ))}
                            </select>
                            <button
                              type="button"
                              className="btn"
                              disabled={busy === `promote-${t.id}` || !defaultCh}
                              onClick={() => runAction(`promote-${t.id}`, () => api(`/api/trends/${t.id}/promote`, "POST", { channel_id: defaultCh }), `Promoted to ${defaultCh}.`)}
                            >
                              Promote
                            </button>
                          </>
                        )}
                        <button
                          type="button"
                          className="chip"
                          disabled={busy === `dismiss-${t.id}`}
                          onClick={() => runAction(`dismiss-${t.id}`, () => api(`/api/trends/${t.id}/dismiss`), "Trend dismissed.")}
                        >
                          Dismiss
                        </button>
                      </div>
                    </div>
                    <p className="note" style={{ margin: "6px 0 4px" }}>{t.why_scored}</p>
                    {t.matched_channels?.length > 0 && (
                      <p className="note" style={{ margin: "0 0 4px" }}>
                        Matched channels: {t.matched_channels.join(", ")} · Trusted sources: {t.trusted_source_count}
                        {t.wiki_article ? ` · Wiki: ${t.wiki_article}` : ""}
                      </p>
                    )}
                    <div style={{ display: "flex", gap: "6px", flexWrap: "wrap", marginTop: "6px" }}>
                      {(t.signals || []).slice(0, 5).map((s, idx) => (
                        <a key={idx} href={s.url || "#"} target="_blank" rel="noreferrer" className="chip" style={{ fontSize: "0.78em", textDecoration: "none" }}>
                          {s.source}: {s.metric_label || s.publisher}
                        </a>
                      ))}
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </section>
      )}

      {tab === "formulas" && (
        <section className="panel">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "12px", flexWrap: "wrap" }}>
            <h2>Versioned Formula Registry &amp; Bandit Win Rates</h2>
            <button type="button" className="chip" onClick={() => setShowNew(!showNew)}>
              {showNew ? "Close" : "+ New Formula"}
            </button>
          </div>

          {showNew && (
            <form onSubmit={createFormula} style={{ border: "1px solid var(--line, #333)", borderRadius: "8px", padding: "12px", marginTop: "12px", display: "grid", gap: "8px" }}>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: "8px" }}>
                <label className="field">ID (lowercase slug)
                  <input required value={nf.id} onChange={(e) => setNf({ ...nf, id: e.target.value })} placeholder="e.g. paradox-reveal" />
                </label>
                <label className="field">Name
                  <input required value={nf.name} onChange={(e) => setNf({ ...nf, name: e.target.value })} placeholder="e.g. Paradox Reveal" />
                </label>
                <label className="field">Hook Pattern
                  <select value={nf.hook_pattern} onChange={(e) => setNf({ ...nf, hook_pattern: e.target.value })}>
                    <option value="question">question</option>
                    <option value="surprising_fact">surprising_fact</option>
                    <option value="myth_vs_reality">myth_vs_reality</option>
                    <option value="imagine">imagine</option>
                    <option value="countdown">countdown</option>
                  </select>
                </label>
                <label className="field">Narrative Arc
                  <select value={nf.narrative_arc} onChange={(e) => setNf({ ...nf, narrative_arc: e.target.value })}>
                    <option value="explainer">explainer</option>
                    <option value="story">story</option>
                    <option value="how_it_works">how_it_works</option>
                    <option value="what_if">what_if</option>
                  </select>
                </label>
                <label className="field">Visual Style
                  <select value={nf.visual_style} onChange={(e) => setNf({ ...nf, visual_style: e.target.value })}>
                    <option value="vox-explainer">vox-explainer</option>
                    <option value="blender-3d">blender-3d</option>
                    <option value="flat-2d">flat-2d</option>
                    <option value="stick-figure">stick-figure</option>
                    <option value="soft-clay">soft-clay</option>
                    <option value="dialogue-3d">dialogue-3d</option>
                  </select>
                </label>
                <label className="field">Audio Mood
                  <select value={nf.audio_mood} onChange={(e) => setNf({ ...nf, audio_mood: e.target.value })}>
                    <option value="curious">curious</option>
                    <option value="tense">tense</option>
                    <option value="warm">warm</option>
                    <option value="upbeat">upbeat</option>
                  </select>
                </label>
              </div>
              <button className="btn" disabled={busy === "create-formula"}>Save Formula</button>
            </form>
          )}

          <div style={{ overflowX: "auto", marginTop: "12px" }}>
            <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.92em" }}>
              <thead>
                <tr style={{ textAlign: "left", borderBottom: "1px solid var(--line, #333)" }}>
                  <th style={{ padding: "8px 6px" }}>Formula</th>
                  <th style={{ padding: "8px 6px" }}>Bundle (Hook · Arc · Style · Mood)</th>
                  <th style={{ padding: "8px 6px" }}>Videos</th>
                  <th style={{ padding: "8px 6px" }}>Win Rate</th>
                  <th style={{ padding: "8px 6px" }}>Hook Ret.</th>
                  <th style={{ padding: "8px 6px" }}>Avg % Viewed</th>
                  <th style={{ padding: "8px 6px" }}>Views Pctl</th>
                  <th style={{ padding: "8px 6px" }}>Status</th>
                </tr>
              </thead>
              <tbody>
                {formulas.map((f) => {
                  const st = f.stats || {};
                  const nextStatus = f.status === "active" ? "paused" : "active";
                  return (
                    <tr key={f.id} style={{ borderBottom: "1px solid var(--line, #222)" }}>
                      <td style={{ padding: "8px 6px" }}>
                        <strong>{f.name}</strong>
                        <div className="note" style={{ margin: 0 }}>{f.id} · v{f.version} · {f.origin}</div>
                      </td>
                      <td style={{ padding: "8px 6px" }}>
                        <span>{f.hook_pattern} · {f.narrative_arc} · {f.visual_style || "any"} · {f.audio_mood}</span>
                        <div className="note" style={{ margin: 0 }}>Title: {f.title_pattern} · Archetype: {f.topic_archetype}</div>
                      </td>
                      <td style={{ padding: "8px 6px" }}>{st.productions ?? 0} ({st.published ?? 0} pub)</td>
                      <td style={{ padding: "8px 6px" }}>
                        {fmtPct(st.win_rate)}
                        <div className="note" style={{ margin: 0 }}>{st.wins ?? 0}W / {st.losses ?? 0}L</div>
                      </td>
                      <td style={{ padding: "8px 6px" }}>{fmtPct(st.avg_hook_retention)}</td>
                      <td style={{ padding: "8px 6px" }}>{fmtPct(st.avg_view_pct)}</td>
                      <td style={{ padding: "8px 6px" }}>{st.avg_views_percentile ?? "—"}</td>
                      <td style={{ padding: "8px 6px" }}>
                        <button
                          type="button"
                          className="chip"
                          disabled={busy === `toggle-${f.id}`}
                          onClick={() => runAction(`toggle-${f.id}`, () => api(`/api/trends/formulas/${f.id}`, "PATCH", { status: nextStatus }), `Formula ${f.id} set to ${nextStatus}.`)}
                        >
                          {f.status}
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {tab === "outliers" && (
        <section className="panel">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: "12px", flexWrap: "wrap" }}>
            <h2>Educational Outlier Patterns (&ge;3x Channel Median)</h2>
            {jobs.outlier_scan && (
              <span className="note" style={{ margin: 0 }}>
                Last scan: {jobs.outlier_scan.status}
                {jobs.outlier_scan.result?.outliers_found != null ? ` · ${jobs.outlier_scan.result.outliers_found} outliers` : ""}
              </span>
            )}
          </div>
          {outliers.length === 0 ? (
            <p className="note">No breakout outliers recorded yet. Click &ldquo;Scan Outliers&rdquo; to inspect benchmark educational channels within the daily YouTube quota.</p>
          ) : (
            <div style={{ display: "grid", gap: "12px", marginTop: "12px" }}>
              {outliers.map((o) => {
                const pat = o.extracted_pattern || {};
                return (
                  <article key={o.id} style={{ border: "1px solid var(--line, #333)", borderRadius: "8px", padding: "12px" }}>
                    <div style={{ display: "flex", justifyContent: "space-between", gap: "12px", flexWrap: "wrap" }}>
                      <div>
                        <a href={o.url} target="_blank" rel="noreferrer"><strong>{o.title}</strong></a>{" "}
                        <span className="chip" style={{ fontSize: "0.8em" }}>{o.outlier_ratio}x median</span>
                        <div className="note" style={{ margin: "4px 0 0" }}>
                          {o.channel_title || o.channel_handle} · {fmtNum(o.views)} views (median {fmtNum(o.channel_median_views)})
                        </div>
                      </div>
                      <div style={{ display: "flex", gap: "6px", alignItems: "center" }}>
                        {o.style_ref_id ? (
                          <span className="chip">style: {o.style_ref_id}</span>
                        ) : (
                          <button
                            type="button"
                            className="chip"
                            disabled={busy === `style-${o.id}`}
                            onClick={() => {
                              if (!window.confirm("Confirm you may analyse this public reference video for numeric pacing/palette measurements only (no footage or script kept)?")) return;
                              runAction(`style-${o.id}`, () => api(`/api/trends/outliers/${o.id}/analyze-style`, "POST", { rights: true }), "Queued sandboxed style analysis.");
                            }}
                          >
                            Measure Style (Sandbox)
                          </button>
                        )}
                      </div>
                    </div>
                    <div style={{ display: "flex", gap: "6px", flexWrap: "wrap", marginTop: "8px" }}>
                      {pat.hook_archetype && <span className="chip">hook: {pat.hook_archetype}</span>}
                      {pat.title_pattern && <span className="chip">title: {pat.title_pattern}</span>}
                      {pat.visual_format && <span className="chip">visual: {pat.visual_format}</span>}
                      {o.formula_id && <span className="chip">formula: {o.formula_id}</span>}
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </section>
      )}
    </>
  );
}
