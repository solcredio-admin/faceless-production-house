// Pure calendar & scheduling helpers (unit-tested, no browser-only dependencies).

const PALETTE = [
  "#3b82f6", // CH01 blue
  "#10b981", // CH02 emerald
  "#f59e0b", // CH03 amber
  "#8b5cf6", // CH04 violet
  "#ec4899", // CH05 rose
  "#06b6d4", // CH06 cyan
  "#f97316", // orange
  "#84cc16", // lime
];

export function channelColor(channelId = "") {
  const m = /^CH(\d+)$/i.exec(String(channelId));
  if (m) return PALETTE[(Math.max(1, Number(m[1])) - 1) % PALETTE.length];
  let h = 0;
  for (let i = 0; i < channelId.length; i++) h = (h * 31 + channelId.charCodeAt(i)) >>> 0;
  return PALETTE[h % PALETTE.length];
}

export function dateKeyInZone(iso, timeZone = "Asia/Manila") {
  if (!iso) return null;
  const d = iso instanceof Date ? iso : new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(d);
  const get = (type) => parts.find((p) => p.type === type)?.value;
  return `${get("year")}-${get("month")}-${get("day")}`;
}

export function timeInZone(iso, timeZone = "Asia/Manila") {
  if (!iso) return "";
  const d = iso instanceof Date ? iso : new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return new Intl.DateTimeFormat("en-US", {
    timeZone,
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(d);
}

export function dateTimeInZone(iso, timeZone = "Asia/Manila") {
  if (!iso) return "–";
  const d = iso instanceof Date ? iso : new Date(iso);
  if (Number.isNaN(d.getTime())) return "–";
  return new Intl.DateTimeFormat("en-US", {
    timeZone,
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(d);
}

// Converts an ISO timestamp to "YYYY-MM-DDTHH:mm" in the browser's local time (for <input type="datetime-local">).
export function toLocalInputValue(iso) {
  if (!iso) return "";
  const d = iso instanceof Date ? iso : new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

// Builds a 35- or 42-day Sunday-first calendar grid for (year, monthIndex 0..11).
export function monthGrid(year, month, todayKey) {
  const first = new Date(Date.UTC(year, month, 1));
  const startDow = first.getUTCDay();
  const daysInMonth = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
  const cells = startDow + daysInMonth > 35 ? 42 : 35;
  const out = [];
  for (let i = 0; i < cells; i++) {
    const d = new Date(Date.UTC(year, month, 1 - startDow + i));
    const y = d.getUTCFullYear();
    const m = d.getUTCMonth();
    const day = d.getUTCDate();
    const dateKey = `${y}-${String(m + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
    out.push({ dateKey, year: y, month: m, day, inMonth: m === month, isToday: dateKey === todayKey });
  }
  return out;
}

// Builds a 7-day Sunday-first week grid containing anchorKey ("YYYY-MM-DD").
export function weekGrid(anchorKey, todayKey) {
  const [y, m, d] = anchorKey.split("-").map(Number);
  const base = new Date(Date.UTC(y, m - 1, d));
  const dow = base.getUTCDay();
  const out = [];
  for (let i = 0; i < 7; i++) {
    const cur = new Date(Date.UTC(y, m - 1, d - dow + i));
    const cy = cur.getUTCFullYear(), cm = cur.getUTCMonth(), cd = cur.getUTCDate();
    const dateKey = `${cy}-${String(cm + 1).padStart(2, "0")}-${String(cd).padStart(2, "0")}`;
    out.push({ dateKey, year: cy, month: cm, day: cd, inMonth: true, isToday: dateKey === todayKey });
  }
  return out;
}

export function postTimestamp(item) {
  return item.published_at || item.scheduled_for || item.approved_at || null;
}

export function groupByDate(items, timeZone = "Asia/Manila") {
  const map = new Map();
  for (const item of items) {
    const ts = postTimestamp(item);
    const dk = dateKeyInZone(ts, timeZone);
    if (!dk) continue;
    if (!map.has(dk)) map.set(dk, []);
    map.get(dk).push(item);
  }
  for (const list of map.values()) {
    list.sort((a, b) => new Date(postTimestamp(a)) - new Date(postTimestamp(b)));
  }
  return map;
}
