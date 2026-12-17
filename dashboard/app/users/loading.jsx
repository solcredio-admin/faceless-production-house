import { MastheadSkeleton, TablePanelSkeleton, PanelSkeleton, PageSkeletonFrame } from "../Skeleton";

export default function UsersLoading() {
  return (
    <PageSkeletonFrame label="Loading user management">
      <MastheadSkeleton width="13rem" />
      <TablePanelSkeleton titleWidth="8rem" cols={4} rows={5} />
      <PanelSkeleton titleWidth="10rem" rows={3} />
    </PageSkeletonFrame>
  );
}
