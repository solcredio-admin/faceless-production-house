"use client";
// Ambient sky over the town: drifting clouds, rain, and fireflies (dark) or pollen (light). All motion is CSS, see .town in globals.css.
import { useEffect, useState } from "react";

// Mostly sunny: 3 to 6 minutes of clear sky, then one time in four a short spell of clouds, half of those with rain.
const spell = () => {
  if (Math.random() > 0.25) return [["clear", 180 + Math.random() * 180]];
  return Math.random() < 0.5 ? [["cloudy", 40]] : [["cloudy", 20], ["rain", 40], ["cloudy", 20]];
};
const WEATHER = ["clear", "cloudy", "rain"];
const rnd = (i, k) => { const v = Math.sin(i * 12.9898 + k * 78.233) * 43758.5453; return v - Math.floor(v); }; // stable pseudo-random, so the sky is the same on every render
const CLOUD = [[0, 0, 62, 18], [-38, 7, 40, 14], [40, 6, 46, 15], [4, -11, 38, 14]];

export function useWeather() {
  const [wx, setWx] = useState("clear");
  useEffect(() => {
    const forced = new URLSearchParams(location.search).get("wx"); // ?wx=rain pins the weather
    if (WEATHER.includes(forced)) { setWx(forced); return; }
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let queue = [], t;
    const next = () => {
      if (!queue.length) queue = spell();
      const [state, secs] = queue.shift();
      setWx(state);
      t = setTimeout(next, secs * 1000);
    };
    next();
    return () => clearTimeout(t);
  }, []);
  return wx;
}

export function Weather({ wx, box: [x0, y0, w, h] }) {
  const raining = wx === "rain";
  const [showRain, setShowRain] = useState(false); // stay mounted while the rain fades out
  useEffect(() => {
    if (raining) { setShowRain(true); return; }
    const t = setTimeout(() => setShowRain(false), 4000);
    return () => clearTimeout(t);
  }, [raining]);
  const at = (i, k, ax, ay, m = 0) => [x0 + w * (0.05 + 0.9 * rnd(i, k + ax)), y0 + h * (0.08 + 0.84 * rnd(i, k + ay)) + m * h * (rnd(i, k + ay) - 0.5)]; // m widens the band past the letterbox
  return (
    <g className="sky" pointerEvents="none" style={{ "--span": `${w + 700}px` }}>
      {Array.from({ length: 6 }, (_, i) => {
        const y = y0 + h * (0.06 + 0.8 * rnd(i, 1)), s = 0.8 + rnd(i, 2) * 1.1;
        return (
          <g key={i} className="drift" style={{ animationDuration: `${110 + rnd(i, 3) * 80}s`, animationDelay: `${-rnd(i, 4) * 150}s` }}>
            <g transform={`translate(${x0 - 350},${y}) scale(${s})`}>
              <g className="cloud-shadow" transform="translate(40,120)">{CLOUD.map(([cx, cy, rx, ry], j) => <ellipse key={j} cx={cx} cy={cy} rx={rx} ry={ry * 0.6} />)}</g>
              <g className="cloud">{CLOUD.map(([cx, cy, rx, ry], j) => <ellipse key={j} cx={cx} cy={cy} rx={rx} ry={ry} />)}</g>
            </g>
          </g>
        );
      })}
      {Array.from({ length: 16 }, (_, i) => {
        const [x, y] = at(i, 7, 1, 2), d = { animationDuration: `${7 + rnd(i, 5) * 8}s`, animationDelay: `${-rnd(i, 6) * 15}s` };
        return <circle key={i} className="mote" cx={x} cy={y} r="2.2" style={d} />;
      })}
      {showRain && (
        <g className="rain">
          {Array.from({ length: 220 }, (_, i) => {
            const [x, y] = at(i, 11, 3, 4, 1.6);
            return <line key={i} x1={x} y1={y} x2={x - 5} y2={y + 18} style={{ animationDuration: `${0.55 + rnd(i, 8) * 0.4}s`, animationDelay: `${-rnd(i, 9)}s` }} />;
          })}
        </g>
      )}
    </g>
  );
}
