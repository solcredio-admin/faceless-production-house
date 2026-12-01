export const QUARTERS_IDLE_SECONDS = 15 * 60;

export function shouldReturnToQuarters(worker) {
  return worker.state !== "working"
    && worker.state !== "down"
    && Number.isFinite(worker.last_ago_s)
    && worker.last_ago_s >= QUARTERS_IDLE_SECONDS;
}
