import { MastheadSkeleton, KpiGridSkeleton, TablePanelSkeleton, SkelBar, PageSkeletonFrame } from "../Skeleton";

export default function PortfolioLoading() {
  return (
    <PageSkeletonFrame label="Loading overview">
      <MastheadSkeleton width="10rem" />
      <KpiGridSkeleton count={10} />
      <div className="tabs main" aria-hidden="true">
        {Array.from({ length: 4 }).map((_, i) => (
          <SkelBar key={i} width="6.5rem" height="2rem" className="skel-tab" />
        ))}
      </div>
      <TablePanelSkeleton titleWidth="12rem" cols={6} rows={7} />
    </PageSkeletonFrame>
  );
}
