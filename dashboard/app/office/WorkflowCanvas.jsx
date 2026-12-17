"use client";

const STAGES = [
  { title: "Research", kind: "research", icon: "⌕", color: "#e56b42", detail: "Discover channel topics" },
  { title: "Topic QA", kind: "topic_qa", icon: "✓", color: "#e5a13c", detail: "Score and validate ideas" },
  { title: "Start production", kind: "start_production", icon: "▶", color: "#4b8fd1", detail: "Create a video project" },
  { title: "Write script", kind: "script", icon: "T", color: "#826bd1", detail: "Draft from verified facts" },
  { title: "Storyboard", kind: "storyboard", icon: "▤", color: "#826bd1", detail: "Plan each scene" },
  { title: "Voice + captions", kinds: ["tts", "subtitles"], icon: "♫", color: "#b569bd", detail: "Narration and timed subtitles" },
  { title: "Find footage", kind: "assets", icon: "▧", color: "#4ca889", detail: "Match visuals to scenes" },
  { title: "Animate scenes", kind: "animate", icon: "✦", color: "#4ca889", detail: "Build motion graphics" },
  { title: "Render video", kind: "render", icon: "▣", color: "#4b8fd1", detail: "Edit and export" },
  { title: "Technical QA", kind: "video_qa", icon: "✓", color: "#3d9b73", detail: "Check format and playback" },
  { title: "Write metadata", kind: "metadata", icon: "{ }", color: "#826bd1", detail: "Titles, description, tags" },
  { title: "NAS playback", kinds: ["playback_check", "archive", "archiver"], icon: "▷", color: "#4b8fd1", detail: "Archive and test the render" },
  { title: "Review bot", kind: "bot_review", icon: "✧", color: "#e5a13c", detail: "Feedback-guided quality review" },
  { title: "Approve + schedule", kind: "schedule", icon: "✓", color: "#3d9b73", detail: "Approval required before upload" },
  { title: "Publish video", kind: "publish", icon: "↑", color: "#3d9b73", detail: "Upload to the connected channel" },
  { title: "Verify upload", kind: "verify", icon: "↻", color: "#4b8fd1", detail: "Confirm the post is live" },
  { title: "Analytics + learning", kinds: ["analytics", "portfolio"], icon: "↗", color: "#826bd1", detail: "Use results to guide new work" },
  { title: "Monitor + reports", kinds: ["watchdog", "report"], icon: "!", color: "#77818b", detail: "Watch health and report status" },
];

const NODE_W = 190, NODE_H = 104, START_X = 55, PITCH_X = 245, ROW_Y = [135, 390, 645];
const REVIEW_FEEDBACK_SOURCE = 12, LEARNING_FEEDBACK_SOURCE = 16;

function nodePosition(index) {
  const row = Math.floor(index / 6), position = index % 6;
  const column = row % 2 === 0 ? position : 5 - position;
  return { x: START_X + column * PITCH_X, y: ROW_Y[row] };
}

function linkPath(from, to) {
  const a = nodePosition(from), b = nodePosition(to);
  if (a.y === b.y) {
    const forward = b.x > a.x;
    return `M${a.x + (forward ? NODE_W : 0)},${a.y + NODE_H / 2} H${b.x + (forward ? 0 : NODE_W)}`;
  }
  return `M${a.x + NODE_W / 2},${a.y + NODE_H} V${b.y}`;
}

function wrapDetail(detail) {
  const maxCharacters = 21;
  const lines = [""];
  for (const word of detail.split(" ")) {
    const lastLine = lines.length - 1;
    if (lines[lastLine] && `${lines[lastLine]} ${word}`.length > maxCharacters) lines.push(word);
    else lines[lastLine] = lines[lastLine] ? `${lines[lastLine]} ${word}` : word;
  }
  return lines;
}

function nodeStatus(stage, workers, queuedByKind) {
  const kinds = stage.kinds || [stage.kind];
  const assigned = workers.filter((worker) => (worker.kind || "").split("+").some((kind) => kinds.includes(kind)));
  const running = workers.filter((worker) => worker.state === "working" && kinds.includes(worker.job_kind));
  const queued = kinds.reduce((count, kind) => count + (queuedByKind?.[kind] || 0), 0);
  const offline = assigned.length > 0 && assigned.every((worker) => worker.state === "down");
  return {
    assigned: assigned.length,
    running: running.length,
    queued,
    state: running.length ? "running" : queued ? "queued" : offline ? "offline" : "ready",
  };
}

export default function WorkflowCanvas({ workers = [], jobs = {}, queuedByKind = {} }) {
  const active = workers.filter((worker) => worker.state === "working").length;
  const statuses = STAGES.map((stage) => nodeStatus(stage, workers, queuedByKind));

  return (
    <section className="workflow-canvas" aria-label="Production automation workflow">
      <svg viewBox="0 0 1540 875" role="img"
        aria-label={`Pipeline from research through publishing, verification, analytics, and feedback. ${active} workers active and ${jobs.queued || 0} jobs queued.`}>
        <defs>
          <marker id="workflow-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
            <path d="M0 0L10 5L0 10Z" fill="#8a9097" />
          </marker>
          <marker id="workflow-active-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="8" markerHeight="8" markerUnits="userSpaceOnUse" orient="auto-start-reverse">
            <path d="M0 0L10 5L0 10Z" fill="#ea7048" />
          </marker>
        </defs>
        <g className="workflow-links" fill="none" markerEnd="url(#workflow-arrow)">
          {STAGES.slice(0, -1).map((_, index) => (
            <path key={`link-${index}`} className={`workflow-link${statuses[index].running ? " is-active" : ""}`}
              d={linkPath(index, index + 1)} markerEnd={statuses[index].running ? "url(#workflow-active-arrow)" : undefined} />
          ))}
          <path className={`workflow-link workflow-feedback${statuses[LEARNING_FEEDBACK_SOURCE].running ? " is-active" : ""}`}
            d="M1130,749 V820 H1510 V95 H150 V135"
            markerEnd={statuses[LEARNING_FEEDBACK_SOURCE].running ? "url(#workflow-active-arrow)" : undefined} />
          <path className={`workflow-link workflow-feedback${statuses[REVIEW_FEEDBACK_SOURCE].running ? " is-active" : ""}`}
            d="M55,697 H28 V95 H885 V135"
            markerEnd={statuses[REVIEW_FEEDBACK_SOURCE].running ? "url(#workflow-active-arrow)" : undefined} />
        </g>
        <g className="workflow-link-labels">
          <text x="460" y="87">review feedback</text>
        </g>
        {STAGES.map((stage, index) => {
          const { x, y } = nodePosition(index);
          const status = statuses[index];
          const detailLines = wrapDetail(stage.detail);
          const detail = status.running ? `${status.running} active · ${status.queued} queued`
            : status.queued ? `${status.queued} queued`
              : status.assigned ? `${status.assigned} assigned · idle` : "Waiting for work";
          return (
            <g key={stage.title} className={`workflow-node state-${status.state}`}
              transform={`translate(${x},${y})`} aria-label={`${stage.title}: ${detail}`}>
              <rect className="workflow-card" width={NODE_W} height={NODE_H} rx="10" />
              <rect className="workflow-icon-tile" x="14" y="14" width="38" height="38" rx="8" fill={stage.color} />
              <text className="workflow-icon" x="33" y="40" textAnchor="middle">{stage.icon}</text>
              <text className="workflow-title" x="62" y="31">{stage.title}</text>
              <text className="workflow-detail" x="62" aria-label={stage.detail}>
                {detailLines.map((line, lineIndex) => (
                  <tspan key={lineIndex} x="62" y={detailLines.length === 1 ? 54 : 47 + lineIndex * 12}>{line}</tspan>
                ))}
              </text>
              <line className="workflow-divider" x1="14" y1="70" x2={NODE_W - 14} y2="70" />
              <circle className="workflow-task-pulse" cx="20" cy="84" r="4" />
              <circle className="workflow-status-dot" cx="20" cy="84" r="4" />
              <text className="workflow-status" x="31" y="88">{detail}</text>
              <circle className="workflow-port" cx="0" cy={NODE_H / 2} r="5" />
              <circle className="workflow-port" cx={NODE_W} cy={NODE_H / 2} r="5" />
            </g>
          );
        })}
      </svg>
    </section>
  );
}
