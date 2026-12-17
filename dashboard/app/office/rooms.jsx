// What each worker's room looks like, chosen by its job: floor, wall sign and furniture.
import { at, Block } from "./scenery";

// [job kind contains, icon, floor texture, furniture (tallest first, they go to the back)]
const THEMES = [
  ["research", "📚", "plank", ["shelf", "shelf", "globe", "books", "lamp", "plant"]],
  ["topic", "🔍", "checker", ["cabinet", "board", "magnifier", "books", "cabinet", "lamp"]],
  ["ingest", "🎥", "metal", ["camera", "reel", "mixer", "spotlight", "papers", "coffee"]],
  ["curated", "✂️", "plank", ["camera", "easel", "reel", "board", "lamp", "papers"]],
  ["style_reference", "🖌️", "checker", ["easel", "paints", "spotlight", "board", "plant", "lamp"]],
  ["storyboard", "🖼️", "plank", ["board", "easel", "board", "paints", "lamp", "papers"]],
  ["script", "✍️", "plank", ["shelf", "typewriter", "papers", "coffee", "lamp", "plant"]],
  ["assets", "🎞️", "checker", ["camera", "reel", "crate", "spotlight", "reel", "crate"]],
  ["animate", "🎨", "checker", ["easel", "spotlight", "paints", "easel", "plant", "paints"]],
  ["tts", "🎙️", "stone", ["speaker", "mic", "speaker", "mixer", "mic", "coffee"]],
  ["render", "🖥️", "metal", ["server", "server", "mixer", "reel", "coffee", "crate"]],
  ["video_qa", "🧪", "checker", ["board", "flask", "magnifier", "cabinet", "flask", "plant"]],
  ["archive", "📦", "stone", ["shelf", "cabinet", "crate", "barrel", "shelf", "crate"]],
  ["playback", "🍿", "metal", ["cinema", "projector", "seat", "seat", "speaker", "popcorn"]],
  ["publish", "📮", "plank", ["dish", "mailbox", "parcel", "parcel", "papers", "lamp"]],
  ["start", "🎬", "plank", ["spotlight", "camera", "clapper", "seat", "spotlight", "coffee"]],
  ["analytics", "📈", "metal", ["board", "telescope", "globe", "server", "coffee", "plant"]],
  ["watchdog", "📡", "metal", ["dish", "server", "beacon", "cabinet", "beacon", "coffee"]],
];
export function roomTheme(kind = "") {
  const [, icon, floor, props] = THEMES.find(([token]) => kind.includes(token)) || ["", "🔧", "stone", ["barrel", "crate", "plant", "lamp", "barrel", "crate"]];
  return { icon, floor, props };
}

const WOOD = { top: "#c58a52", left: "#97603a", right: "#774a2c" };
const DARK = { top: "#5a6074", left: "#434857", right: "#323643" };
const STEEL = { top: "#c3c9d3", left: "#959ca9", right: "#747b88" };
const RED = { top: "#e0584a", left: "#b13e35", right: "#8c2f2a" };
const PAPER = { top: "#fffaf0", left: "#e5d9c3", right: "#d1c1a4" };
const CARD = { top: "#e3b57a", left: "#c48a4f", right: "#a86f3a" };
const BOOKS = ["#e0584a", "#3f8fc4", "#f2b33d", "#4fb46a", "#9a6bd6"];

// A piece of furniture standing on the middle of tile (x, y) at height z. `color` is the room owner's accent.
export function Prop({ kind, x, y, z, color, busy }) {
  const cx = x + 0.5, cy = y + 0.5, [sx, sy] = at(cx, cy, z);
  // box of size w x d x h whose centre is offset (dx, dy) tiles and `up` pixels from the tile middle
  const B = (w, d, h, c, up = 0, dx = 0, dy = 0) => <Block x={cx - w / 2 + dx} y={cy - d / 2 + dy} w={w} d={d} h={h} z={z + up} {...c} />;
  const flat = (children) => <g transform={`translate(${sx},${sy})`}>{children}</g>;
  const blink = busy ? "screen on" : "screen";
  switch (kind) {
    case "shelf": return <g>{B(0.85, 0.35, 34, WOOD)}{[5, 17].map((up) => [0, 1, 2, 3, 4].map((i) => (
      <g key={`${up}-${i}`}>{B(0.11, 0.05, 9 - ((i + up) % 3), { top: BOOKS[(i + up) % 5], left: BOOKS[(i + up) % 5], right: BOOKS[(i + up) % 5] }, up, -0.3 + i * 0.15, 0.19)}</g>)))}</g>;
    case "cabinet": return <g>{B(0.55, 0.45, 30, STEEL)}{[7, 17].map((up) => <g key={up}>{B(0.24, 0.04, 3, DARK, up, 0, 0.24)}</g>)}{B(0.3, 0.3, 4, PAPER, 30)}</g>;
    case "board": return flat(<><path d="M-12,2 V-14 M12,-2 V-18" stroke="#774a2c" strokeWidth="3" />
      <polygon points="-17,-34 17,-46 17,-18 -17,-6" fill="#fffaf0" />
      <path d="M-12,-14 l7,-9 6,4 11,-16" fill="none" stroke={color} strokeWidth="2.5" /><path d="M-12,-27 l11,-4 M-12,-22 l6,-2" stroke="#8a8f9c" strokeWidth="1.5" /></>);
    case "easel": return flat(<><path d="M-11,0 L-2,-40 M11,0 L2,-40 M0,2 V-38" stroke="#97603a" strokeWidth="2.5" />
      <rect x="-13" y="-38" width="26" height="22" fill="#fffaf0" stroke="#97603a" /><circle cx="-4" cy="-28" r="6" fill={color} /><path d="M-9,-18 l9,-10 9,10z" fill="#4fb46a" /></>);
    case "globe": return <g>{B(0.35, 0.35, 8, WOOD)}{flat(<><circle cy="-18" r="10" fill="#4ca7e0" /><path d="M-7,-22 q5,-4 8,0 t6,5 q-4,5 -8,1 t-6,-6" fill="#6cc46a" /><ellipse cy="-18" rx="13" ry="4" fill="none" stroke="#f2b33d" strokeWidth="1.5" /></>)}</g>;
    case "magnifier": return <g>{B(0.7, 0.55, 12, WOOD)}{B(0.4, 0.3, 2, PAPER, 12)}{flat(<><path d="M4,-20 l8,6" stroke="#774a2c" strokeWidth="3.5" /><circle cx="-1" cy="-24" r="7" fill="#bfe6ff" fillOpacity=".8" stroke={color} strokeWidth="2.5" /></>)}</g>;
    case "typewriter": return <g>{B(0.75, 0.55, 12, WOOD)}{B(0.4, 0.3, 7, DARK, 12)}{flat(<rect x="-5" y="-31" width="10" height="13" fill="#fffaf0" stroke="#8a8f9c" />)}</g>;
    case "papers": return <g>{B(0.45, 0.35, 6, PAPER, 0, -0.12)}{B(0.42, 0.32, 4, PAPER, 6, -0.1)}{B(0.3, 0.3, 10, PAPER, 0, 0.25, 0.15)}{B(0.2, 0.15, 2, { top: color, left: color, right: color }, 10, -0.1)}</g>;
    case "coffee": return <g>{B(0.45, 0.45, 12, WOOD)}{flat(<><rect x="-5" y="-23" width="9" height="9" rx="2" fill="#fffaf0" /><path d="M4,-21 q5,2 0,5" fill="none" stroke="#fffaf0" strokeWidth="1.8" />
      <path className="zzz2" d="M-2,-26 q-3,-4 0,-8 M2,-26 q-3,-4 0,-8" fill="none" stroke="#c9d3e0" strokeWidth="1.4" /></>)}</g>;
    case "camera": return <g>{flat(<path d="M-10,2 L0,-18 L10,2 M0,-18 V4" fill="none" stroke="#434857" strokeWidth="2.5" />)}{B(0.4, 0.3, 11, DARK, 18)}{flat(<><circle cx="-12" cy="-23" r="5" fill="#1d2030" /><circle cx="-12" cy="-23" r="2" fill="#7df9ff" /><circle className={blink} cx="4" cy="-33" r="2.5" fill="#ff5a5a" /></>)}</g>;
    case "reel": return flat(<><ellipse cy="0" rx="12" ry="5" fill="#000" opacity=".15" /><circle cy="-13" r="13" fill="#5a6074" /><circle cy="-13" r="3" fill="#fffaf0" />
      {[0, 72, 144, 216, 288].map((a) => <circle key={a} cx={Math.cos(a * Math.PI / 180) * 7.5} cy={-13 + Math.sin(a * Math.PI / 180) * 7.5} r="2.8" fill={color} />)}</>);
    case "spotlight": return flat(<><path d="M-8,2 L0,-8 L8,2 M0,-8 V-28" fill="none" stroke="#434857" strokeWidth="2.2" /><polygon className="beam" points="-8,-30 -34,4 -8,8 0,-28" fill="#ffe9a8" />
      <polygon points="-9,-38 7,-36 5,-25 -8,-28" fill="#434857" /><ellipse cx="-8" cy="-33" rx="3" ry="6" fill="#ffe9a8" /></>);
    case "mic": return flat(<><ellipse rx="9" ry="4" fill="#323643" /><path d="M0,0 V-28" stroke="#323643" strokeWidth="2.4" /><rect x="-5" y="-41" width="10" height="15" rx="5" fill={color} /><path d="M-5,-36 h10 M-5,-32 h10" stroke="#fff" strokeOpacity=".6" /></>);
    case "speaker": return <g>{B(0.45, 0.4, 30, DARK)}{flat(<><ellipse cx="-5" cy="-9" rx="5" ry="6" fill="#1d2030" stroke={color} strokeWidth="1.5" /><ellipse cx="-5" cy="-22" rx="3" ry="3.5" fill="#1d2030" stroke={color} /></>)}</g>;
    case "mixer": return <g>{B(0.8, 0.55, 12, DARK)}{[-0.22, 0, 0.22].map((dx, i) => <g key={dx}>{B(0.08, 0.14, 4, { top: BOOKS[i + 1], left: "#323643", right: "#323643" }, 12, dx, (i - 1) * 0.1)}</g>)}</g>;
    case "server": return <g>{B(0.5, 0.45, 36, DARK)}{[8, 16, 24].map((up, i) => { const [a, b] = at(cx - 0.12, cy + 0.23, z + up); return <g key={up}><circle className={blink} cx={a} cy={b} r="1.8" fill={i % 2 ? "#4cf29a" : color} /><circle cx={a + 6} cy={b + 3} r="1.8" fill="#4cf29a" /></g>; })}</g>;
    case "flask": return <g>{B(0.6, 0.45, 12, STEEL)}{flat(<><path d="M-8,-27 v6 l-6,9 h15 l-6,-9 v-6z" fill="#bfe6ff" fillOpacity=".7" /><path d="M-11,-16 l-3,4 h15 l-3,-4z" fill={color} />
      <rect x="5" y="-26" width="5" height="12" rx="2.5" fill="#6cf0a8" /><circle className="zzz2" cx="-6" cy="-31" r="2" fill={color} /></>)}</g>;
    case "cinema": return flat(<><path d="M-14,4 V-6 M14,-10 V-20" stroke="#434857" strokeWidth="3" /><polygon points="-21,-36 21,-54 21,-20 -21,-2" fill="#1d2030" />
      <polygon className={blink} points="-17,-34 17,-49 17,-23 -17,-8" fill={color} /><polygon points="-4,-33 -4,-20 7,-31" fill="#fff" /></>);
    case "projector": return <g>{B(0.35, 0.35, 14, STEEL)}{B(0.45, 0.35, 9, DARK, 14)}{flat(<><circle cx="-4" cy="-29" r="5" fill="#5a6074" /><circle cx="6" cy="-27" r="4" fill="#5a6074" /><polygon className="beam" points="-9,-19 -32,-30 -32,-8" fill="#fff1b3" /></>)}</g>;
    case "seat": return <g>{B(0.45, 0.45, 8, RED)}{B(0.45, 0.12, 20, RED, 0, 0, -0.2)}</g>;
    case "popcorn": return flat(<><path d="M-8,-17 L-5,0 H5 L8,-17z" fill="#fffaf0" /><path d="M-4,-17 L-3,0 M4,-17 L3,0" stroke="#e0584a" strokeWidth="3" />
      {[[-5, -19], [0, -22], [5, -19], [1, -18]].map(([a, b]) => <circle key={`${a}${b}`} cx={a} cy={b} r="3.5" fill="#ffe45c" />)}</>);
    case "dish": return flat(<><path d="M-7,2 L0,-16 L7,2" fill="none" stroke="#747b88" strokeWidth="3" /><ellipse cx="-2" cy="-24" rx="15" ry="11" transform="rotate(-30 -2 -24)" fill="#e3e8f0" />
      <path d="M-2,-24 L-14,-36" stroke="#747b88" strokeWidth="2" /><circle className="led-pulse" cx="-14" cy="-36" r="3" fill={color} /></>);
    case "mailbox": return <g>{B(0.1, 0.1, 14, DARK)}{B(0.45, 0.35, 14, RED, 14)}{flat(<path d="M8,-30 v-10 h8 v5 h-8" fill={color} />)}</g>;
    case "parcel": return <g>{B(0.55, 0.5, 14, CARD)}{B(0.34, 0.32, 11, CARD, 14, -0.05)}{B(0.08, 0.5, 1, { top: color, left: color, right: color }, 14, 0.16)}</g>;
    case "clapper": return <g>{B(0.4, 0.4, 10, WOOD)}{flat(<><rect x="-13" y="-30" width="26" height="17" fill="#323643" /><path d="M-13,-36 h26 v6 h-26z" fill="#fffaf0" /><path d="M-9,-36 l5,6 M1,-36 l5,6 M10,-36 l3,4" stroke="#323643" strokeWidth="3" /><path d="M-9,-23 h18 M-9,-18 h11" stroke="#fff" strokeWidth="1.2" /></>)}</g>;
    case "telescope": return flat(<><path d="M-10,2 L0,-18 L10,2 M0,-18 V4" fill="none" stroke="#97603a" strokeWidth="2.5" /><rect x="-18" y="-30" width="34" height="9" rx="4" transform="rotate(30 0 -25)" fill="#3f6fb0" /><circle cx="-14" cy="-33" r="5" fill="#f2b33d" /></>);
    case "beacon": return <g>{B(0.4, 0.4, 12, DARK)}{flat(<><circle className="led-pulse" cy="-20" r="14" fill="#ff5a5a" opacity=".3" /><path d="M-7,-13 v-7 a7,7 0 0 1 14,0 v7z" fill="#ff5a5a" /></>)}</g>;
    case "crate": return <g>{B(0.55, 0.55, 17, CARD)}{B(0.57, 0.1, 2, WOOD, 8, 0, 0.25)}</g>;
    case "barrel": return flat(<><rect x="-10" y="-20" width="20" height="21" rx="4" fill="#b8733f" /><path d="M-10,-13 h20 M-10,-5 h20" stroke="#6e4222" strokeWidth="2.5" /><ellipse cy="-20" rx="10" ry="4" fill="#d08a50" /></>);
    case "paints": return <g>{B(0.65, 0.4, 8, WOOD)}{["#e0584a", "#3f8fc4", "#f2b33d"].map((c, i) => <g key={c}>{B(0.14, 0.14, 8, { top: c, left: "#d1c1a4", right: "#b8a888" }, 8, -0.2 + i * 0.2)}</g>)}</g>;
    case "plant": return flat(<><path d="M-7,-10 h14 l-3,12 h-8z" fill="#c97b4a" /><circle cx="-5" cy="-17" r="6" fill="#3f9f5a" /><circle cx="4" cy="-20" r="7" fill="#4fb46a" /><circle cy="-27" r="5" fill="#6cc477" /></>);
    case "lamp": return flat(<><circle className="glow" cy="-36" r="22" /><ellipse rx="8" ry="3" fill="#7d583b" /><path d="M0,-2 V-32 M-8,-32 H8 L5,-42 H-5Z" fill="#f2b33d" stroke="#80552f" strokeWidth="1.5" /></>);
    default: return <g>{B(0.45, 0.38, 6, RED)}{B(0.42, 0.34, 6, { top: "#6aa6a8", left: "#46737a", right: "#37595f" }, 6, 0.05)}{B(0.38, 0.3, 5, CARD, 12)}</g>;
  }
}
