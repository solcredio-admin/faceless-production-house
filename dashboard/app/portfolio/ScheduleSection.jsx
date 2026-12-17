import { worker } from "../../lib/worker";
import ScheduleCalendar from "../schedule/ScheduleCalendar";

export default async function ScheduleSection() {
  let publications = [], unscheduled = [], channels = [], error = null, fallback = false;
  try {
    const data = await worker("/schedule?days_back=45&days_ahead=90");
    publications = data.publications || [];
    unscheduled = data.unscheduled || [];
    channels = data.channels || [];
  } catch (e) {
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

  if (error) return <p className="error">Couldn't load schedule: {error}</p>;
  return (
    <>
      {fallback && <p className="note">Read-only schedule view.</p>}
      <ScheduleCalendar
        initialPublications={publications}
        initialUnscheduled={unscheduled}
        channels={channels}
        canManage={!fallback}
      />
    </>
  );
}
