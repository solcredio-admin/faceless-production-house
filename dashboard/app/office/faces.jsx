// LED expressions drawn on the bot's screen, centred on (0,0) in a box about 15 wide and 11 tall.
const CYAN = "#63ecff", RED = "#ff6b7f", PINK = "#ff8fd0", GOLD = "#ffd75e", INK = "#0a1530";

const eyes = (draw) => <>{[-4.5, 4.5].map((x) => <g key={x} transform={`translate(${x},-1)`}>{draw(x < 0 ? -1 : 1)}</g>)}</>;
const line = (d, color = CYAN, width = 1.5) => <path d={d} fill="none" stroke={color} strokeWidth={width} strokeLinecap="round" strokeLinejoin="round" />;
const bar = (w, h, color = CYAN, y = -h / 2) => <rect x={-w / 2} y={y} width={w} height={h} rx="0.5" fill={color} />;
const HEART = "M0,2.6 L-2.8,-0.2 A1.5,1.5 0 0 1 0,-2 A1.5,1.5 0 0 1 2.8,-0.2 Z";
const STAR = "M0,-3 L0.9,-0.9 L3,-0.8 L1.3,0.7 L1.9,2.8 L0,1.6 L-1.9,2.8 L-1.3,0.7 L-3,-0.8 L-0.9,-0.9 Z";

const FACES = {
  focused: () => eyes(() => bar(2.4, 6)),
  idle: () => <g className="blink">{eyes(() => bar(2.4, 5))}</g>,
  looking: () => <g transform="translate(1.4,0)">{eyes(() => bar(2.4, 5))}</g>,
  excited: () => <>{eyes(() => line("M-2,1 L0,-2.4 L2,1"))}<path d="M-3,2.6 h6 a3,2.8 0 0 1 -6,0z" fill={CYAN} /></>,
  happy: () => <>{eyes(() => line("M-2,0.6 L0,-1.8 L2,0.6"))}{line("M-2.8,3 q2.8,2.6 5.6,0")}</>,
  love: () => <><g className="beat">{eyes(() => <path d={HEART} fill={PINK} />)}</g>{line("M-2.4,3.4 q2.4,2 4.8,0", PINK)}</>,
  wink: () => <>{eyes((side) => (side < 0 ? bar(2.4, 5) : line("M-2,-0.5 L1.5,0.6 L-2,1.8")))}{line("M-2.4,3.2 q2.4,2.4 4.8,0")}</>,
  intense: () => <>{eyes((side) => <>{line(`M${-2.4 * side},0 L${2.4 * side},-2.6`)}{bar(2.2, 2.8, CYAN, 0)}</>)}{line("M-2.4,4 h4.8")}</>,
  stressed: () => <>{eyes(() => <><circle r="2.4" fill="none" stroke={CYAN} strokeWidth="1.2" /><circle r="0.8" fill={CYAN} /></>)}{line("M-3,4 l1.5,-1 l1.5,1 l1.5,-1 l1.5,1", CYAN, 1.1)}
    <path className="drip" d="M7,-5 q2,3 0,3.6 q-2,-0.6 0,-3.6" fill="#bfe6ff" /></>,
  dizzy: () => <>{eyes((side) => <g className="spin" style={{ animationDirection: side < 0 ? "normal" : "reverse" }}>{line("M0,0 a0.7,0.7 0 0 1 1.4,0 a1.5,1.5 0 0 1 -3,0 a2.2,2.2 0 0 1 4.4,0 a2.9,2.9 0 0 1 -5.8,0", GOLD, 0.9)}</g>)}
    {line("M-3,4.4 q1.5,-2 3,0 t3,0", GOLD, 1.1)}</>,
  bored: () => <>{eyes(() => <>{line("M-2.2,-0.8 h4.4")}{bar(2.4, 2, CYAN, -0.4)}</>)}{line("M-1.6,4 h3.2")}</>,
  annoyed: () => <>{eyes((side) => line(`M${1.6 * side},-1.8 L${-1.6 * side},0 L${1.6 * side},1.8`))}{line("M-2.4,4.2 l2.4,-1 l2.4,1")}</>,
  upset: () => <>{eyes((side) => <>{line(`M${-2.4 * side},-2.8 L${2.4 * side},-0.8`, RED)}{bar(2.2, 2.6, RED, 0)}</>)}{line("M-2.6,4.8 q2.6,-2.8 5.2,0", RED)}
    <circle className="drip" cx="-5" cy="3" r="1" fill="#bfe6ff" /></>,
  broken: () => <>{eyes(() => line("M-2,-2 L2,2 M2,-2 L-2,2", RED))}{line("M-3,4 l1.5,-1.2 l1.5,1.2 l1.5,-1.2 l1.5,1.2", RED, 1.1)}</>,
  sleepy: () => <>{eyes(() => line("M-2,1 q2,1.4 4,0", CYAN, 1.2))}<text className="snore" x="1" y="-1.6" fontSize="5.5" fontWeight="800" fill={CYAN} textAnchor="middle">zZ</text></>,
  proud: () => <>{eyes(() => <path d={STAR} fill={GOLD} />)}{line("M-2.8,3.2 q2.8,2.4 5.6,0", GOLD)}</>,
};

// The screen is on the left face when facing sw and the right face when facing se; ne and nw show the back.
const SCREENS = { sw: "translate(-10,-8) matrix(1,0.37,0,1,0,0)", se: "translate(9.7,-8) matrix(1,-0.37,0,1,0,0)" };

export function Face({ kind, facing }) {
  const draw = FACES[kind] || FACES.focused;
  if (!SCREENS[facing]) return null;
  return <g className="led-face" transform={SCREENS[facing]}><rect x="-7.5" y="-6" width="15" height="12" fill={INK} opacity=".55" />{draw()}</g>;
}

// Little stars circling an overworked bot's antenna.
export function DizzyStars() {
  return (
    <g transform="translate(0,-40) scale(1,0.4)">
      <g className="orbit">{[0, 120, 240].map((a) => <path key={a} d={STAR} fill={GOLD} transform={`rotate(${a}) translate(13,0) scale(1.1,2.4)`} />)}</g>
    </g>
  );
}
