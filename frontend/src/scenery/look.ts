// From the home to its picture: which rooms are lit and how, and where the sun or the moon stands.
import { hourOf } from "../core/clock";
import { lampsOf, type Home, type HomePicture } from "../core/home";
import { roomNow, type States } from "../core/live";
import type { Phase } from "../core/model";
import type { Look } from "./scenery";
import type { Light, Scene } from "./scenes";

/** Without any light on: the light outside, as the picture shows it. The evening without light is a dark one. */
export const OUTSIDE: Record<Light, [string, string]> = { day: ["#58789f", "#4b8791"], dusk: ["#7a4a36", "#553a58"], dark: ["#33406f", "#262f58"] };
const PHASE: Record<Phase, string> = { early: "#c9a1c4", waking: "#ffc58f", active: "#ffdba4", day: "#ffe9c0", evening: "#ffb067", winddown: "#e79a5c", night: "#8f9ae8" };
const HOUR = 3_600_000;

/** Where the sun stands between its rise and its setting, at night the moon, and which times of the day are still to come on
 *  this way. Where nobody knows the sun it rises at half past six. */
export function wayOf(sun: HomePicture["sun"], next: { phase: Phase; at: string }[], now: Date): Scene["way"] {
  const [h, m] = hourOf(now), hour = h + m / 60, up = sun ? sun.up : hour >= 6.5 && hour < 18.5;
  const from = sun ? Date.parse(sun.from) : now.getTime() - ((hour - (up ? 6.5 : 18.5) + 24) % 24) * HOUR, until = sun ? Date.parse(sun.until) : from + 12 * HOUR;
  const at = (t: number) => (t - from) / Math.max(1, until - from);
  return { up, k: Math.min(1, Math.max(0, at(now.getTime()))), marks: next.map((x): [number, string] => [Math.round(at(Date.parse(x.at)) * 1000) / 1000, PHASE[x.phase]]).filter(([k]) => k > 0 && k < 1) };
}
export function lookOf(home: Home, states: States, now: Date): Look | undefined {
  const p = home.picture;
  if (!p) return undefined;
  return {
    picture: p.is, animals: p.animals, sky: p.sky, snow: p.snow, away: !!home.modes.away?.on,
    rooms: home.rooms.filter((r) => lampsOf(home, r.id).length).map((r) => roomNow(home, states, r).colors[0] ?? ""),
    way: wayOf(p.sun, home.day?.next ?? [], now),
  };
}
