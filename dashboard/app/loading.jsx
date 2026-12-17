import { MastheadSkeleton, PanelSkeleton, PageSkeletonFrame } from "./Skeleton";

export default function Loading() {
  return (
    <PageSkeletonFrame label="Loading workspace">
      <MastheadSkeleton width="14rem" />
      <PanelSkeleton titleWidth="12rem" rows={5} />
      <PanelSkeleton titleWidth="10rem" rows={4} />
    </PageSkeletonFrame>
  );
}
