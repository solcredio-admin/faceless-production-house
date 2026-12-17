"use client";
import { useState } from "react";

const TABS = [
  ["videos", "Videos"],
  ["stats", "Statistics"],
  ["channels", "Channels"],
  ["schedule", "Schedule"],
  ["workers", "Workers"],
  ["reports", "Alerts"],
];

export default function PortfolioTabs({
  initialTab = "videos",
  videosSlot,
  statsSlot,
  channelsSlot,
  scheduleSlot,
  workersSlot,
  reportsSlot,
}) {
  const [tab, setTab] = useState(TABS.some(([k]) => k === initialTab) ? initialTab : "videos");

  function selectTab(next) {
    setTab(next);
    if (typeof window !== "undefined") {
      const url = new URL(window.location.href);
      url.searchParams.set("tab", next);
      window.history.replaceState(null, "", url.pathname + url.search);
    }
  }

  const slots = {
    videos: videosSlot,
    stats: statsSlot,
    channels: channelsSlot,
    schedule: scheduleSlot,
    workers: workersSlot,
    reports: reportsSlot,
  };

  return (
    <>
      <nav className="tabs main" role="tablist" aria-label="Overview sections">
        {TABS.map(([k, label]) => (
          <button
            key={k}
            type="button"
            role="tab"
            id={`portfolio-tab-${k}`}
            aria-selected={tab === k}
            aria-controls={`portfolio-panel-${k}`}
            className={k === tab ? "tab on" : "tab"}
            onClick={() => selectTab(k)}
          >
            {label}
          </button>
        ))}
      </nav>
      <div
        role="tabpanel"
        id={`portfolio-panel-${tab}`}
        aria-labelledby={`portfolio-tab-${tab}`}
      >
        {slots[tab]}
      </div>
    </>
  );
}
