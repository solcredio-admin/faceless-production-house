import { worker } from "../../lib/worker";
import ScheduleCalendar from "./ScheduleCalendar";

export const dynamic = "force-dynamic";
export const metadata = { title: "Publishing schedule" };

export default async function SchedulePage() {
  let publications = [], unscheduled = [], channels = [], error = null, fallback = false;
  try {
    const data = await worker("/schedule?days_back=45&days_ahead=90");
    publications = data.publications || [];
    unscheduled = data.unscheduled || [];
    channels = data.channels || [];
  } catch (e) {
    // Graceful fallback if the remote worker container hasn't deployed /schedule yet.
    if (e.status === 404) {
      fallback = true;
      try {
        const [pub, n] = await Promise.all([worker("/published?limit=500"), worker("/niches")]);
        publications = pub.filter((p) => p.publication_id);
        unscheduled = pub.filter((p) => !p.publication_id && p.production_status === "approved").map((p) => ({
          production_id: p.production_id, channel_id: p.channel_id, channel: p.channel, topic: p.topic, approved_by: p.approved_by, approved_at: p.approved_at,
        }));
        channels = (n.niches || []).map((c) => ({
          id: c.id, name: c.name, status: c.status, daily_quota: null, timezone: "Asia/Manila", publish_times: [], next_slot: null,
          accounts: (c.accounts || []).map((a) => ({ platform: a.platform, label: a.handle, enabled: a.status === "active" })),
        }));
      } catch (e2) {
        error = e2.message;
      }
    } else {
      error = e.message;
    }
  }

  return (
    <main>
      <header className="masthead small">
        <h1>Publishing schedule</h1>
        <p className="lede">Plan, inspect, and reschedule upcoming posts across every channel and platform.</p>
      </header>
      {error ? (
        <p className="error">Couldn't reach the worker: {error}</p>
      ) : (
        <>
          {fallback && <p className="note">Showing read-only schedule from published data (redeploy the worker image to enable live rescheduling and channel next-slot previews).</p>}
          <ScheduleCalendar
            initialPublications={publications}
            initialUnscheduled={unscheduled}
            channels={channels}
            canManage={!fallback}
          />
        </>
      )}
    </main>
  );
}
