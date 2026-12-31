export const QUARTERS_IDLE_SECONDS = 15 * 60;

export function shouldReturnToQuarters(worker) {
  if (worker.state === "off") return true; // switched off: straight to bed, however recent its last job
  return worker.state !== "working"
    && worker.state !== "down"
    && Number.isFinite(worker.last_ago_s)
    && worker.last_ago_s >= QUARTERS_IDLE_SECONDS;
}
