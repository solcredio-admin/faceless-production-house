// Isometric drawing helpers: blocks, ground textures and landscape assets. Colours live in globals.css (.town) for light and dark.
export const TW = 48, TH = 24;
export const at = (x, y, h = 0) => [(x - y) * TW / 2, (x + y) * TH / 2 - h];
export const poly = (pts) => pts.map((q) => q.join(",")).join(" ");

// A block standing at height z: base (x, y), w along x, d along y, h pixels tall. Faces take a colour or a class.
export function Block({ x, y, w, d, h, z = 0, top, left, right, cls }) {
  const A = at(x, y, z + h), B = at(x + w, y, z + h), C = at(x + w, y + d, z + h), D = at(x, y + d, z + h);
  return (
    <g>
      <polygon points={poly([at(x, y + d, z), at(x + w, y + d, z), C, D])} fill={left} className={cls && `${cls}-l`} />
      <polygon points={poly([at(x + w, y, z), at(x + w, y + d, z), C, B])} fill={right} className={cls && `${cls}-r`} />
      <polygon points={poly([A, B, C, D])} fill={top} className={cls && `${cls}-t`} />
    </g>
  );
}

// Surface detail on a tile's top face, varied by `n` so neighbours differ.
export function Texture({ kind, x, y, h, n }) {
  const p = (u, v) => at(x + u, y + v, h).join(",");
  const u = 0.2 + (n % 5) * 0.13, v = 0.2 + (n % 7) * 0.09;
  const line = (a, b) => `M${p(...a)} L${p(...b)}`;
  if (kind === "plank") return <path className="tx-line" d={[0.33, 0.66].map((t) => line([0, t], [1, t])).join(" ") + line([u, 0], [u, 0.33]) + line([1 - u, 0.66], [1 - u, 1])} />;
  if (kind === "stone") return n % 3 ? <path className="tx-line" d={line([0.5, 0], [0.5, 1]) + (n % 2 ? line([0, 0.5], [0.5, 0.5]) : line([0.5, 0.5], [1, 0.5]))} />
    : <path className="tx-line" d={`M${p(u, v)} L${p(u + 0.15, v + 0.1)} L${p(u + 0.12, v + 0.28)}`} />;
  if (kind === "grass") {
    const [a, b] = at(x + u, y + v, h), [c, d] = at(x + 1 - v, y + u, h);
    return <path className="tx-blade" d={`M${a - 3},${b - 3} l3,3 l1,-5 M${c - 2},${d - 2} l2,2 l2,-4`} />;
  }
  if (kind === "checker") return (x + y) % 2 ? <polygon className="tx-strata" points={[p(0, 0), p(1, 0), p(1, 1), p(0, 1)].join(" ")} /> : null;
  if (kind === "metal") return <path className="tx-line" d={line([0.12, 0.12], [0.88, 0.12]) + line([0.88, 0.12], [0.88, 0.88]) + line([0.12, 0.88], [0.12, 0.8])} />;
  if (kind === "water") return [0, 1].map((i) => (
    <path key={i} className="tx-wave flow" style={{ animationDelay: `${-((n >>> (3 * i)) % 40) / 10}s` }} d={line([0.12 + i * 0.35, 0.3 + i * 0.4 + (n % 3) * 0.05], [0.42 + i * 0.35, 0.3 + i * 0.4 + (n % 3) * 0.05])} />));
  return null;
}

// Foam along the banks of a pond tile (`dry` = [x-, x+, y-, y+] neighbour is not water), plus the odd lily pad and ripple.
export function Shore({ x, y, h, n, dry }) {
  const p = (u, v) => at(x + u, y + v, h);
  const bands = [[[0, 0], [0.14, 0], [0.14, 1], [0, 1]], [[0.86, 0], [1, 0], [1, 1], [0.86, 1]], [[0, 0], [1, 0], [1, 0.14], [0, 0.14]], [[0, 0.86], [1, 0.86], [1, 1], [0, 1]]];
  const [cx, cy] = p(0.5, 0.5), delay = { animationDelay: `${-(n % 30) / 5}s` };
  return (
    <>
      {bands.map((pts, i) => dry[i] && <polygon key={i} className="tx-foam" style={delay} points={poly(pts.map(([u, v]) => p(u, v)))} />)}
      {n % 11 === 3 && <g transform={`translate(${cx},${cy})`}><g className="bob" style={delay}><ellipse rx="9" ry="4.5" className="lily" /><circle cx="3" cy="-2" r="2" className="bloom-0" /></g></g>}
      {n % 13 === 5 && <ellipse className="ripple" cx={cx} cy={cy} rx="10" ry="5" style={delay} />}
    </>
  );
}

// Round (stacked cubes), pine, bush, flowers, boulder, mushrooms, lamp post and well, centred on a tile.
export function Asset({ kind, x, y, h }) {
  const cx = x + 0.5, cy = y + 0.5, [sx, sy] = at(cx, cy, h);
  const cube = (size, z, tall, cls, dx = 0, dy = 0) => <Block x={cx - size / 2 + dx} y={cy - size / 2 + dy} w={size} d={size} h={tall} z={h + z} cls={cls} />;
  const sway = { "--sd": `${3.4 + ((x * 3 + y) % 5) * 0.5}s`, "--dl": `${-((x * 7 + y * 13) % 30) / 5}s` }; // each plant sways out of step
  const shadow = <ellipse cx={sx + 5} cy={sy + 1} rx="17" ry="7" className="tx-shadow" />;
  if (kind === "tree" || kind === "goldtree") {
    const leaf = kind === "tree" ? "leaf" : "gold";
    return <g>{shadow}{cube(0.16, 0, 14, "trunk")}<g className="sway" style={sway}>{cube(0.72, 12, 18, leaf)}{cube(0.52, 30, 15, leaf)}{cube(0.3, 45, 10, leaf)}{cube(0.26, 22, 10, leaf, -0.36, 0.1)}</g></g>;
  }
  if (kind === "pine") return (
    <g>{shadow}{cube(0.16, 0, 10, "trunk")}
      <g className="sway" style={sway}><g transform={`translate(${sx},${sy})`}>
        {[[16, -8, -34], [13, -20, -46], [10, -32, -58]].map(([w, base, tip]) => (
          <g key={base}><polygon className="pine-l" points={`${-w},${base} 0,${base + w / 2} 0,${tip}`} /><polygon className="pine-r" points={`${w},${base} 0,${base + w / 2} 0,${tip}`} /></g>
        ))}
      </g></g>
    </g>);
  if (kind === "bush") return <g className="sway" style={sway}>{cube(0.42, 0, 10, "leaf", -0.1, 0.05)}{cube(0.28, 0, 8, "gold", 0.24, 0.12)}</g>;
  if (kind === "boulder") return <g>{shadow}{cube(0.5, 0, 12, "rock")}{cube(0.26, 0, 8, "rock", 0.3, 0.14)}</g>;
  if (kind === "flowers" || kind === "shroom") return (
    <g transform={`translate(${sx},${sy})`}><g className={kind === "flowers" ? "sway" : undefined} style={sway}>
      {[[-9, 0], [3, 5], [8, -4]].map(([a, b], i) => kind === "flowers"
        ? <g key={i}><path d={`M${a},${b} v-5`} className="tx-blade" /><circle cx={a} cy={b - 6} r="2.4" className={`bloom-${i}`} /></g>
        : <g key={i}><rect x={a - 1} y={b - 5} width="2.5" height="5" fill="#f3e6d0" /><path d={`M${a - 5},${b - 5} q5,-8 11,0 z`} className="bloom-0" /></g>)}
    </g></g>);
  if (kind === "lamppost") return (
    <g>{cube(0.12, 0, 26, "trunk")}
      <circle cx={sx} cy={sy - 31} r="24" className="glow" />
      {cube(0.24, 26, 9, "lantern")}
    </g>);
  if (kind === "well") return (
    <g>{shadow}{cube(0.7, 0, 13, "rock")}{cube(0.46, 12, 2, "water")}
      {cube(0.09, 13, 20, "trunk", -0.3, 0)}{cube(0.09, 13, 20, "trunk", 0.3, 0)}{cube(0.82, 32, 5, "roof")}</g>);
  return null;
}
