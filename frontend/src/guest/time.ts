// Times in the pages for guests. Everything is the wall clock of the home, as the server writes it: the phone may be set
// to any time zone, so `Date` is never asked what time it is there.
import type { Kind, Wake } from "./types";
import type { Lang } from "./words";

const DAY = 24 * 60;
const two = (n: number) => String(n).padStart(2, "0");

/** "23:05" out of "2026-03-01T23:05:00+01:00" */
export const clockOf = (iso: string) => iso.slice(11, 16);
export const dateOf = (iso: string) => iso.slice(0, 10);
const minutes = (clock: string) => Number(clock.slice(0, 2)) * 60 + Number(clock.slice(3, 5));
const of = (m: number) => { const d = ((m % DAY) + DAY) % DAY; return `${two(Math.floor(d / 60))}:${two(d % 60)}`; };
/** Over midnight in both directions. */
export const shift = (clock: string, by: number) => of(minutes(clock) + by);
/** One step of a stepper: to the next full step, not just further by one. 22:40 and 15 minutes more is 22:45. */
export function step(clock: string, size: number, direction: 1 | -1): string {
  const now = minutes(clock), k = direction > 0 ? Math.floor(now / size) + 1 : Math.ceil(now / size) - 1;
  return of(k * size);
}
/** In `by` minutes, at the next full five. */
export const from = (iso: string, by: number) => of(Math.ceil((minutes(clockOf(iso)) + by) / 5) * 5);

/** "8:30", without a leading zero. */
export const short = (clock: string) => clock.replace(/^0/, "");
/** In a sentence: German says "8:30 Uhr". */
export const spoken = (clock: string, lang: Lang) => (lang === "de" ? `${short(clock)} Uhr` : short(clock));

/** "Sunday", of the date as it is written. UTC on both sides, so no time zone can move it. */
export function weekday(iso: string, lang: Lang): string {
  const [y, m, d] = dateOf(iso).split("-").map(Number);
  return new Intl.DateTimeFormat(lang === "de" ? "de-DE" : "en-GB", { weekday: "long", timeZone: "UTC" }).format(Date.UTC(y, m - 1, d));
}
export const lastDay = (stay: { now: string; until: string }) => dateOf(stay.until) <= dateOf(stay.now);

/** How one says hello at this time. In the night it is "good night" as soon as the light is off. */
export function greeting(iso: string, lit: boolean): "morning" | "day" | "evening" | "night" {
  const hour = Number(clockOf(iso).slice(0, 2));
  if (hour >= 22 || hour < 5) return lit ? "evening" : "night";
  return hour < 11 ? "morning" : hour < 18 ? "day" : "evening";
}

/** When the light begins, is brightest and goes off, for an alarm. */
export function course(wake: Pick<Wake, "at" | "lead" | "lasts">, kind: Kind): { first: string; brightest: string; off: string } {
  const first = kind === "bright" ? shift(wake.at, -wake.lead) : wake.at;
  return { first, brightest: shift(first, wake.lead), off: shift(first, wake.lasts[kind]) };
}
