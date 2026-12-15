import { create } from "zustand";

// Scene reads this by selector; hover/selection never re-render the whole canvas tree.
export const useWorld = create((set) => ({
  workers: [], jobs: {}, queuedByKind: {}, loading: true,
  hover: null, selected: null, reduced: false,
  setData: (d) => set({ workers: d?.workers || [], jobs: d?.jobs || {}, queuedByKind: d?.queued_by_kind || {}, loading: false }),
  setHover: (hover) => set({ hover }),
  select: (selected) => set({ selected }),
  setReduced: (reduced) => set({ reduced }),
}));
export const api = { bots: {}, pos: {}, controls: null, zoomBy: () => {}, reset: () => {} };
