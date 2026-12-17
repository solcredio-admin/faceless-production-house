import { MastheadSkeleton, KpiGridSkeleton, CardGridSkeleton, PageSkeletonFrame } from "../Skeleton";

export default function WorkersLoading() {
  return (
    <PageSkeletonFrame label="Loading workers">
      <MastheadSkeleton width="11rem" />
      <KpiGridSkeleton count={4} />
      <CardGridSkeleton count={6} colsClass="chan-grid" />
    </PageSkeletonFrame>
  );
}
