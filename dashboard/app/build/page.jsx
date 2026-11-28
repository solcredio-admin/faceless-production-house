import data from "../../data/progress.json";

export const metadata = { title: "Build progress" };

const LABEL = { done: "Done", doing: "In progress", todo: "To do", blocked: "Blocked", hypothesis: "Hypothesis", recommended: "Launch first", third: "Launch third", hold: "On hold", active: "Active", paused: "Paused" };

const count = (tasks, s) => tasks.filter((t) => t.status === s).length;

function Status({ s }) {
  return <span className={`status s-${s}`}>{LABEL[s] ?? s}</span>;
}

export default function Page() {
  const all = data.phases.flatMap((p) => p.tasks);
  const done = count(all, "done");
  const current = data.phases.find((p) => p.id === data.currentPhase);
  const waiting = data.decisions.filter((d) => d.status !== "done");

  return (
    <main>
      <header className="masthead">
        <h1>{data.project}</h1>
        <p className="lede">
          Phase {current.id} of {data.phases.length}: {current.name}.{" "}
          {done} of {all.length} build tasks done. Updated {data.updated}.
        </p>
      </header>

      <ol className="strip" aria-label="Phases">
        {data.phases.map((p) => {
          const n = p.tasks.length;
          const d = (count(p.tasks, "done") / n) * 100;
          const g = (count(p.tasks, "doing") / n) * 100;
          return (
            <li key={p.id} className={p.id === data.currentPhase ? "seg current" : "seg"}>
              <a href={`#phase-${p.id}`}>
                <span className="seg-num">{p.id}</span>
                <span className="seg-name">{p.name}</span>
                <span className="bar" aria-hidden>
                  <span className="bar-done" style={{ width: `${d}%` }} />
                  <span className="bar-doing" style={{ width: `${g}%` }} />
                </span>
                <span className="seg-count">{count(p.tasks, "done")}/{n}</span>
              </a>
            </li>
          );
        })}
      </ol>

      <div className="cols">
        <section className="phases">
          <h2>Phases</h2>
          {data.phases.map((p) => (
            <details key={p.id} id={`phase-${p.id}`} open={p.id === data.currentPhase}>
              <summary>
                <span className="ph-num">{p.id}</span>
                <span className="ph-name">{p.name}</span>
                <span className="ph-count">{count(p.tasks, "done")}/{p.tasks.length}</span>
              </summary>
              <p className="goal">{p.goal}</p>
              <ul className="tasks">
                {p.tasks.map((t) => (
                  <li key={t.title} className={`task t-${t.status}`}>
                    <Status s={t.status} />
                    <div>
                      <span className="task-title">{t.title}</span>
                      {t.note && <p className="note">{t.note}</p>}
                    </div>
                  </li>
                ))}
              </ul>
            </details>
          ))}
        </section>

        <aside>
          <section className="panel waiting">
            <h2>Waiting on you</h2>
            {waiting.length === 0 ? (
              <p className="note">Nothing needs a decision right now.</p>
            ) : (
              <ul>
                {waiting.map((d) => (
                  <li key={d.title}>
                    <strong>{d.title}</strong>
                    <p className="note">{d.detail}</p>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="panel">
            <h2>Output so far</h2>
            <dl className="metrics">
              <div><dt>Videos produced</dt><dd>{data.metrics.videosProduced}</dd></div>
              <div><dt>Narrated drafts</dt><dd>{data.metrics.narratedDrafts ?? 0}</dd></div>
              <div><dt>Videos published</dt><dd>{data.metrics.videosPublished}</dd></div>
              <div><dt>Paid AI spend</dt><dd>${data.metrics.paidTokenSpendUsd.toFixed(2)}</dd></div>
            </dl>
          </section>

          <section className="panel">
            <h2>Channels</h2>
            <ul className="plain">
              {data.channels.map((c) => (
                <li key={c.id} className="row">
                  <span>{c.name}</span>
                  <Status s={c.status} />
                </li>
              ))}
            </ul>
          </section>
        </aside>
      </div>

      {data.findings?.length > 0 && (
        <section>
          <h2>What we've found so far</h2>
          <div className="findings">
            {data.findings.map((f) => (
              <div key={f.area}>
                <h3>{f.area}</h3>
                <ul className="plain">
                  {f.items.map((i) => <li key={i}>{i}</li>)}
                </ul>
              </div>
            ))}
          </div>
        </section>
      )}

      <section>
        <h2>Pipeline stages</h2>
        <p className="note">The brief's workflow list. Most stages run as background worker jobs fed by the pipeline feeder; n8n handles schedules.</p>
        <ul className="wf">
          {data.workflows.map(([id, name]) => {
            const s = data.workflowStatus[id] ?? "todo";
            return (
              <li key={id} className={`t-${s}`} title={LABEL[s]}>
                <span className="wf-id">{id}</span>
                <span>{name}</span>
              </li>
            );
          })}
        </ul>
      </section>

      <div className="cols even">
        <section>
          <h2>Success criteria</h2>
          <p className="note">{data.criteriaMet.length} of {data.criteria.length} met</p>
          <ul className="criteria">
            {data.criteria.map((c, i) => {
              const met = data.criteriaMet.includes(i + 1);
              return (
                <li key={c} className={met ? "met" : ""}>
                  <span className="box" aria-label={met ? "Met" : "Not met"} />
                  {c}
                </li>
              );
            })}
          </ul>
        </section>
        <section>
          <h2>Targets</h2>
          {data.targets.map((t) => (
            <div key={t.label} className="target">
              <h3>{t.label}</h3>
              <ul className="plain">
                {t.items.map((i) => <li key={i}>{i}</li>)}
              </ul>
            </div>
          ))}
        </section>
      </div>
    </main>
  );
}
