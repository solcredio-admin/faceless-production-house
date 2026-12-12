// Same scene on every load.
export const rng = (seed) => () => (seed = (seed * 48271) % 2147483647) / 2147483647;
