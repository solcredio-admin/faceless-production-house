import StudioTabs from "../StudioTabs";
import { CardGridSkeleton, PanelSkeleton, PageSkeletonFrame } from "../Skeleton";

export default function AccountsLoading() {
  return (
    <PageSkeletonFrame label="Loading customization">
      <header className="masthead small">
        <h1>Studio</h1>
        <p className="lede">Trends, visual styles, and channel customization.</p>
      </header>
      <StudioTabs />
      <PanelSkeleton titleWidth="15rem" rows={2} />
      <CardGridSkeleton count={4} colsClass="chan-grid" />
    </PageSkeletonFrame>
  );
}
