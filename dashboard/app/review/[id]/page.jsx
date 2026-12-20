import Link from "next/link";
import { notFound } from "next/navigation";
import { worker, TAG_LABELS, STATUS_LABELS } from "../../../lib/worker";
import { currentUser, isPublicHost } from "../../../lib/session";
import MetadataEdit from "./MetadataEdit";
import Player from "./Player";
import ReviewForm from "./ReviewForm";
import AutoRefresh from "./AutoRefresh";
import ThumbPick from "./ThumbPick";
import TimelineEditor from "./TimelineEditor";

export const dynamic = "force-dynamic";

export async function generateMetadata({ params }) {
  const { id } = await params;
  return { title: `Review ${id}` };
}

export default async function ReviewPage({ params, searchParams }) {
  const { id } = await params;
  const autoplay = (await searchParams)?.autoplay === "1";
  let p;
  try {
    p = await worker(`/productions/${encodeURIComponent(id)}/detail`);
  } catch (e) {
    if (e.status === 404) notFound();
    throw e;
  }
  const waiting = await worker(`/productions?status=awaiting_review&limit=200`).catch(() => []);
  const next = waiting.find((w) => w.id !== p.id)?.id ?? null;
  const md = p.metadata || {};
  const curated = p.source !== "auto";
  const canEdit = curated && p.status === "awaiting_review" && (await currentUser())?.role === "admin" && !(await isPublicHost());
  const qa = p.qa?.checks || {};
  const working = !["awaiting_review", "approved", "scheduled", "published", "rejected", "failed"].includes(p.status);
  // The cut editor: curated uploads only, admin only. Boards made before it existed have no reply to start from.
  const ed = canEdit ? await worker(`/productions/${encodeURIComponent(id)}/editor`).catch(() => null) : null;

  return (
    <main className="review">
      <p className="crumb"><Link href="/review">← Review queue</Link></p>
      <header className="masthead small">
        <h1>{md.title || p.topic}</h1>
        <p className="lede">{p.channel} · {p.id} · {STATUS_LABELS[p.status] || p.status}</p>
        {curated && <p><span className="status s-hold">Curated</span> {p.source === "script" ? "Script is human-supplied" : "Your own recording"}{p.upload_name ? `: ${p.upload_name}` : ""}</p>}
      </header>

      <AutoRefresh active={working} />
      {p.log?.length > 0 && (
        <details className="panel" open={working}>
          <summary><strong>Edit log</strong>{working ? ` (live: ${STATUS_LABELS[p.status] || p.status})` : ""}</summary>
          <ul className="plain small">
            {p.log.map((l, i) => (
              <li key={i}>{new Date(l.at).toLocaleTimeString()} {STATUS_LABELS[l.action] || l.action.replaceAll("_", " ")}{l.actor && l.actor !== "pipeline" ? ` (${l.actor})` : ""}</li>
            ))}
          </ul>
        </details>
      )}

      {p.qa?.checks?.warnings?.length > 0 && (
        <section className="panel">
          <h2>Warnings</h2>
          <ul className="plain small">{p.qa.checks.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
        </section>
      )}

      <div className={md.format === "long-16x9" ? "review-grid long" : "review-grid"}>
        <section className="player">
          {p.video ? (
            <Player src={`/media/${p.id}/${p.video}`} autoplay={autoplay} vertical={md.format !== "long-16x9"} />
          ) : (
            <p className="note">No render yet.</p>
          )}
          {p.thumbnail && <p><a href={`/media/${p.id}/${p.thumbnail}`}><img className="thumb" src={`/media/${p.id}/${p.thumbnail}`} alt="Thumbnail that will be sent with the upload" /></a></p>}
          {p.thumbnail_tests?.length > 1 && (
            <>
              <p className="note">If you approve, YouTube shows each of these thumbnails for a few days and the best one stays. Set your own thumbnail to turn this off.</p>
              {p.thumbnail_tests.map((t) => (
                <a key={t.path} href={`/media/${p.id}/${t.path}`}><img className="thumb" src={`/media/${p.id}/${t.path}`} alt={`Thumbnail with the text "${t.text}"`} /></a>
              ))}
            </>
          )}
          {p.status === "awaiting_review" && p.video && <ThumbPick id={p.id} canUpload={(await currentUser())?.role === "admin" && !(await isPublicHost())} />}
          {p.status === "awaiting_review" && <p className="note">Playback from TrueNAS was verified before this video entered the queue.</p>}
        </section>

        <aside className="decide">
          <ReviewForm key={p.id} id={p.id} status={p.status} statusLabel={STATUS_LABELS[p.status] || p.status} tags={p.tags} labels={TAG_LABELS}
                      nextId={next} last={p.feedback?.[p.feedback.length - 1] || null}
                      botRejected={p.status === "rejected" && p.bot_reviews?.some((r) => r.decision === "reject")} />
          {p.bot_reviews?.map((r, i) => (
            <section className="panel" key={`${r.created_at}-${i}`}>
              <h2>Quality bot: {r.decision === "abstain" ? "Needs human review" : r.decision}</h2>
              <p className="note">{Math.round(Number(r.confidence) * 100)}% confidence · {r.model}</p>
              {r.reasons?.length > 0 && <p><strong>Why:</strong> {r.reasons.map((t) => TAG_LABELS[t] || t).join(", ")}</p>}
              <p>{r.notes}</p>
            </section>
          ))}
          {p.feedback?.length > 0 && (
            <section className="panel">
              <h2>Earlier decisions</h2>
              <ul className="plain">
                {p.feedback.map((f, i) => (
                  <li key={i}><strong>{f.decision}</strong> by {f.reviewer}: {(f.reasons || []).map((r) => TAG_LABELS[r] || r).join(", ")}{f.notes ? `. "${f.notes}"` : ""}</li>
                ))}
              </ul>
            </section>
          )}
        </aside>
      </div>

      {ed?.editable && <TimelineEditor key={p.id + ed.duration_s} id={p.id} ed={ed} />}

      <div className="cols even">
        <section>
          <h2>Title and description</h2>
          {canEdit ? (
            <MetadataEdit key={md.title + md.description} id={p.id} title={md.title} description={md.description} generated={md.generated} />
          ) : (
            <>
              {curated && md.generated && <p className="note">Generated.</p>}
              <ol className="plain">{(md.title_options || []).map((t) => <li key={t}>{t}</li>)}</ol>
              <pre className="desc">{md.description}</pre>
            </>
          )}
        </section>
        {md.pinned_comment && (
          <section>
            <h2>Link to the full episode</h2>
            <p>YouTube lets only you do these two, in Studio after publishing: pin this comment, and set the episode as the Short&apos;s related video.</p>
            <pre className="desc">{md.pinned_comment}</pre>
          </section>
        )}
        <section>
          <h2>Script{p.script_meta?.human_supplied ? " (human-supplied)" : p.script_meta?.from === "speaker" ? " (your words, as kept)" : ""}</h2>
          <p className="script">{p.script}</p>
          <p className="note">
            Persona {p.persona || "default"} · template {p.template}{p.hook_type ? ` · hook ${p.hook_type}` : ""} · voice speed {p.voice_speed ?? 1}
            {p.narration?.duration_s ? ` · ${Math.round(p.narration.duration_s)} s` : ""}
          </p>
          {p.script_meta?.lessons_applied?.length > 0 && (
            <>
              <h3>Lessons this script applied</h3>
              <ul className="plain small">{p.script_meta.lessons_applied.map((l) => <li key={l}>{l}</li>)}</ul>
            </>
          )}
        </section>
      </div>

      <div className="cols even">
        <section>
          <h2>Facts it was written from</h2>
          {curated ? <p className="note">No fact sheet: nothing was written or fact-checked by the studio. Check the claims yourself.</p> : (
            <>
              <p className="note">Source: <a href={p.source_url} target="_blank" rel="noreferrer">{p.source_url}</a> (single source; check anything surprising).</p>
              <ul className="facts">{(p.facts || []).map((f) => <li key={f}>{f}</li>)}</ul>
            </>
          )}
        </section>
        <section>
          <h2>Quality checks</h2>
          <ul className="checks">
            {Object.entries(qa.checks || {}).map(([k, v]) => (
              <li key={k} className={v ? "ok" : "bad"}><span>{v ? "Pass" : "Fail"}</span>{k.replaceAll("_", " ")}</li>
            ))}
            {p.subtitles_qa && (
              <li className={p.subtitles_qa.sync_ok ? "ok" : "bad"}>
                <span>{p.subtitles_qa.sync_ok ? "Pass" : "Fail"}</span>subtitle sync ({Math.round((p.subtitles_qa.aligned_ratio || 0) * 100)}% of words aligned)
              </li>
            )}
          </ul>
          {qa.measurements && (
            <p className="note">
              {qa.measurements.width}×{qa.measurements.height}, {qa.measurements.fps} fps, {qa.measurements.duration_s} s,
              {" "}{qa.measurements.lufs} LUFS, peak {qa.measurements.true_peak_db} dB, {qa.measurements.mb} MB
            </p>
          )}
          {!curated && <p className="note">Topic score {p.topic_score} ({(p.topic_class || "").replaceAll("_", " ")}).</p>}
          <h3>Footage credits</h3>
          {p.credits?.length ? (
            <ul className="plain small">
              {p.credits.map((c) => <li key={c.url}><a href={c.url} target="_blank" rel="noreferrer">{c.attribution}</a> ({c.license})</li>)}
            </ul>
          ) : <p className="note">Original graphics only.</p>}
        </section>
      </div>
    </main>
  );
}
