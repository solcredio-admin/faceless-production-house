import { MastheadSkeleton, PanelSkeleton, SkelBar, PageSkeletonFrame } from "../Skeleton";

export default function ScheduleLoading() {
  return (
    <PageSkeletonFrame label="Loading schedule calendar">
      <MastheadSkeleton width="11rem" />
      <PanelSkeleton titleWidth="14rem" rows={1} />
      <section className="panel" aria-hidden="true">
        <div className="skel-calendar">
          {Array.from({ length: 28 }).map((_, i) => (
            <div key={i} className="skel-cal-cell">
              <SkelBar width="1.6rem" height="0.8rem" />
              {i % 3 === 0 && <SkelBar width="85%" height="0.75rem" className="skel-mt-sm" />}
            </div>
          ))}
        </div>
      </section>
    </PageSkeletonFrame>
  );
}
