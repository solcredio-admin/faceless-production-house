import { MastheadSkeleton, CardGridSkeleton, PanelSkeleton, PageSkeletonFrame } from "../Skeleton";

export default function AccountsLoading() {
  return (
    <PageSkeletonFrame label="Loading channels and accounts">
      <MastheadSkeleton width="12rem" />
      <PanelSkeleton titleWidth="15rem" rows={2} />
      <CardGridSkeleton count={4} colsClass="chan-grid" />
    </PageSkeletonFrame>
  );
}
