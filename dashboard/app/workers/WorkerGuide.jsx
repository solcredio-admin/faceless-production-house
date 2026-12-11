"use client";

import { useEffect, useState } from "react";

const TASK_GROUPS = [
  {
    title: "Research and plan",
    tasks: [
      { code: "research", title: "Research topics", description: "Find candidate topics for active channels, score demand and growth, and save source evidence." },
      { code: "topic_qa", title: "Check topic quality", description: "Apply deterministic channel rules. Only topics that pass QA and the minimum score can enter production." },
      { code: "start_production", title: "Start a production", description: "Choose an unused, qualified topic and create a video project using that channel's learned format, hook, persona, and voice settings." },
      { code: "script", title: "Write and check the script", description: "The script crew builds a fact sheet from fetched sources, drafts narration with the configured writer model, and checks its length, factual numbers, hook, specificity, and repetition." },
      { code: "storyboard", title: "Plan the scenes", description: "Turn the approved script into ordered scenes with narration and visual search prompts." },
    ],
  },
  {
    title: "Make the video",
    tasks: [
      { code: "tts", title: "Record narration", description: "A separate speech worker uses Kokoro and the channel's configured voice and speed to generate narration." },
      { code: "subtitles", title: "Time the subtitles", description: "Align the script's exact words to the narration and check sync, reading speed, line length, and audio bounds." },
      { code: "assets", title: "Find stock footage", description: "Find and save relevant licensed stock footage for every scene. Missing footage blocks rendering rather than substituting an animated background." },
      { code: "animate", title: "Add motion graphics", description: "Create narration-timed text and graphic overlays to complement the footage." },
      { code: "render", title: "Edit and render", description: "The render-only Studio Crew uses FFmpeg to combine prepared footage, scene timing, narration, and subtitles into the final video; script writing and speech generation run in separate workers." },
      { code: "video_qa", title: "Run technical video checks", description: "Check resolution, vertical format, frame rate, duration, audio presence and levels, file size, subtitle presence, black frames, and frozen frames." },
      { code: "metadata", title: "Prepare publishing details", description: "Create title options, a source-attributed description, and hashtags. The finished video is sent to Telegram after archive and playback checks." },
      { code: "archive", title: "Archive the finished video", description: "The archiver copies finished media to TrueNAS; the pipeline waits for that copy before continuing." },
      { code: "playback_check", title: "Verify stored playback", description: "Read the archived video from TrueNAS and verify it matches the rendered file before it enters review." },
    ],
  },
  {
    title: "Review and publish",
    tasks: [
      { code: "bot_review", title: "Review video quality", description: "After a five-minute human review window, apply the strict, feedback-guided review bar to script, storyboard, facts, and technical checks. Uncertain results do not pass; the bot cannot approve based only on visual or voice quality it cannot inspect." },
      { code: "schedule", title: "Schedule approved videos", description: "Choose the next available posting slot for each enabled account, respecting the channel's daily limit and timezone." },
      { code: "publish", title: "Upload at the scheduled time", description: "Upload the approved video and its metadata to the connected platform account." },
      { code: "verify", title: "Verify the upload", description: "Check the platform's processing result and record the published link or a clear failure reason." },
    ],
  },
  {
    title: "Learn and keep the system healthy",
    tasks: [
      { code: "analytics", title: "Collect video analytics", description: "Collect available performance metrics at configured age milestones and score videos against channel peers." },
      { code: "portfolio", title: "Review channel performance", description: "Classify each channel from its recent views, retention, trend, and budget, then update the feedback used for future production." },
      { code: "watchdog", title: "Monitor system health", description: "Check workers, storage, services, and pipeline progress; send Telegram alerts when a problem opens or clears." },
      { code: "report", title: "Send production reports", description: "Prepare daily or weekly summaries of production, decisions, learning, publishing, storage, and costs." },
    ],
  },
];

const TASK_LABELS = Object.fromEntries(TASK_GROUPS.flatMap((group) => group.tasks.map((task) => [task.code, task.title])));

function taskLabel(code) {
  return TASK_LABELS[code] || String(code || "").replaceAll("_", " ");
}

function elapsed(seconds) {
  if (seconds == null) return "time unavailable";
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  return `${Math.floor(seconds / 3600)}h ago`;
}

function WorkerCard({ worker }) {
  const state = worker.state === "working" ? "Working" : worker.state === "down" ? "Offline" : worker.state === "off" ? "Off" : "Idle";
  const current = worker.state === "working"
    ? taskLabel(worker.job_kind) || "Task not reported"
    : worker.state === "down" ? "Worker is offline" : worker.state === "off" ? "Switched off" : "No active task";
  const done = worker.done_kind
    ? `${taskLabel(worker.done_kind)}${worker.done_target ? ` - ${worker.done_target}` : ""}`
    : "No completed task recorded";
  const kinds = String(worker.kind || "").split("+").filter(Boolean).map(taskLabel);

  return (
    <article className="panel worker-card">
      <header className="worker-card-head">
        <div>
          <h3>{worker.name}</h3>
          {kinds.length > 0 && <p className="worker-kinds">{kinds.join(" · ")}</p>}
        </div>
        <span className={`worker-state ${worker.state}`}>{state}</span>
      </header>
      <dl className="worker-details">
        <div className="worker-current">
          <dt>Current task</dt>
          <dd>{current}</dd>
          {worker.job_target && worker.state === "working" && <dd className="worker-target">Target: {worker.job_target}</dd>}
          {worker.job_seconds != null && worker.state === "working" && <dd className="worker-target">Running for {elapsed(worker.job_seconds).replace(" ago", "")}</dd>}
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
  const [workers, setWorkers] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const response = await fetch("/api/workers", { cache: "no-store" });
        const result = await response.json();
        if (!response.ok || result.error) throw new Error(result.error || `Worker status request failed (${response.status})`);
        if (active) {
          setWorkers(result.workers || []);
          setError(null);
        }
      } catch (cause) {
        if (active) setError(cause instanceof Error ? cause.message : "Unable to load worker status");
      }
    };
    load();
    const timer = setInterval(load, 5000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, []);

  return (
    <div className="worker-guide">
      <section className="worker-live">
        <header className="worker-section-head">
          <h2>Live worker status</h2>
          <p className="note">Refreshes every 5 seconds. Each worker has a task-themed room and returns to the sleeping quarters after 15 idle minutes. Completion counts show today's and all-time successful jobs.</p>
        </header>
        {error && <p className="error">Couldn't load live worker status: {error}</p>}
        {!workers && !error && <p className="note">Connecting to the worker service...</p>}
        {workers && workers.length === 0 && <p className="note">No workers are currently registered.</p>}
        {workers?.length > 0 && (
          <div className="worker-card-grid">
            {workers.map((worker) => <WorkerCard key={worker.name} worker={worker} />)}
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
