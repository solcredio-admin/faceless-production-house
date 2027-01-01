import { shouldReturnToQuarters } from "../../lib/worker-room.mjs";

export const JOB = {
  research: "researching", topic_qa: "checking topics", start_production: "starting a video", script: "writing a script",
  storyboard: "storyboarding", curated_storyboard: "directing curated scenes", ingest: "ingesting upload",
  transcribe: "transcribing audio", detect: "detecting cuts", tts: "recording narration", subtitles: "timing subtitles",
  assets: "finding footage", animate: "animating", render: "rendering video", video_qa: "checking video quality",
  metadata: "writing titles", bot_review: "auto-reviewing video", archive: "archiving to NAS", archiver: "archiving to NAS",
  playback_check: "test-playing", schedule: "scheduling", publish: "uploading", verify: "verifying upload",
  analytics: "reading analytics", portfolio: "reviewing channels", watchdog: "checking health", report: "writing report",
  style_reference: "analyzing style", noop: "idling (test)", sleep: "resting (test)", fail: "testing retries",
};

export const TASK_LABELS = {
  research: "Research", topic_qa: "Topic QA", start_production: "Production Start", script: "Script",
  storyboard: "Storyboard", curated_storyboard: "Curated Storyboard", ingest: "Ingest",
  transcribe: "Transcribe", detect: "Cut Detect", tts: "Voice (TTS)", subtitles: "Subtitles",
  assets: "Assets", animate: "Animate", render: "Render", video_qa: "Video QA",
  metadata: "Metadata", bot_review: "Review Bot", archive: "Archiver", archiver: "Archiver",
  playback_check: "Playback Check", schedule: "Scheduler", publish: "Publisher", verify: "Verifier",
  analytics: "Analytics", portfolio: "Portfolio", watchdog: "Watchdog", report: "Reports",
  style_reference: "Style Analyzer", noop: "No-op", sleep: "Sleep", fail: "Retry Test",
};
export const taskLabel = (code = "") => TASK_LABELS[code] || String(code || "").replaceAll("_", " ");

const ACTIVITY = {
  script: "typing", storyboard: "typing", curated_storyboard: "typing", metadata: "typing", report: "typing",
  research: "reading", topic_qa: "reading", style_reference: "reading",
  video_qa: "reviewing", playback_check: "reviewing", bot_review: "reviewing", analytics: "reviewing", portfolio: "reviewing", watchdog: "reviewing",
  render: "processing", tts: "processing", subtitles: "processing", ingest: "processing", transcribe: "processing", detect: "processing", archive: "processing", animate: "processing", assets: "processing",
  schedule: "working", publish: "working", verify: "working", start_production: "working",
};

// Same room names as the classic town, plus curated upload and style lab rooms.
export const ROOM_LABELS = {
  research: "Research Cabin", topic_qa: "Fact-check Studio", script: "Script Studio", storyboard: "Storyboard Studio",
  archive: "Archive Cabin", archiver: "Archive Cabin", assets: "Footage Atelier", animate: "Animation Studio",
  "tts+subtitles": "Voice & Caption Booth", playback_check: "Screening Room", render: "Editing Studio",
  "schedule+publish+verify": "Publishing Office", start_production: "Production Office",
  "analytics+portfolio": "Analytics House", "video_qa+metadata+bot_review": "Quality Lab",
  "watchdog+report": "Operations Watch",
  "ingest+transcribe+detect+curated_storyboard": "Curated Studio",
  curated_storyboard: "Curated Storyboard",
  style_reference: "Style Lab",
  noop: "Utility Hut", sleep: "Utility Hut", fail: "Retry Workshop",
};
export const roomLabel = (kind = "") => ROOM_LABELS[kind] || kind.split("+").map((p) => p.replaceAll("_", " ")).join(" & ") || "Worker Hut";
export const roleName = roomLabel;

const PURPOSES = {
  start_production: "Starts a video: picks the best QA-passed topic and the template, hook and voice.",
  research: "Finds fresh topics from Wikipedia categories, RSS feeds, and YouTube charts.",
  topic_qa: "Topic QA: audience, source material, sensitivity and advertiser fit.",
  analytics: "Reads audience analytics and scores the channels.",
  portfolio: "Classifies channel performance (GROW / OPTIMIZE / PAUSE) and updates learning feedback.",
  script: "Writes each video's script from a verified fact sheet.",
  storyboard: "Splits the script into ordered scenes for the 3D director.",
  curated_storyboard: "Plans visual scenes and cuts for uploaded curated videos.",
  ingest: "Sanitizes and ingests uploaded talking-head videos and scripts.",
  transcribe: "Transcribes curated uploads with word-level timings.",
  detect: "Detects pauses, retakes, and clean cut points in curated videos.",
  assets: "Reviews the script before drawing and prepares the Blender scene plan.",
  animate: "Overlays word-synced hooks, callouts, and motion plans.",
  tts: "Records narration with per-channel Kokoro voices.",
  subtitles: "Aligns script words to audio and validates subtitle sync.",
  render: "Draws every scene in Blender on emeruth and composites subtitles and audio with FFmpeg.",
  playback_check: "Test-plays each finished video from the NAS before review.",
  schedule: "Assigns approved videos to the next available channel slot.",
  publish: "Uploads scheduled videos to YouTube, TikTok, or Instagram.",
  verify: "Confirms platform processing and records the live video link.",
  archive: "Verified copies, retention, and housekeeping on the NAS.",
  archiver: "Verified copies, retention, and housekeeping on the NAS.",
  video_qa: "Runs technical video QA (resolution, loudness, black/frozen frames).",
  metadata: "Generates titles, descriptions, hashtags, and thumbnails.",
  bot_review: "Runs feedback-guided autonomous quality review (fail-closed).",
  watchdog: "Watches health every 10 minutes and opens/resolves Telegram alerts.",
  report: "Compiles daily and weekly studio reports.",
  style_reference: "Analyzes reference clips inside the sandbox to draft visual styles.",
};
export const purposeFor = (kind = "") => {
  const parts = kind.split("+").filter(Boolean);
  if (parts.length === 1 && PURPOSES[parts[0]]) return PURPOSES[parts[0]];
  const matched = parts.find((k) => PURPOSES[k]);
  return matched ? PURPOSES[matched] : "A worker room for this job kind.";
};

// Where the existing dashboard handles that kind of work.
export const hrefFor = (kind = "") => {
  const k = kind.split("+");
  if (k.some((x) => ["analytics", "portfolio"].includes(x))) return "/portfolio?tab=stats";
  if (k.some((x) => ["watchdog", "report"].includes(x))) return "/portfolio?tab=reports";
  if (k.some((x) => ["schedule", "publish", "verify"].includes(x))) return "/schedule";
  if (k.some((x) => ["playback_check", "video_qa", "bot_review", "ingest", "transcribe", "detect", "curated_storyboard"].includes(x))) return "/review";
  if (k.some((x) => ["research", "topic_qa"].includes(x))) return "/review?status=topics";
  if (k.includes("style_reference")) return "/styles";
  return "/workers";
};

// Pure view of a worker or task-bot row: which animation and LED face to show. Never invents state; anything unrecognised is "unknown".
export function workerLook(w) {
  const first = (w.job_kind || "").split("+")[0], job = JOB[w.job_kind] || w.job_kind;
  if (w.state === "off") return { anim: "sleeping", face: "sleepy", say: "switched off, sleeping", asleep: true };
  if (w.state === "down") return { anim: "error", face: "broken", say: "not checking in" };
  if (w.state === "waiting") return { anim: "waiting", face: "focused", say: `${w.queued || 1} queued, waiting for runner` };
  if (w.state === "working") {
    const anim = ACTIVITY[first] || "working";
    if ((w.queued || 0) > 25 || (w.job_seconds || 0) > 600) return { anim, face: "dizzy", say: `${job}, overworked` };
    if ((w.queued || 0) > 10) return { anim, face: "stressed", say: `${job}, ${w.queued} jobs waiting` };
    if ((w.job_seconds || 0) > 240) return { anim, face: "intense", say: `${job}, long job` };
    if (w.job_seconds != null && w.job_seconds < 20) return { anim, face: "excited", say: `starting: ${job}` };
    return { anim, face: "focused", say: job };
  }
  if (w.state !== "idle" && w.state != null) return { anim: "idle", face: "unknown", say: "status unavailable" };
  if (shouldReturnToQuarters(w)) return { anim: "sleeping", face: "sleepy", say: "sleeping in the quarters", asleep: true };
  const ago = w.last_ago_s;
  if (w.last_status === "done" && ago != null && ago < 60) return { anim: "celebrating", face: w.done_today >= 50 ? "love" : "happy", say: "just finished a job" };
  if ((w.last_status === "dead" || w.last_status === "failed") && ago != null && ago < 900) return { anim: "error", face: "upset", say: "a job failed" };
  return ago > 480 ? { anim: "idle", face: "bored", say: "idle" } : { anim: "idle", face: "idle", say: "idle" };
}

// Counts and recent activity for the HUD, straight from the worker rows and job status counts.
export function summarize(workers, jobs = {}, queuedByKind = {}) {
  const c = { working: 0, idle: 0, asleep: 0, down: 0 };
  for (const w of workers) {
    if (w.state === "working") c.working++;
    else if (w.state === "down") c.down++;
    else if (workerLook(w).asleep) c.asleep++;
    else c.idle++;
  }
  const bots = taskBots(workers, queuedByKind);
  const recent = workers.filter((w) => Number.isFinite(w.last_ago_s) && w.last_status)
    .sort((a, b) => a.last_ago_s - b.last_ago_s).slice(0, 6)
    .map((w) => ({
      id: w.name,
      name: persona(w.name, workers),
      role: roleName(w.kind),
      task: w.done_kind ? taskLabel(w.done_kind) : null,
      target: w.done_target || null,
      status: w.last_status,
      ago: w.last_ago_s,
    }));
  return { ...c, bots: bots.length, rooms: workers.length, queued: jobs.queued ?? 0, dead: jobs.dead ?? 0, recent };
}

// Display nicknames only (biblical names, in a stable order). The real worker id stays in the panels; nothing operational depends on it.
const NAMES = [
  "Gideon", "Miriam", "Elijah", "Naomi", "Caleb", "Deborah", "Silas", "Ruth", "Jonah", "Esther",
  "Micah", "Hannah", "Asher", "Lydia", "Levi", "Tabitha", "Boaz", "Priscilla", "Eli", "Abigail",
  "Jude", "Rebekah", "Titus", "Leah", "Reuben", "Martha", "Josiah", "Dinah", "Amos", "Zipporah",
  "Ezra", "Phoebe", "Nathan", "Rachel", "Simon", "Tamar", "Joel", "Kezia", "Seth", "Naarah",
];
export const persona = (name, workers) => {
  const i = workers.map((w) => w.name).sort().indexOf(name);
  return i < 0 ? name : NAMES[i % NAMES.length] + (i >= NAMES.length ? ` ${Math.floor(i / NAMES.length) + 1}` : "");
};

export const botPersona = (botId, bots) => {
  const i = bots.map((b) => b.id).sort().indexOf(botId);
  return i < 0 ? botId : NAMES[i % NAMES.length] + (i >= NAMES.length ? ` ${Math.floor(i / NAMES.length) + 1}` : "");
};

// One bot per worker AND per task: every job kind a worker handles gets its own bot with per-task queue count,
// targeted celebration/error feedback, waiting cue when its task is queued behind a sibling, and its own bed when resting.
export function taskBots(workers, queuedByKind = {}) {
  const out = [];
  workers.forEach((w, i) => {
    const kinds = (w.kind || "").split("+").filter(Boolean);
    const list = kinds.length ? kinds : ["worker"];
    const multi = list.length > 1;
    const active = (w.job_kind || "").split("+")[0];
    const doneKind = (w.done_kind || "").split("+")[0];
    list.forEach((k, j) => {
      const botIndex = out.length;
      const taskQueued = k in queuedByKind ? queuedByKind[k] : (multi ? (j === 0 ? (w.queued ?? 0) : 0) : (w.queued ?? 0));
      let row;
      if (!multi) {
        row = { ...w, queued: taskQueued };
      } else if (w.state === "working") {
        const mine = k === active || (j === 0 && !list.includes(active));
        if (mine) {
          row = { ...w, job_kind: k, queued: taskQueued };
        } else {
          // Sibling bot in an active multi-task room: stays awake; shows waiting if its own task has queued jobs.
          row = {
            ...w,
            state: taskQueued > 0 ? "waiting" : "idle",
            last_status: null,
            last_ago_s: 0,
            job_kind: k,
            job_seconds: null,
            job_target: null,
            queued: taskQueued,
          };
        }
      } else {
        // Worker is idle, off, or down: only the task that actually ran last celebrates/reacts; all sleep together when resting.
        const wasLast = list.includes(doneKind) ? k === doneKind : j === 0;
        row = {
          ...w,
          job_kind: k,
          queued: taskQueued,
          last_status: wasLast ? w.last_status : null,
        };
      }
      out.push({
        id: j ? `${w.name}#${k}` : w.name,
        botIndex,
        i,
        j,
        roomTasks: list.length,
        task: k,
        taskTitle: taskLabel(k),
        w: row,
      });
    });
  });
  return out;
}

// Picks a unique, well-spaced walkable cell inside a room for each task bot (j = 0..n-1) so bots never overlap at spawn.
export function botRoomSpot(room, walkableCells, j) {
  const spot = room.spot;
  if (j === 0 || !walkableCells?.length) return spot;
  const others = walkableCells
    .filter((c) => c[0] !== spot[0] || c[1] !== spot[1])
    .sort((a, b) => {
      const da = Math.hypot(a[0] - spot[0], a[1] - spot[1]);
      const db = Math.hypot(b[0] - spot[0], b[1] - spot[1]);
      return Math.abs(da - 2.2) - Math.abs(db - 2.2) || (a[0] - b[0]) || (a[1] - b[1]);
    });
  if (!others.length) return spot;
  const picked = [spot];
  for (let step = 1; step <= j; step++) {
    let best = others[0], bestMin = -1;
    for (const c of others) {
      if (picked.some((p) => p[0] === c[0] && p[1] === c[1])) continue;
      const minD = Math.min(...picked.map((p) => Math.hypot(c[0] - p[0], c[1] - p[1])));
      if (minD > bestMin) { bestMin = minD; best = c; }
    }
    picked.push(best);
  }
  return picked[j] || spot;
}
