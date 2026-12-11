// Server-only helper: the worker token never reaches the browser.
export async function worker(path, init = {}) {
  const res = await fetch(`${process.env.WORKER_URL}${path}`, {
    ...init,
    cache: "no-store",
    headers: { Authorization: `Bearer ${process.env.WORKER_TOKEN}`, "Content-Type": "application/json", ...init.headers },
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(body.detail || `worker ${res.status}`), { status: res.status });
  return body;
}

export const TAG_LABELS = {
  great_hook: "Great hook", clear_explanation: "Clear explanation", strong_story: "Strong story", good_pacing: "Good pacing",
  good_ending: "Good ending", interesting_topic: "Interesting topic", good_voice: "Good voice", good_visuals: "Good visuals",
  weak_hook: "Weak hook", too_generic: "Too generic", factual_error: "Factual error", boring_topic: "Boring topic",
  wrong_niche: "Wrong niche", bad_structure: "Bad structure", too_long: "Too long", tone: "Tone", repetitive: "Repetitive",
  weak_ending: "Weak ending", voice: "Voice", pacing: "Pacing", subtitles: "Subtitles", visuals: "Visuals", other: "Other",
};

export const STATUS_LABELS = {
  ingest: "Preparing your video", transcribe: "Transcribing", detect: "Finding pauses and retakes", scripting: "Writing the script", storyboard: "Planning scenes", tts: "Recording narration", subtitles: "Timing subtitles",
  assets: "Finding footage", animating: "Animating", rendering: "Editing the video", video_qa: "Checking the video",
  metadata: "Writing titles", staging: "Test-playing from TrueNAS", awaiting_review: "Waiting for review",
  approved: "Approved", scheduled: "Scheduled", published: "Published", posted: "Posted videos", rejected: "Rejected", failed: "Production failed",
};
