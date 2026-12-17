import StudioTabs from "../StudioTabs";
import { PanelSkeleton, CardGridSkeleton, PageSkeletonFrame } from "../Skeleton";

export default function TrendsLoading() {
  return (
    <PageSkeletonFrame label="Loading trends and formulas">
      <header className="masthead small">
        <h1>Studio</h1>
        <p className="lede">Trends, visual styles, and channel customization.</p>
      </header>
      <StudioTabs />
      <PanelSkeleton titleWidth="20rem" rows={1} />
      <CardGridSkeleton count={4} colsClass="chan-grid" />
    </PageSkeletonFrame>
  );
}
