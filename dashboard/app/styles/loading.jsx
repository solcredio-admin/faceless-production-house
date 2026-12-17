import StudioTabs from "../StudioTabs";
import { PanelSkeleton, CardGridSkeleton, PageSkeletonFrame } from "../Skeleton";

export default function StylesLoading() {
  return (
    <PageSkeletonFrame label="Loading visual styles">
      <header className="masthead small">
        <h1>Studio</h1>
        <p className="lede">Trends, visual styles, and channel customization.</p>
      </header>
      <StudioTabs />
      <PanelSkeleton titleWidth="16rem" rows={2} />
      <CardGridSkeleton count={4} colsClass="chan-grid" />
    </PageSkeletonFrame>
  );
}
