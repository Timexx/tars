// The drawn day. Morning and evening, where much happens, get more room than noon and night.
import { DAY_START, type Phase } from "./model";

/** The light of each time, for bands and dots. */
export const PHASE_COLOR: Record<Phase, string> = { early: "#7a4c44", waking: "#e0935f", active: "#f0cf9b", day: "#cfe0e2", evening: "#e08a55", winddown: "#7b3f3a", night: "#262b47" };

/** [until o'clock, width of one hour] */
const HOURS: [number, number][] = [[5, 0.6], [10, 2.2], [17, 0.6], [24, 1.4], [27, 0.6]];
const POINTS: [number, number][] = [[DAY_START, 0]];
for (const [until, width] of HOURS) { const [m, x] = POINTS.at(-1)!; POINTS.push([until * 60, x + ((until * 60 - m) / 60) * width]); }
const FULL = POINTS.at(-1)![1];

const between = (value: number, from: 0 | 1, to: 0 | 1) => {
  const i = Math.max(1, POINTS.findIndex((p) => p[from] >= value)), a = POINTS[i - 1], b = POINTS[i];
  return a[to] + ((value - a[from]) / (b[from] - a[from])) * (b[to] - a[to]);
};
const clamp = (x: number, low: number, high: number) => Math.min(high, Math.max(low, x));

/** minute of the day, counted from the drawn beginning, to 0..1 and back */
export const xOf = (minute: number) => between(clamp(minute, DAY_START, DAY_START + 1440), 0, 1) / FULL;
export const minuteAt = (x: number) => between(clamp(x, 0, 1) * FULL, 1, 0);
