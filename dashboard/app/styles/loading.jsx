import { MastheadSkeleton, PanelSkeleton, CardGridSkeleton, PageSkeletonFrame } from "../Skeleton";

export default function StylesLoading() {
  return (
    <PageSkeletonFrame label="Loading visual styles">
      <MastheadSkeleton width="10rem" />
      <PanelSkeleton titleWidth="16rem" rows={2} />
      <CardGridSkeleton count={4} colsClass="chan-grid" />
    </PageSkeletonFrame>
  );
}
