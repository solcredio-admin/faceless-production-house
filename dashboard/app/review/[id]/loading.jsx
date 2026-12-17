import { MastheadSkeleton, PanelSkeleton, SkelBar, PageSkeletonFrame } from "../../Skeleton";

export default function ReviewItemLoading() {
  return (
    <PageSkeletonFrame label="Loading video review studio">
      <MastheadSkeleton width="18rem" />
      <div className="review-grid" aria-hidden="true">
        <div className="panel">
          <SkelBar width="100%" height="32rem" />
        </div>
        <div>
          <PanelSkeleton titleWidth="10rem" rows={5} />
          <PanelSkeleton titleWidth="12rem" rows={4} />
        </div>
      </div>
    </PageSkeletonFrame>
  );
}
