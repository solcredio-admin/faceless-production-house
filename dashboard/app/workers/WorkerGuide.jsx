"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { botPersona, roomLabel, taskBots, taskLabel, workerLook } from "../world/state.mjs";

const TASK_GROUPS = [
  {
    title: "Research and plan",
    tasks: [
      { code: "research", title: "Research topics", description: "Find candidate topics for active channels, score demand and growth, and save source evidence." },
      { code: "topic_qa", title: "Check topic quality", description: "Apply deterministic channel rules. Only topics that pass QA and the minimum score can enter production." },
      { code: "start_production", title: "Start a production", description: "Choose an unused, qualified topic and create a video project using that channel's learned format, hook, persona, and voice settings." },
      { code: "script", title: "Write and check the script", description: "Build a fact sheet from fetched sources, draft narration with the configured writer model, and check length, factual numbers, hook, specificity, and repetition." },
      { code: "storyboard", title: "Plan the scenes", description: "Turn the approved script into ordered scenes with narration and visual search prompts." },
    ],
  },
  {
    title: "Curated studio & style lab",
    tasks: [
      { code: "ingest", title: "Ingest uploaded media", description: "Sanitize and normalize user-uploaded talking-head videos or scripts inside the isolated sandbox." },
      { code: "transcribe", title: "Transcribe upload", description: "Run faster-whisper to produce word-level timings for the interactive cut editor." },
      { code: "detect", title: "Detect cuts & retakes", description: "Find pauses, silences, and repeated takes to pre-cut curated talking-head footage." },
      { code: "curated_storyboard", title: "Curated storyboard", description: "Direct scene cuts, callouts, and B-roll overlays for uploaded curated videos (runs on Mac when online)." },
      { code: "style_reference", title: "Analyze style reference", description: "Measure pacing, palette, and motion density from a reference clip in the sandbox to draft a new visual style." },
    ],
  },
  {
    title: "Make the video",
    tasks: [
      { code: "tts", title: "Record narration", description: "A speech worker uses Kokoro and the channel's configured voice and speed (or dual voices for dialogue channels) to generate narration." },
      { code: "subtitles", title: "Time the subtitles", description: "Align the script's exact words to the narration and check sync, reading speed, line length, and audio bounds." },
      { code: "assets", title: "Prepare visuals & audio", description: "Choose Blender 3D (when Mac is online) or Pixabay stock footage, and prepare mood-matched music and SFX cues." },
      { code: "animate", title: "Add motion graphics", description: "Create narration-timed text, count-ups, callouts, and Blender motion plans." },
      { code: "render", title: "Edit and render", description: "Render final video via Mac Blender 3D scenes + FFmpeg composite or emeruth stock FFmpeg renderer." },
      { code: "video_qa", title: "Run technical video checks", description: "Check resolution, aspect ratio, frame rate, duration, audio presence and loudness, file size, subtitles, black frames, and frozen frames." },
      { code: "metadata", title: "Prepare publishing details", description: "Create title options, a source-attributed description, hashtags, and thumbnail." },
      { code: "archive", title: "Archive the finished video", description: "Copy finished media to TrueNAS with sha256 verification and clean up aged local copies." },
      { code: "playback_check", title: "Verify stored playback", description: "Stream the archived video back from TrueNAS and verify it matches the rendered file before review." },
    ],
  },
  {
    title: "Review, publish, and learn",
    tasks: [
      { code: "bot_review", title: "Review video quality", description: "After a five-minute human review window, apply the strict feedback-guided review bar (fail-closed at 98% confidence)." },
      { code: "schedule", title: "Schedule approved videos", description: "Choose the next available posting slot for each enabled account, respecting daily quota and timezone." },
      { code: "publish", title: "Upload at the scheduled time", description: "Upload the approved video and metadata to YouTube, TikTok, or Instagram after verifying approval hashes." },
      { code: "verify", title: "Verify the upload", description: "Check the platform's processing result and record the published link or a clear failure reason." },
      { code: "analytics", title: "Collect video analytics", description: "Collect performance snapshots and retention curves at 24h, 48h, 7d, and 28d milestones." },
      { code: "portfolio", title: "Review channel performance", description: "Classify each channel (GROW / OPTIMIZE / PAUSE) and update bandit learning feedback." },
      { code: "watchdog", title: "Monitor system health", description: "Check workers, storage, services, and pipeline progress every 10 minutes; alert Telegram on open/resolve." },
      { code: "report", title: "Send production reports", description: "Prepare daily (20:00) and weekly (Mon 09:00 Manila) studio summaries." },
    ],
  },
];

function elapsed(seconds) {
  if (seconds == null) return "time unavailable";
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  return `${Math.floor(seconds / 3600)}h ago`;
}

function WorkerCard({ worker, subBots, allBots }) {
  const state = worker.state === "working" ? "Working" : worker.state === "down" ? "Offline" : worker.state === "off" ? "Off" : "Idle";
  const current = worker.state === "working"
    ? taskLabel(worker.job_kind) || "Task not reported"
    : worker.state === "down" ? "Worker is offline" : worker.state === "off" ? "Switched off" : "No active task";
  const done = worker.done_kind
    ? `${taskLabel(worker.done_kind)}${worker.done_target ? ` · ${worker.done_target}` : ""}`
    : "No completed task recorded";

  return (
    <article className="panel worker-card">
      <header className="worker-card-head">
        <div>
          <h3>{roomLabel(worker.kind)}</h3>
          <p className="worker-kinds">
            <code>{worker.name}</code>
            {worker.host && worker.host !== "emeruth" && <span className="status s-doing" style={{ marginLeft: "0.4rem" }}>{worker.host}</span>}
          </p>
        </div>
        <span className={`worker-state ${worker.state}`}>{state}</span>
      </header>

      {subBots.length > 0 && (
        <ul className="worker-subbot-pills" aria-label="Task bots in this room">
          {subBots.map((b) => {
            const lk = workerLook(b.w);
            const dot = b.w.state === "working" ? "dot-working" : b.w.state === "waiting" ? "dot-waiting" : b.w.state === "down" ? "dot-down" : lk.asleep ? "dot-asleep" : "dot-idle";
            return (
              <li key={b.id} title={`${botPersona(b.id, allBots)}: ${lk.say}`}>
                <i className={`w-dot ${dot}`} />
                <span>{botPersona(b.id, allBots)}</span>
                <em>{b.taskTitle}</em>
                {b.w.queued > 0 && <b>{b.w.queued}q</b>}
              </li>
            );
          })}
        </ul>
      )}

      <dl className="worker-details">
        <div className="worker-current">
          <dt>Current task</dt>
          <dd>{current}</dd>
          {worker.job_target && worker.state === "working" && (
            <dd className="worker-target">
              Target: {/^P-\d{4}-\d{2}-\d+$/.test(worker.job_target)
                ? <Link href={`/review/${worker.job_target}`}>{worker.job_target}</Link>
                : worker.job_target}
            </dd>
          )}
          {worker.job_seconds != null && worker.state === "working" && (
            <dd className="worker-target">Running for {elapsed(worker.job_seconds).replace(" ago", "")}</dd>
          )}
        </div>
        <div>
          <dt>Most recently completed</dt>
          <dd>{done}</dd>
        </div>
        <div>
          <dt>Completed</dt>
          <dd>{worker.done_today || 0} today · {worker.done_total || 0} total</dd>
        </div>
        <div>
          <dt>Waiting in queue</dt>
          <dd>{worker.queued || 0}</dd>
        </div>
        {worker.last_status && (
          <div>
            <dt>Last outcome</dt>
            <dd>{worker.last_status} · {elapsed(worker.last_ago_s)}</dd>
          </div>
        )}
      </dl>
    </article>
  );
}

export default function WorkerGuide() {
  const [data, setData] = useState(null);
  const [deadJobs, setDeadJobs] = useState([]);
  const [error, setError] = useState(null);
  const [opMsg, setOpMsg] = useState(null);
  const [busyJob, setBusyJob] = useState(null);

  const load = useCallback(async () => {
    try {
      const [wRes, dRes] = await Promise.all([
        fetch("/api/workers", { cache: "no-store" }),
        fetch("/api/ops?status=dead", { cache: "no-store" }),
      ]);
      const wJson = await wRes.json();
      if (!wRes.ok || wJson.error) throw new Error(wJson.error || `Worker status request failed (${wRes.status})`);
      setData(wJson);
      if (dRes.ok) {
        const dJson = await dRes.json().catch(() => []);
        if (Array.isArray(dJson)) setDeadJobs(dJson);
      }
      setError(null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to load worker status");
    }
  }, []);

  useEffect(() => {
    load();
    const timer = setInterval(load, 5000);
    return () => clearInterval(timer);
  }, [load]);

  const workers = data?.workers || null;
  const allBots = useMemo(() => taskBots(workers || [], data?.queued_by_kind || {}), [workers, data?.queued_by_kind]);

  async function retryJob(jobId) {
    setBusyJob(jobId); setOpMsg(null);
    try {
      const res = await fetch("/api/ops", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "retry_job", job_id: jobId }),
      });
      const out = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(out.error || "Could not retry job.");
      setOpMsg(`Job #${jobId} re-queued.`);
      await load();
    } catch (e) {
      setOpMsg(`Retry failed: ${e.message}`);
    } finally {
      setBusyJob(null);
    }
  }

  async function runFeeder() {
    setBusyJob("feed"); setOpMsg(null);
    try {
      const res = await fetch("/api/ops", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "feed" }),
      });
      const out = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(out.error || "Could not trigger feeder.");
      const n = Array.isArray(out.queued) ? out.queued.length : 0;
      setOpMsg(n ? `Feeder queued ${n} new job${n === 1 ? "" : "s"}.` : "Feeder ran: pipeline is already topped up.");
      await load();
    } catch (e) {
      setOpMsg(`Feeder failed: ${e.message}`);
    } finally {
      setBusyJob(null);
    }
  }

  return (
    <div className="worker-guide">
      <div className="ops-bar">
        <div className="ops-buttons">
          <Link className="btn ghost compact" href="/">← Open 3D Worker Town</Link>
          <button type="button" className="btn ghost compact" disabled={busyJob === "feed"} onClick={runFeeder}>
            {busyJob === "feed" ? "Running feeder…" : "Run pipeline feeder now"}
          </button>
        </div>
        {opMsg && <p className="ok-note" role="status">{opMsg}</p>}
      </div>

      {deadJobs.length > 0 && (
        <section className="panel waiting" style={{ marginTop: "1rem" }}>
          <h2>Dead-letter jobs needing attention ({deadJobs.length})</h2>
          <p className="note">Production stages auto-heal after 10 minutes, or you can retry any dead job immediately.</p>
          <div className="scroll" tabIndex={0}>
            <table className="users">
              <thead><tr><th>Job</th><th>Stage</th><th>Target</th><th>Error</th><th>Action</th></tr></thead>
              <tbody>
                {deadJobs.slice(0, 20).map((j) => {
                  const target = j.payload?.production_id || j.payload?.channel_id || j.payload?.publication_id || "–";
                  return (
                    <tr key={j.id}>
                      <td>#{j.id}</td>
                      <td><code>{j.kind}</code></td>
                      <td>{/^P-\d{4}-\d{2}-\d+$/.test(String(target)) ? <Link href={`/review/${target}`}>{target}</Link> : target}</td>
                      <td className="error" style={{ maxWidth: "24rem" }}>{String(j.error || "Unknown error").slice(0, 160)}</td>
                      <td>
                        <button type="button" className="link compact" disabled={busyJob === j.id} onClick={() => retryJob(j.id)}>
                          {busyJob === j.id ? "Retrying…" : "Retry"}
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

      <section className="worker-live">
        <header className="worker-section-head">
          <h2>Live worker crew ({workers ? `${workers.length} rooms · ${allBots.length} task bots` : "loading"})</h2>
          <p className="note">Refreshes every 5 seconds. Every worker and every task in a multi-task room has its own bot and bed in Worker Town.</p>
        </header>
        {error && <p className="error">Couldn't load live worker status: {error}</p>}
        {!workers && !error && <p className="note">Connecting to the worker service...</p>}
        {workers && workers.length === 0 && <p className="note">No workers are currently registered.</p>}
        {workers?.length > 0 && (
          <div className="worker-card-grid">
            {workers.map((worker, i) => (
              <WorkerCard
                key={worker.name}
                worker={worker}
                subBots={allBots.filter((b) => b.i === i)}
                allBots={allBots}
              />
            ))}
          </div>
        )}
      </section>

      <div className="worker-task-groups">
        {TASK_GROUPS.map((group) => (
          <section className="worker-task-group" key={group.title}>
            <h2>{group.title}</h2>
            <div className="worker-task-grid">
              {group.tasks.map((task) => (
                <article className="worker-task" key={task.code}>
                  <div className="worker-task-title">
                    <h3>{task.title}</h3>
                    <code>{task.code}</code>
                  </div>
                  <p>{task.description}</p>
                </article>
              ))}
            </div>
          </section>
        ))}
      </div>
    </div>
  );
}
