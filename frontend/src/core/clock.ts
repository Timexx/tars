// Every time on the page is the one on the clock at home, also for somebody who looks at it from another part of the
// world: the light goes off at 23:00 there, whatever the phone in the hand says.
import type { Lang } from "./model";

let zone: string | undefined;
/** The time zone of the home, as Home Assistant calls it. One this browser does not know leaves its own. */
export const liveIn = (name?: string) => {
  try { new Intl.DateTimeFormat("en", { timeZone: name }); zone = name; } catch { zone = undefined; }
};
/** how numbers, days and times are written in this language */
export const place = (lang: Lang) => (lang === "de" ? "de-DE" : "en-GB");
type When = Date | string | number;

/** "06:30" */
export const hm = (at: When, lang: Lang) => new Date(at).toLocaleTimeString(place(lang), { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: zone });
export const dated = (at: When, lang: Lang, how: Intl.DateTimeFormatOptions) => new Date(at).toLocaleDateString(place(lang), { ...how, timeZone: zone });
/** hour and minute as numbers */
export const hourOf = (at: When): [number, number] => { const [h, m] = hm(at, "en").split(":").map(Number); return [h, m]; };
/** Counts the days, so that two of them can be compared. */
export const dayOf = (at: When) => {
  const part = Object.fromEntries(new Intl.DateTimeFormat("en-GB", { year: "numeric", month: "numeric", day: "numeric", timeZone: zone }).formatToParts(new Date(at)).map((p) => [p.type, Number(p.value)]));
  return Date.UTC(part.year, part.month - 1, part.day) / 86400_000;
};

const DAY = 86400_000;
/** What the clock at home shows at this instant, written as if that were UTC. */
const wall = (at: number) => {
  const part = Object.fromEntries(new Intl.DateTimeFormat("en-GB", { year: "numeric", month: "numeric", day: "numeric", hour: "numeric", minute: "numeric", second: "numeric", hourCycle: "h23", timeZone: zone }).formatToParts(new Date(at)).map((p) => [p.type, Number(p.value)]));
  return Date.UTC(part.year, part.month - 1, part.day, part.hour, part.minute, part.second);
};
/** The other way round: the instant at which the clock at home shows this day (as `dayOf` counts them) and minute. A time
 *  that the change of the clocks leaves out is taken an hour later. */
export const instantOf = (day: number, minute = 0): number => {
  const shown = day * DAY + minute * 60_000, guess = shown - (wall(shown) - shown);
  return shown - (wall(guess) - guess);
};
/** The date of a day as `dayOf` counts them. `weekday`: 0 is Monday. */
export const calendarOf = (day: number) => {
  const d = new Date(day * DAY);
  return { year: d.getUTCFullYear(), month: d.getUTCMonth(), date: d.getUTCDate(), weekday: (d.getUTCDay() + 6) % 7 };
};
/** A day in words, the same for everybody wherever they are. */
export const dayWords = (day: number, lang: Lang, how: Intl.DateTimeFormatOptions) => new Date(day * DAY).toLocaleDateString(place(lang), { ...how, timeZone: "UTC" });
