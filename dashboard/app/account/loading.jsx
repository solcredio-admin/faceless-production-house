import { MastheadSkeleton, PanelSkeleton, PageSkeletonFrame } from "../Skeleton";

export default function AccountLoading() {
  return (
    <PageSkeletonFrame label="Loading account settings">
      <MastheadSkeleton width="13rem" />
      <PanelSkeleton titleWidth="11rem" rows={4} />
    </PageSkeletonFrame>
  );
}
