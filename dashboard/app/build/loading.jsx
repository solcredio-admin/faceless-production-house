import { MastheadSkeleton, PanelSkeleton, SkelBar, PageSkeletonFrame } from "../Skeleton";

export default function BuildLoading() {
  return (
    <PageSkeletonFrame label="Loading build progress">
      <MastheadSkeleton width="14rem" />
      <div className="strip" aria-hidden="true">
        {Array.from({ length: 8 }).map((_, i) => (
          <div key={i} className="panel">
            <SkelBar width="2rem" height="2rem" />
            <SkelBar width="80%" height="0.8rem" className="skel-mt-sm" />
            <SkelBar width="100%" height="0.4rem" className="skel-mt-sm" />
          </div>
        ))}
      </div>
      <PanelSkeleton titleWidth="12rem" rows={6} />
    </PageSkeletonFrame>
  );
}
