import { MastheadSkeleton, PanelSkeleton, QueueSkeleton, SkelBar, PageSkeletonFrame } from "../Skeleton";

export default function ReviewLoading() {
  return (
    <PageSkeletonFrame label="Loading review queue">
      <MastheadSkeleton width="9rem" />
      <PanelSkeleton titleWidth="14rem" rows={1} />
      <div className="tabs" aria-hidden="true">
        {Array.from({ length: 4 }).map((_, i) => (
          <SkelBar key={i} width="6.5rem" height="2rem" className="skel-tab" />
        ))}
      </div>
      <QueueSkeleton count={6} />
    </PageSkeletonFrame>
  );
}
