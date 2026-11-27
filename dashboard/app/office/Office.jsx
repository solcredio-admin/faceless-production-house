"use client";
import { useEffect, useState } from "react";

// One desk per worker role. Positions are % of the office floor.
const ROLES = [
  { match: /-research-\d+$/, role: "Researcher", color: "#38bdf8", desk: [8, 14] },
  { match: /-topic_qa-\d+$/, role: "Fact checker", color: "#a78bfa", desk: [28, 14] },
  { match: /-start_production-\d+$/, role: "Producer", color: "#f472b6", desk: [48, 14] },
  { match: /-script-storyboard/, role: "Studio crew", color: "#f2b33d", desk: [8, 46] },
  { match: /-assets-\d+$/, role: "Art director", color: "#34d399", desk: [28, 46] },
  { match: /-animate-\d+$/, role: "Animator", color: "#fb923c", desk: [48, 46] },
  { match: /-playback_check-\d+$/, role: "Projectionist", color: "#60a5fa", desk: [8, 78] },
  { match: /-schedule-publish-verify-\d+$/, role: "Publisher", color: "#e879f9", desk: [28, 78] },
  { match: /-analytics-portfolio-\d+$/, role: "Analyst", color: "#facc15", desk: [48, 78] },
  { match: /archiver/, role: "Archivist", color: "#94a3b8", desk: [68, 78] },
];
const JOB_LABEL = {
  research: "researching", topic_qa: "checking topics", start_production: "starting a video", script: "writing a script",
  storyboard: "storyboarding", tts: "recording narration", subtitles: "timing subtitles", render: "editing video",
  video_qa: "checking the video", metadata: "writing titles", assets: "finding footage", animate: "animating",
  playback_check: "test-playing", schedule: "scheduling", publish: "uploading", verify: "verifying upload",
  analytics: "reading analytics", portfolio: "reviewing channels",
};
const BEDS = [[78, 12], [88, 12], [78, 26], [88, 26], [78, 40], [88, 40], [78, 54], [88, 54], [68, 26], [68, 40]];
const REPAIR = [[84, 80], [92, 80], [84, 90], [92, 90]];

function layout(workers) {
  let bed = 0, fix = 0;
  return workers.map((w) => {
    const r = ROLES.find((x) => x.match.test(w.name));
    if (!r) return null;
    const spot = w.state === "working" ? r.desk : w.state === "down" ? REPAIR[fix++ % REPAIR.length] : BEDS[bed++ % BEDS.length];
    return { ...w, ...r, spot, doing: w.state === "working" ? JOB_LABEL[w.job_kind] || w.job_kind : w.state === "down" ? "not checking in" : "napping" };
  }).filter(Boolean);
}

export default function Office() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    let alive = true;
    const load = () => fetch("/api/workers").then((r) => r.json()).then((d) => {
      if (!alive) return;
      if (d.error) setError(d.error); else { setData(d); setError(null); }
    }).catch((e) => alive && setError(e.message));
    load();
    const t = setInterval(load, 4000);
    return () => { alive = false; clearInterval(t); };
  }, []);

  const bots = data ? layout(data.workers) : [];
  const busy = bots.filter((b) => b.state === "working").length;
  return (
    <section>
      {error && <p className="error">Can't reach the workers right now: {error}</p>}
      <p className="note">
        {data ? `${busy} of ${bots.length} bots working · ${data.jobs.queued || 0} jobs waiting · ${data.jobs.dead || 0} need a human` : "Loading…"}
      </p>
      <div className="floor" role="img" aria-label={`Office floor: ${busy} bots working`}>
        {ROLES.map((r) => (
          <div key={r.role} className="desk" style={{ left: `${r.desk[0]}%`, top: `${r.desk[1]}%` }}>
            <div className="monitor" />
            <span className="desk-label">{r.role}</span>
          </div>
        ))}
        <div className="zone quarters"><span>Sleeping quarters</span></div>
        <div className="zone repair"><span>Repair bay</span></div>
        {BEDS.map(([x, y], i) => <div key={i} className="bed" style={{ left: `${x}%`, top: `${y + 6}%` }} />)}
        {bots.map((b) => (
          <div key={b.name} className={`bot ${b.state}`} style={{ left: `${b.spot[0] + 2}%`, top: `${b.spot[1] - 2}%`, "--c": b.color }}
               title={`${b.role}: ${b.doing}${b.job_target ? ` (${b.job_target})` : ""}`}>
            <div className="antenna" />
            <div className="head"><i /><i /></div>
            <div className="body" />
            {b.state === "idle" && <span className="zzz">z z</span>}
            {b.state === "down" && <span className="spark">!</span>}
          </div>
        ))}
      </div>
      <ul className="legend">
        {bots.map((b) => (
          <li key={b.name}><span className="dot" style={{ background: b.color }} />{b.role}: {b.doing}{b.job_target ? ` · ${b.job_target}` : ""}</li>
        ))}
      </ul>
    </section>
  );
}
