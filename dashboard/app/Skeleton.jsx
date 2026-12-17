// Reusable accessible skeleton primitives for instant route & panel transitions.

export function SkelBar({ width = "100%", height = "0.9rem", className = "" }) {
  return <span className={`skel ${className}`} style={{ width, height }} aria-hidden="true" />;
}

export function MastheadSkeleton({ width = "12rem" }) {
  return (
    <header className="masthead small" aria-hidden="true">
      <SkelBar width={width} height="1.8rem" />
      <SkelBar width="min(34rem, 90%)" height="0.95rem" className="skel-mt" />
    </header>
  );
}

export function KpiGridSkeleton({ count = 6 }) {
  return (
    <div className="totals" aria-hidden="true">
      {Array.from({ length: count }).map((_, i) => (
        <div key={i}>
          <SkelBar width="65%" height="0.72rem" />
          <SkelBar width="48%" height="1.55rem" className="skel-mt-sm" />
        </div>
      ))}
    </div>
  );
}

export function PanelSkeleton({ titleWidth = "11rem", rows = 4 }) {
  return (
    <section className="panel" aria-hidden="true">
      <SkelBar width={titleWidth} height="1.2rem" />
      <div className="skel-stack">
        {Array.from({ length: rows }).map((_, i) => (
          <SkelBar key={i} width={`${92 - (i % 3) * 14}%`} height="0.88rem" />
        ))}
      </div>
    </section>
  );
}

export function TablePanelSkeleton({ titleWidth = "11rem", cols = 5, rows = 6 }) {
  return (
    <section className="panel" aria-hidden="true">
      <SkelBar width={titleWidth} height="1.2rem" />
      <div className="skel-table">
        {Array.from({ length: rows }).map((_, r) => (
          <div key={r} className="skel-row" style={{ gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))` }}>
            {Array.from({ length: cols }).map((__, c) => (
              <SkelBar key={c} width={c === 0 ? "82%" : "64%"} height={r === 0 ? "0.72rem" : "0.88rem"} />
            ))}
          </div>
        ))}
      </div>
    </section>
  );
}

export function CardGridSkeleton({ count = 4, colsClass = "chan-grid" }) {
  return (
    <div className={colsClass} aria-hidden="true">
      {Array.from({ length: count }).map((_, i) => (
        <section key={i} className="panel">
          <div className="skel-between">
            <SkelBar width="48%" height="1.15rem" />
            <SkelBar width="4.5rem" height="1.15rem" className="skel-pill" />
          </div>
          <div className="skel-stack">
            <SkelBar width="86%" height="0.85rem" />
            <SkelBar width="72%" height="0.85rem" />
            <SkelBar width="92%" height="0.85rem" />
            <SkelBar width="58%" height="0.85rem" />
          </div>
        </section>
      ))}
    </div>
  );
}

export function QueueSkeleton({ count = 6 }) {
  return (
    <div className="queue" aria-hidden="true">
      {Array.from({ length: count }).map((_, i) => (
        <div key={i} className="panel skel-queue-row">
          <SkelBar width="3.2rem" height="0.95rem" />
          <SkelBar width={`${60 + (i % 3) * 12}%`} height="0.95rem" />
          <SkelBar width="5.5rem" height="0.85rem" />
        </div>
      ))}
    </div>
  );
}

export function PageSkeletonFrame({ label = "Loading page", children }) {
  return (
    <main aria-busy="true" aria-live="polite">
      <span className="sr-only">{label}</span>
      {children}
    </main>
  );
}
