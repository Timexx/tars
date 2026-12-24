// What the editor does with a light moment: pure changes, without a screen.
import { fitting } from "../core/compose";
import { dimmed } from "../core/live";
import type { Device, Goal, Moment, Phase, Step } from "../core/model";
import { byDay, goalOf, isOff } from "../core/moment";
import type { Rgb } from "../core/tone";

export type Kind = "day" | "fixed" | "off";
export type Paint = { kelvin: number } | { rgb: Rgb } | undefined;
type Can = (lamp: string) => Device["can"];

export const kindOf = (g: Goal): Kind => (isOff(g) ? "off" : byDay(g) ? "day" : "fixed");
export const levelOf = (g: Goal) => (isOff(g) ? 0 : byDay(g) ? g.day : g.bri);
export const paintOf = (g: Goal): Paint => (isOff(g) ? undefined : g.rgb ? { rgb: g.rgb } : g.kelvin ? { kelvin: g.kelvin } : undefined);
export const samePaint = (a: Paint, b: Paint) => JSON.stringify(a) === JSON.stringify(b);

const put = (m: Moment, lamp: string, goal: Goal, phase?: Phase) => { (phase ? (m.looks[phase] ??= {}) : m.looks.all)[lamp] = goal; };

/** From one way of saying it to the other, looking the same in this light. */
export function turnTo(g: Goal, kind: Kind, light: { level: number; kelvin: number }): Goal {
  if (kind === "off") return { off: true };
  if (kindOf(g) === kind) return g;
  if (isOff(g)) return kind === "day" ? { day: 100 } : { bri: Math.max(20, light.level), kelvin: light.kelvin };
  if (byDay(g)) { const { day, ...paint } = g; return { bri: Math.min(100, Math.max(1, Math.round((light.level * day) / 100))), ...(paint.kelvin || paint.rgb ? paint : { kelvin: light.kelvin }) }; }
  const { bri, kelvin, ...paint } = g as { bri: number; kelvin?: number; rgb?: Rgb };
  // a white gives way to that of the day, a real colour stays
  return { day: Math.min(200, Math.max(1, Math.round((bri / light.level) * 100))), ...paint };
}
export function setKind(m: Moment, lamps: string[], kind: Kind, light: { level: number; kelvin: number }, can: Can, phase?: Phase) {
  for (const l of lamps) put(m, l, fitting(turnTo(goalOf(m, l, phase), kind, light), can(l)), phase);
}
/** Several lamps together: whoever was brighter than the others stays brighter. */
export function setLevel(m: Moment, lamps: string[], to: number, phase?: Phase) {
  const live = lamps.filter((l) => !isOff(goalOf(m, l, phase))), next = dimmed(live.map((l) => levelOf(goalOf(m, l, phase))), to);
  live.forEach((l, i) => { const g = goalOf(m, l, phase); put(m, l, (byDay(g) ? { ...g, day: next[i] } : { ...g, bri: next[i] }) as Goal, phase); });
}
export function setPaint(m: Moment, lamps: string[], paint: Paint, can: Can, phase?: Phase) {
  for (const l of lamps) {
    const g = goalOf(m, l, phase);
    if (isOff(g)) continue;
    put(m, l, fitting({ ...(byDay(g) ? { day: g.day } : { bri: g.bri }), ...paint } as Goal, can(l)), phase);
  }
}
export function asAlways(m: Moment, lamps: string[], phase: Phase) {
  const look = m.looks[phase];
  if (!look) return;
  for (const l of lamps) delete look[l];
  if (!Object.keys(look).length) delete m.looks[phase];
}
export const differs = (m: Moment, phase: Phase, lamps?: string[]) => Object.keys(m.looks[phase] ?? {}).some((l) => !lamps || lamps.includes(l));

export const nextId = (steps: Step[], letter: string) => { for (let i = 1; ; i++) if (!steps.some((s) => s.id === `${letter}${i}`)) return `${letter}${i}`; };
/** One more step for the same lamps, after the last one: they go off. That is what most people want next. */
export function andThen(steps: Step[], track: string): Step {
  const mine = steps.filter((s) => s.track === track), end = Math.max(0, ...mine.map((s) => s.at + s.len));
  return { id: nextId(steps, "s"), track, at: end + (end > 60_000 ? 60_000 : 1000), len: end > 60_000 ? 60_000 : 2000, to: mine.at(-1)?.to === "off" ? "look" : "off" };
}
/** The same, but in less time: for trying out what takes twenty minutes. */
export function faster(m: Moment, by: number): Moment {
  if (by <= 1) return m;
  const quick = (list: Step[]) => list.map((s) => ({ ...s, at: Math.round(s.at / by), len: Math.round(s.len / by) }));
  return { ...m, on: quick(m.on), ...(m.off ? { off: quick(m.off) } : {}) };
}
/** A tenth of a second counts for short ones, a minute for long ones. */
export const nudge = (value: number, d: number) => { const by = value + Math.min(0, d) >= 600_000 ? 60_000 : value + Math.min(0, d) >= 60_000 ? 30_000 : value + Math.min(0, d) >= 10_000 ? 1000 : value + Math.min(0, d) >= 2000 ? 500 : 100; return Math.max(0, Math.round((value + d * by) / by) * by); };
