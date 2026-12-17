import { MastheadSkeleton, TablePanelSkeleton, PageSkeletonFrame } from "../Skeleton";

export default function TopicsLoading() {
  return (
    <PageSkeletonFrame label="Loading topics">
      <MastheadSkeleton width="10rem" />
      <TablePanelSkeleton titleWidth="12rem" cols={5} rows={8} />
    </PageSkeletonFrame>
  );
}
