import * as THREE from "three";

// LED face of the bot, one shared texture per expression.
const cache = new Map();
const CYAN = "#38e8ff", RED = "#ff5a5a", PINK = "#ff7ab8", GREEN = "#7dffb0";
const draw = {
  idle: (g) => { g.fillRect(14, 10, 9, 20); g.fillRect(41, 10, 9, 20); },
  focused: (g) => { g.fillRect(14, 15, 10, 10); g.fillRect(40, 15, 10, 10); },
  excited: (g) => { g.fillRect(13, 6, 11, 26); g.fillRect(40, 6, 11, 26); },
  stressed: (g) => { g.fillRect(14, 12, 9, 16); g.fillRect(41, 8, 9, 20); g.fillStyle = "#6ab8ff"; g.fillRect(53, 10, 4, 7); },
  intense: (g) => { g.fillRect(14, 12, 10, 5); g.fillRect(40, 12, 10, 5); g.fillRect(16, 20, 8, 8); g.fillRect(40, 20, 8, 8); },
  sleepy: (g) => { g.globalAlpha = 0.7; g.fillRect(12, 22, 13, 4); g.fillRect(39, 22, 13, 4); },
  bored: (g) => { g.fillRect(13, 19, 11, 6); g.fillRect(40, 19, 11, 6); },
  happy: (g) => { g.lineWidth = 4; g.strokeStyle = GREEN; g.shadowColor = GREEN; for (const x of [19, 45]) { g.beginPath(); g.arc(x, 24, 7, Math.PI, 0); g.stroke(); } },
  love: (g) => { g.fillStyle = PINK; g.shadowColor = PINK; g.font = "bold 22px sans-serif"; g.textAlign = "center"; g.fillText("♥", 19, 29); g.fillText("♥", 45, 29); },
  upset: (g) => { g.fillStyle = RED; g.shadowColor = RED; g.beginPath(); g.moveTo(10, 10); g.lineTo(26, 16); g.lineTo(26, 28); g.lineTo(10, 28); g.fill(); g.beginPath(); g.moveTo(54, 10); g.lineTo(38, 16); g.lineTo(38, 28); g.lineTo(54, 28); g.fill(); },
  broken: (g) => { g.lineWidth = 4; g.strokeStyle = RED; g.shadowColor = RED; for (const x of [19, 45]) { g.beginPath(); g.moveTo(x - 7, 11); g.lineTo(x + 7, 29); g.moveTo(x + 7, 11); g.lineTo(x - 7, 29); g.stroke(); } },
  dizzy: (g) => { g.lineWidth = 3; g.strokeStyle = CYAN; for (const x of [19, 45]) { g.beginPath(); for (let a = 0; a < 12; a += 0.3) g.lineTo(x + Math.cos(a) * a * 0.7, 20 + Math.sin(a) * a * 0.7); g.stroke(); } },
  unknown: (g) => { g.font = "bold 30px sans-serif"; g.textAlign = "center"; g.fillText("?", 32, 31); },
};
// Brows, mouth, highlights and cheeks drawn over the eyes, so every state has a readable expression.
const line = (g, pts, w = 2.2) => { g.lineWidth = w; g.lineCap = "round"; g.lineJoin = "round"; g.beginPath(); pts.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y))); g.stroke(); };
const shine = (g, ys = 11) => { g.save(); g.shadowBlur = 0; g.fillStyle = "#e9ffff"; g.fillRect(15, ys, 3, 3); g.fillRect(42, ys, 3, 3); g.restore(); };
const blush = (g, c) => { g.save(); g.shadowBlur = 0; g.globalAlpha = 0.5; g.fillStyle = c; g.fillRect(6, 27, 7, 3); g.fillRect(51, 27, 7, 3); g.restore(); };
const extra = {
  idle: (g) => { shine(g); line(g, [[27, 35], [32, 37], [37, 35]]); },
  focused: (g) => { line(g, [[12, 11], [25, 13]]); line(g, [[39, 13], [52, 11]]); line(g, [[28, 36], [36, 36]]); },
  excited: (g) => { line(g, [[12, 5], [18, 2], [25, 5]]); line(g, [[39, 5], [46, 2], [52, 5]]); shine(g, 8); g.fillRect(25, 33, 14, 3); g.fillRect(27, 36, 10, 2); blush(g, PINK); },
  stressed: (g) => { line(g, [[12, 5], [25, 9]]); line(g, [[39, 5], [52, 2]]); line(g, [[25, 37], [28, 34], [32, 37], [36, 34], [39, 37]], 1.8); },
  intense: (g) => { line(g, [[11, 8], [25, 13]], 2.8); line(g, [[53, 8], [39, 13]], 2.8); line(g, [[26, 36], [38, 36]], 2.4); },
  sleepy: (g) => { g.font = "bold 9px sans-serif"; g.fillText("z", 54, 12); g.font = "bold 6px sans-serif"; g.fillText("z", 58, 6); line(g, [[29, 36], [35, 36]], 2); },
  bored: (g) => { g.save(); g.shadowBlur = 0; g.fillStyle = "#0a1226"; g.fillRect(12, 17, 14, 3); g.fillRect(39, 17, 14, 3); g.restore(); line(g, [[26, 36], [34, 35]], 1.8); },
  happy: (g) => { line(g, [[24, 33], [32, 38], [40, 33]], 2.4); blush(g, PINK); },
  love: (g) => { line(g, [[25, 34], [32, 38], [39, 34]], 2.4); blush(g, PINK); },
  upset: (g) => { line(g, [[25, 38], [32, 34], [39, 38]], 2.4); },
  broken: (g) => { line(g, [[22, 36], [26, 33], [30, 38], [34, 33], [38, 38], [42, 35]], 2); },
  dizzy: (g) => { line(g, [[22, 36], [27, 33], [32, 37], [37, 33], [42, 36]], 2); },
  unknown: () => {},
};
export function faceTexture(kind) {
  if (cache.has(kind)) return cache.get(kind);
  const c = document.createElement("canvas");
  c.width = 64; c.height = 40;
  const g = c.getContext("2d");
  g.fillStyle = "#0a1226"; g.fillRect(0, 0, 64, 40);
  g.fillStyle = CYAN; g.shadowColor = CYAN; g.shadowBlur = 6;
  (draw[kind] || draw.unknown)(g);
  g.strokeStyle = g.fillStyle = ["upset", "broken", "stressed"].includes(kind) ? (kind === "stressed" ? "#ffd27a" : RED) : kind === "happy" ? GREEN : kind === "love" ? PINK : CYAN; g.globalAlpha = 1; g.shadowColor = g.fillStyle; g.shadowBlur = 4;
  (extra[kind] || extra.unknown)(g);
  const t = new THREE.CanvasTexture(c);
  t.magFilter = THREE.NearestFilter; t.colorSpace = THREE.SRGBColorSpace;
  cache.set(kind, t);
  return t;
}
export const disposeFaces = () => { cache.forEach((t) => t.dispose()); cache.clear(); };
