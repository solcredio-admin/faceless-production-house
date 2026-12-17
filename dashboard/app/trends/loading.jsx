import { MastheadSkeleton, PanelSkeleton, CardGridSkeleton, PageSkeletonFrame } from "../Skeleton";

export default function TrendsLoading() {
  return (
    <PageSkeletonFrame label="Loading trends and formulas">
      <MastheadSkeleton width="16rem" />
      <PanelSkeleton titleWidth="20rem" rows={1} />
      <CardGridSkeleton count={4} colsClass="chan-grid" />
    </PageSkeletonFrame>
  );
}
