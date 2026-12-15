import { shouldReturnToQuarters } from "../../lib/worker-room.mjs";

const JOB = {
  research: "researching", topic_qa: "checking topics", start_production: "starting a video", script: "writing a script",
  storyboard: "storyboarding", tts: "recording narration", subtitles: "timing subtitles", render: "editing video",
  video_qa: "checking the video", metadata: "writing titles", assets: "finding footage", animate: "animating",
  playback_check: "test-playing", schedule: "scheduling", publish: "uploading", verify: "verifying", analytics: "reading analytics", portfolio: "reviewing channels",
};
const ACTIVITY = { script: "typing", storyboard: "typing", metadata: "typing", research: "reading", topic_qa: "reading", video_qa: "reviewing", playback_check: "reviewing", bot_review: "reviewing", analytics: "reviewing", render: "processing", tts: "processing", subtitles: "processing" };

// Same room names as the classic town.
const ROOM_LABELS = {
  research: "Research Cabin", topic_qa: "Fact-check Studio", script: "Script Studio", storyboard: "Storyboard Studio",
  archiver: "Archive Cabin", assets: "Footage Atelier", animate: "Animation Studio",
  "tts+subtitles": "Voice & Caption Booth", playback_check: "Screening Room", render: "Editing Studio",
  "schedule+publish+verify": "Publishing Office", start_production: "Production Office",
  "analytics+portfolio": "Analytics House", "video_qa+metadata+bot_review": "Quality Lab",
  "watchdog+report": "Operations Watch", noop: "Utility Hut", sleep: "Utility Hut", fail: "Retry Workshop",
};
export const roomLabel = (kind = "") => ROOM_LABELS[kind] || kind.split("+").map((p) => p.replaceAll("_", " ")).join(" & ") || "Worker Hut";
export const roleName = roomLabel;

const PURPOSES = {
  start_production: "Starts a video: picks the best QA-passed topic and the template, hook and voice.",
  research: "Finds fresh topics from Wikipedia categories and strict RSS feeds.",
  topic_qa: "Topic QA: audience, source material, sensitivity and advertiser fit.",
  analytics: "Reads audience analytics and scores the channels.",
  script: "Writes each video's script from a verified fact sheet.",
  storyboard: "Splits the script into scenes and writes a footage search for each.",
  assets: "Finds one relevant stock clip per scene.",
  animate: "Overlays the word-synced hook, callouts and counters.",
  tts: "Records the narration and times the subtitles.",
  render: "Renders the final 9:16 video with footage, subtitles and audio.",
  playback_check: "Test-plays each finished video from the NAS before review.",
  publish: "Schedules, uploads and verifies approved videos.",
  archiver: "Verified copies, retention and housekeeping on the NAS.",
  video_qa: "Media QA, titles and metadata, and the review bot.",
  watchdog: "Watches health every 10 minutes and sends the daily and weekly reports.",
};
export const purposeFor = (kind = "") => PURPOSES[kind.split("+").find((k) => PURPOSES[k])] || "A worker room for this job kind.";
// Where the existing dashboard handles that kind of work.
export const hrefFor = (kind = "") => {
  const k = kind.split("+");
  if (k.some((x) => ["analytics", "portfolio"].includes(x))) return "/portfolio";
  if (k.some((x) => ["schedule", "publish", "verify"].includes(x))) return "/accounts";
  if (k.some((x) => ["playback_check", "video_qa", "bot_review"].includes(x))) return "/review";
  return "/workers";
};

// Pure view of a worker row: which animation and LED face to show. Never invents state; anything unrecognised is "unknown".
export function workerLook(w) {
  const first = (w.job_kind || "").split("+")[0], job = JOB[w.job_kind] || w.job_kind;
  if (w.state === "off") return { anim: "sleeping", face: "sleepy", say: "switched off, sleeping", asleep: true };
  if (w.state === "down") return { anim: "error", face: "broken", say: "not checking in" };
  if (w.state === "working") {
    const anim = ACTIVITY[first] || "working";
    if ((w.queued || 0) > 25 || (w.job_seconds || 0) > 600) return { anim, face: "dizzy", say: `${job}, overworked` };
    if ((w.queued || 0) > 10) return { anim, face: "stressed", say: `${job}, ${w.queued} jobs waiting` };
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
export function summarize(workers, jobs = {}) {
  const c = { working: 0, idle: 0, asleep: 0, down: 0 };
  for (const w of workers) {
    if (w.state === "working") c.working++;
    else if (w.state === "down") c.down++;
    else if (workerLook(w).asleep) c.asleep++;
    else c.idle++;
  }
  const recent = workers.filter((w) => Number.isFinite(w.last_ago_s) && w.last_status)
    .sort((a, b) => a.last_ago_s - b.last_ago_s).slice(0, 5)
    .map((w) => ({ name: persona(w.name, workers), role: roleName(w.kind), status: w.last_status, ago: w.last_ago_s }));
  return { ...c, queued: jobs.queued ?? 0, dead: jobs.dead ?? 0, recent };
}

// Display nicknames only (biblical names, in a stable order). The real worker id stays in the panels; nothing operational depends on it.
const NAMES = ["Gideon", "Miriam", "Elijah", "Naomi", "Caleb", "Deborah", "Silas", "Ruth", "Jonah", "Esther", "Micah", "Hannah", "Asher", "Lydia", "Levi", "Tabitha", "Boaz", "Priscilla", "Eli", "Abigail", "Jude", "Rebekah", "Titus", "Leah", "Reuben", "Martha", "Josiah", "Dinah", "Amos", "Zipporah"];
export const persona = (name, workers) => {
  const i = workers.map((w) => w.name).sort().indexOf(name);
  return i < 0 ? name : NAMES[i % NAMES.length] + (i >= NAMES.length ? ` ${Math.floor(i / NAMES.length) + 1}` : "");
};

// One bot per task: a worker room that handles several job kinds (tts+subtitles) shows a bot for each, and only the one whose job is running looks busy.
export function taskBots(workers) {
  return workers.flatMap((w, i) => {
    const kinds = (w.kind || "").split("+").filter(Boolean);
    if (kinds.length < 2) return [{ id: w.name, i, j: 0, task: null, w }];
    const active = (w.job_kind || "").split("+")[0];
    return kinds.map((k, j) => {
      const mine = w.state === "working" && (k === active || (j === 0 && !kinds.includes(active)));
      const row = w.state === "working" && !mine ? { ...w, state: "idle", last_status: null, job_kind: k, job_seconds: null, job_target: null, queued: 0 } : w;
      return { id: j ? `${w.name}#${k}` : w.name, i, j, task: k, w: row };
    });
  });
}
