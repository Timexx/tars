// The light through the day: how bright and how warm. "The light curve" in docs/architecture.md describes it,
// custom_components/tars/layers/curve.py calculates the same, tests/shared/curve.json holds both to it.
import { PHASES, type Curve, type DayPlan, type Glow, type Phase } from "./model";

export type Mode = "normal" | "holiday" | "guests" | "party" | "away";
const GLIDE: Record<Exclude<Phase, "waking">, number> = { early: 15, active: 10, day: 45, evening: 60, winddown: 30, night: 15 };
/** minutes before sunset in which the light of the day turns into that of the evening */
export const DUSK = 60;

/** Where the light of a phase is heading. */
function goal(curve: Curve, phase: Phase, mode: Mode): Glow {
  if (mode === "party" && (phase === "winddown" || phase === "night" || phase === "early")) return curve.evening;
  const { level, kelvin } = curve[phase];
  if (mode === "guests" && phase === "active") return { level: Math.min(level, 60), kelvin };
  if (mode === "guests" && phase === "night") return { level: Math.max(level, 10), kelvin };
  return { level, kelvin };
}

/** The light at a minute of the day (03:00 to 03:00, so 180 to 1619). Nothing while everybody is away.
 *  `sunset`: the minute by which the light is that of the evening, also if the evening begins later. */
export function lightAt(plan: DayPlan, skip: Phase[], curve: Curve, minute: number, mode: Mode = "normal", sunset?: number): Glow | undefined {
  if (mode === "away") return undefined;
  const used = PHASES.filter((p) => !skip.includes(p));
  let i = used.findLastIndex((p) => minute >= plan[p]);
  const before = i < 0; // still the last phase of the day before
  if (before) i = used.length - 1;
  const phase = used[i], start = plan[phase] - (before ? 1440 : 0), next = (i + 1) % used.length;
  const length = plan[used[next]] + (next === 0 && !before ? 1440 : 0) - start;
  const from = goal(curve, used[(i + used.length - 1) % used.length], mode), to = goal(curve, phase, mode);
  const glide = phase === "waking" ? Math.min(45, length) : Math.min(GLIDE[phase], length / 2), k = glide > 0 ? Math.min(1, (minute - start) / glide) : 1;
  let level = from.level + (to.level - from.level) * k, mired = 1e6 / from.kelvin + (1e6 / to.kelvin - 1e6 / from.kelvin) * k;
  if (sunset !== undefined && !before && PHASES.indexOf(phase) < PHASES.indexOf("winddown")) {
    // never brighter or whiter than the evening, and never the other way round
    const dark = Math.min(1, Math.max(0, (minute - sunset + DUSK) / DUSK)), cosy = goal(curve, "evening", mode);
    level += (Math.min(level, cosy.level) - level) * dark;
    mired += (Math.max(mired, 1e6 / cosy.kelvin) - mired) * dark;
  }
  return { level: Math.floor(level + 0.5), kelvin: Math.floor(1e5 / mired + 0.5) * 10 };
}
