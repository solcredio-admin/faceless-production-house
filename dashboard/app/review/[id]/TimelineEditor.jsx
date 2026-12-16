"use client";
import { useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";

const TOOLS = [
  ["cut", "Cut or keep"], ["emphasis", "Emphasis"], ["callout", "Callout"], ["hook", "Headline sentence"],
];
const HELP = {
  cut: "Click a word to cut it from the video, click again to bring it back.",
  emphasis: "Click a kept word to stress it.",
  callout: "Click a number or name to show it as an on-screen callout.",
  hook: "Click any word to make its whole sentence the headline.",
  fix: "Click a word to correct a typo in the captions. Only the text changes, never the timing.",
};

// The timeline of an upload: every spoken word, with what the editor does to it. Saving sends the same kind of reply
// Claude gives, so the worker checks it the same way and re-renders; nothing is overwritten.
export default function TimelineEditor({ id, ed }) {
  const router = useRouter();
  const r = ed.reply;
  const [kept, setKept] = useState(() => new Set(r.keep.flatMap((k) => Array.from({ length: k.last - k.first + 1 }, (_, n) => k.first + n))));
  const [emph, setEmph] = useState(() => new Set(r.emphasis));
  const [callouts, setCallouts] = useState(r.callouts);
  const [hook, setHook] = useState(r.hook);
  const [style, setStyle] = useState(r.caption_style);
  const [broll, setBroll] = useState(r.broll);
  const [tool, setTool] = useState("cut");
  const [fixes, setFixes] = useState({});   // word index -> corrected text
  const [state, setState] = useState({ busy: false, error: null, done: false });
  const strip = useRef(null);
  const [drag, setDrag] = useState(null);   // {run, side, base}: dragging a clip edge, from the kept words at drag start
  const total = ed.words.at(-1)?.[3] || 1;
  const runs = useMemo(() => {
    const out = [];
    for (const i of [...kept].sort((a, b) => a - b)) (out.at(-1)?.last === i - 1 ? (out.at(-1).last = i) : out.push({ first: i, last: i }));
    return out.map((r) => ({ ...r, start: ed.words[r.first][2], end: ed.words[r.last][3] }));
  }, [kept, ed]);
  // Dragging an edge snaps to the nearest word and never crosses the neighbouring clip.
  function move(e) {
    if (!drag) return;
    const box = strip.current.getBoundingClientRect();
    const t = Math.min(Math.max((e.clientX - box.left) / box.width, 0), 1) * total;
    const near = (pick) => ed.words.reduce((best, w) => (Math.abs(w[pick] - t) < Math.abs(ed.words[best][pick] - t) ? w[0] : best), 0);
    const { first, last, prev, next } = drag.run, next_ = new Set(drag.base);
    if (drag.side === "left") {
      const to = Math.min(Math.max(near(2), prev + 1), last);
      for (let i = Math.min(first, to); i < Math.max(first, to); i++) to > first ? next_.delete(i) : next_.add(i);
    } else {
      const to = Math.max(Math.min(near(3), next - 1), first);
      for (let i = Math.min(last, to) + 1; i <= Math.max(last, to); i++) to > last ? next_.add(i) : next_.delete(i);
    }
    setKept(next_);
  }
  const okCallout = useMemo(() => new Set(ed.callout_ok), [ed]);
  const inCallout = (i) => callouts.some((c) => i >= c.first && i <= c.last);
  const inHook = (i) => i >= hook.first && i <= hook.last;
  const flip = (set, i) => { const n = new Set(set); n.has(i) ? n.delete(i) : n.add(i); return n; };

  function click(i) {
    if (tool === "fix") {
      const now = fixes[i] ?? ed.words[i][1];
      const text = window.prompt("Correct this word", now);
      if (text && text.trim()) setFixes((f) => ({ ...f, [i]: text.trim() }));
    } else if (tool === "cut") setKept((k) => flip(k, i));
    else if (!kept.has(i)) return;
    else if (tool === "emphasis") setEmph((e) => flip(e, i));
    else if (tool === "callout") {
      if (inCallout(i)) setCallouts((c) => c.filter((x) => !(i >= x.first && i <= x.last)));
      else if (okCallout.has(i)) setCallouts((c) => [...c, { first: i, last: i }].sort((a, b) => a.first - b.first));
    } else if (tool === "hook") {
      const s = ed.sentences.find(([a, b]) => i >= a && i <= b);
      if (s) setHook({ first: s[0], last: s[1] });
    }
  }

  const hookCut = Array.from({ length: hook.last - hook.first + 1 }, (_, n) => hook.first + n).some((i) => !kept.has(i));
  const problem = !kept.size ? "Keep at least one word." : hookCut ? "The headline sentence has cut words. Pick another headline or bring them back." : null;

  function build() {
    const sorted = [...kept].sort((a, b) => a - b), keep = [];
    for (const i of sorted) (keep.at(-1)?.last === i - 1 ? (keep.at(-1).last = i) : keep.push({ first: i, last: i }));
    const all = (c) => Array.from({ length: c.last - c.first + 1 }, (_, n) => c.first + n).every((i) => kept.has(i));
    return { keep, hook, emphasis: [...emph].filter((i) => kept.has(i)).sort((a, b) => a - b), callouts: callouts.filter(all),
             caption_style: style, broll: broll.filter((b) => kept.has(b.word) && b.query.trim()).slice(0, ed.max_broll) };
  }

  async function save() {
    setState({ busy: true, error: null, done: false });
    const res = await fetch(`/api/review/${id}/edit`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ reply: build(), fixes }) });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) return setState({ busy: false, error: body.error || "Couldn't save the edit.", done: false });
    setState({ busy: false, error: null, done: true });
    router.refresh();
  }

  const cls = (i) => ["tw", !kept.has(i) && "cut", emph.has(i) && "emph", inCallout(i) && "call", inHook(i) && "hook"].filter(Boolean).join(" ");
  return (
    <section className="panel timeline-editor">
      <h2>Edit the cut</h2>
      <p className="note">Change what is kept, then re-render. It takes a few minutes and comes back to this queue. The earlier version is kept.</p>
      <div className="seg" role="radiogroup" aria-label="Tool">
        {TOOLS.map(([k, label]) => (
          <button type="button" key={k} role="radio" aria-checked={tool === k} className={`seg-btn ${tool === k ? "on" : ""}`} onClick={() => setTool(k)}>{label}</button>
        ))}
      </div>
      <p className="note">{HELP[tool]}</p>
      <div className="strip" ref={strip} aria-hidden="true" onPointerMove={move} onPointerUp={() => setDrag(null)} onPointerLeave={() => setDrag(null)}>
        {runs.map((r, n) => {
          const run = { ...r, prev: runs[n - 1] ? runs[n - 1].last : -1, next: runs[n + 1] ? runs[n + 1].first : ed.words.length };
          const grab = (side) => (e) => { e.currentTarget.setPointerCapture?.(e.pointerId); setDrag({ run, side, base: new Set(kept) }); };
          return (
            <div key={r.first} className="clip" style={{ left: `${(r.start / total) * 100}%`, width: `${((r.end - r.start) / total) * 100}%` }}>
              <span className="edge l" onPointerDown={grab("left")} />
              <span className="edge r" onPointerDown={grab("right")} />
            </div>
          );
        })}
      </div>
      <p className="note">Drag a clip's edges to trim it. Edges snap to words.</p>
      <p className="tw-words" aria-label="Transcript">
        {ed.words.map(([i, w]) => <button type="button" key={i} className={cls(i)} onClick={() => click(i)}>{fixes[i] ?? w}</button>)}
      </p>
      <p className="note">{kept.size} of {ed.words.length} words kept. Cut words show struck through.</p>
      <div className="chips" role="radiogroup" aria-label="Caption style">
        {["karaoke", "plain"].map((s) => (
          <button type="button" key={s} role="radio" aria-checked={style === s} className={style === s ? "chip on" : "chip"} onClick={() => setStyle(s)}>Captions: {s}</button>
        ))}
      </div>
      {broll.length > 0 && (
        <fieldset>
          <legend>B-roll</legend>
          {broll.map((b, n) => (
            <div className="broll-row" key={n}>
              <span className="note">at "{ed.words[b.word]?.[1]}"</span>
              <input value={b.query} maxLength={60} aria-label="Footage search" onChange={(e) => setBroll((l) => l.map((x, m) => (m === n ? { ...x, query: e.target.value } : x)))} />
              <button type="button" className="chip" onClick={() => setBroll((l) => l.filter((_, m) => m !== n))}>Remove</button>
            </div>
          ))}
        </fieldset>
      )}
      {(problem || state.error) && <p className="error" role="alert">{problem || state.error}</p>}
      {state.done && <p className="note" role="status">Saved. Re-rendering now.</p>}
      <button className="btn" type="button" disabled={state.busy || !!problem} onClick={save}>{state.busy ? "Saving…" : "Save and re-render"}</button>
    </section>
  );
}
