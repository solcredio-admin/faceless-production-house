// Wording and sums for the token usage panel; kept apart from the component so they can be tested.
export const PROVIDERS = ["Agy", "Claude", "Local model", "Other"];

export function providerLabel(p = "") {
  if (p.startsWith("agy")) return "Agy";
  if (p.startsWith("claude")) return "Claude";
  if (p === "local" || p.startsWith("http://llm")) return "Local model";
  return "Other";
}

// "9:53 PM" today, "Fri 9:53 PM" this week, "Jan 9, 9:53 PM" after that.
export function clock(iso, now = new Date()) {
  const d = new Date(iso ?? NaN);
  if (Number.isNaN(d.getTime())) return null;
  const time = d.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
  if (d.toDateString() === now.toDateString()) return time;
  if (Math.abs(d - now) < 6 * 864e5) return `${d.toLocaleDateString("en-US", { weekday: "short" })} ${time}`;
  return `${d.toLocaleDateString("en-US", { month: "short", day: "numeric" })}, ${time}`;
}

const REASONS = [["5h limit", "limits used up"], ["weekly pace", "this week's share is used up"], ["cooldown", "cooling down after a limit"]];

export function productionStatus(bridge, subsOn = true, now = new Date()) {
  if (!subsOn) return { state: "paused", text: "Paused: subscriptions are switched off" };
  if (!bridge) return { state: "unknown", text: "Limits not reported yet" };
  const lanes = bridge.lanes || [];
  const lane = lanes.find((l) => l.open);
  if (bridge.open) return { state: "running", text: lane ? `Production running on ${providerLabel(lane.id) === "Other" ? lane.name : providerLabel(lane.id)}` : "Production running" };
  const until = clock(bridge.retry_at, now);
  const why = REASONS.find(([k]) => lanes.some((l) => l.why === k))?.[1] || "no subscription available";
  return { state: "paused", text: `Paused${until ? ` until ${until}` : ""}: ${why}` };
}

// Tokens per provider label, in the fixed provider order; several raw providers can share a label.
export function byProvider(rows = [], tokens = (r) => (r.input_tokens || 0) + (r.output_tokens || 0)) {
  const sums = {};
  for (const r of rows || []) sums[providerLabel(r.provider)] = (sums[providerLabel(r.provider)] || 0) + tokens(r);
  return sums;
}

// The last 7 days, oldest first, with the days nobody used any tokens filled in.
export function week(daily = [], today) {
  const last = (daily || []).reduce((a, r) => (r.day > a ? r.day : a), today);
  return Array.from({ length: 7 }, (_, i) => {
    const day = new Date(Date.parse(`${last}T00:00:00Z`) - (6 - i) * 864e5).toISOString().slice(0, 10);
    const sums = byProvider((daily || []).filter((r) => r.day === day), (r) => r.tokens || 0);
    return { day, sums, total: Object.values(sums).reduce((a, b) => a + b, 0) };
  });
}
