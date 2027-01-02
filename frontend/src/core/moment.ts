// Light moments: from what somebody has set up to what each lamp does when. docs/moments.md describes it,
// custom_components/tars/features/moments.py calculates the same, tests/shared/moments.json holds both to it.
import type { Glow, Goal, Moment, Phase, Step } from "./model";
import { rgbOf, type Rgb } from "./tone";

/** What a lamp looks like. No colour: nobody said anything about it. */
export interface Shine { on: boolean; level: number; kelvin?: number; rgb?: Rgb }
/** What one lamp does, and when. Without a level it only goes on. `stay`: only if somebody is still there by then. */
export interface Cue { lamp: string; at: number; len: number; on: boolean; level?: number; kelvin?: number; rgb?: Rgb; stay?: true }

/** Everything that begins within this time begins together on the way back, and each fade takes that long. */
const SPREAD = 1000, FADE = 1500;
const round = (x: number) => Math.floor(x + 0.5), within = (x: number, low: number, high: number) => Math.min(high, Math.max(low, x));
export const isOff = (g: Goal): g is { off: true } => "off" in g;
export const byDay = (g: Goal): g is { day: number; kelvin?: number; rgb?: Rgb } => "day" in g;

/** The goal of a lamp at this time of the day. */
export const goalOf = (m: Moment, lamp: string, phase?: Phase): Goal => (phase && m.looks[phase]?.[lamp]) || m.looks.all[lamp] || { day: 100 };

/** What a goal means in this light. */
export function shineOf(g: Goal, light: Glow): Omit<Cue, "lamp" | "at" | "len"> {
  if (isOff(g)) return { on: false };
  const colour = g.rgb ? { rgb: g.rgb } : g.kelvin ? { kelvin: g.kelvin } : byDay(g) ? { kelvin: light.kelvin } : {};
  return { on: true, level: byDay(g) ? within(round((light.level * g.day) / 100), 1, 100) : g.bri, ...colour };
}

/** The way back: whoever came last goes first. */
export function wayBack(on: Step[]): Step[] {
  const starts = new Map<string, number>();
  for (const s of on) starts.set(s.track, Math.min(starts.get(s.track) ?? Infinity, s.at));
  const first = Math.min(...starts.values()), last = Math.max(...starts.values()), spread = Math.min(SPREAD, last - first);
  return [...starts].map(([track, at]) => ({ id: `back_${track}`, track, at: last === first ? 0 : round(((last - at) / (last - first)) * spread), len: FADE, to: "off" as const })).sort((a, b) => a.at - b.at);
}
export const stepsOf = (m: Moment, on: boolean): Step[] => (on ? m.on : m.off ?? wayBack(m.on));

/** What every lamp does, in the order in which it begins. */
export function resolve(m: Moment, on: boolean, phase: Phase | undefined, light: Glow): Cue[] {
  const cues: Cue[] = [];
  for (const step of stepsOf(m, on)) for (const lamp of m.tracks.find((t) => t.id === step.track)?.lamps ?? []) {
    cues.push({ lamp, at: step.at, len: step.len, ...(step.to === "off" ? { on: false } : shineOf(step.to === "look" ? goalOf(m, lamp, phase) : step.to, light)), ...(step.stay ? { stay: true } : {}) });
  }
  return cues.sort((a, b) => a.at - b.at);
}
export const lengthOf = (list: { at: number; len: number }[]) => Math.max(0, ...list.map((c) => c.at + c.len));

const rgb = (s: { kelvin?: number; rgb?: Rgb }): Rgb => s.rgb ?? rgbOf({ k: s.kelvin! });
/** Part of the way from one look to the next, from 0 to 1. Brightness goes evenly, warmth evenly in mired, colours evenly in their parts. */
export function between(a: Shine, c: Omit<Cue, "lamp" | "at" | "len">, share: number): Shine {
  const from = a.on ? a.level : 0, to = c.on ? c.level ?? (a.on ? a.level : 100) : 0, level = from + (to - from) * share;
  const was = a.kelvin || a.rgb ? { ...(a.rgb ? { rgb: a.rgb } : { kelvin: a.kelvin }) } : {}, now = c.kelvin || c.rgb ? { ...(c.rgb ? { rgb: c.rgb } : { kelvin: c.kelvin }) } : {};
  const lit = c.on || (a.on && share < 1);
  let colour: { kelvin?: number; rgb?: Rgb } = now;
  if (!c.on || !(c.kelvin || c.rgb)) colour = was; // going out, it keeps its colour
  else if (a.on && (a.kelvin || a.rgb) && share < 1) {
    if (a.kelvin && c.kelvin) colour = { kelvin: round(1e5 / (1e6 / a.kelvin + (1e6 / c.kelvin - 1e6 / a.kelvin) * share)) * 10 };
    else { const x = rgb(a), y = rgb(c); colour = { rgb: x.map((v, i) => round(v + (y[i] - v) * share)) as Rgb }; }
  }
  return { on: lit, level: lit ? round(level * 100) / 100 : 0, ...colour };
}
const DARK: Shine = { on: false, level: 0 };
/** How a lamp looks at a point in time. `before`: how it was when the moment began. */
export function value(cues: Cue[], lamp: string, t: number, before: Shine = DARK): Shine {
  let now = before;
  const mine = cues.filter((c) => c.lamp === lamp && c.at <= t);
  mine.forEach((c, i) => {
    // the next one goes on from wherever this one is by then
    const end = i + 1 < mine.length ? mine[i + 1].at : t;
    now = between(now, c, c.len ? within((end - c.at) / c.len, 0, 1) : 1);
  });
  return now;
}
