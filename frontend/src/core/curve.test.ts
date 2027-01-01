import { describe, expect, it } from "vitest";
import shared from "../../../tests/shared/curve.json";
import { lightAt, type Mode } from "./curve";
import { CURVE, PHASES, limits, movePhase, type DayPlan, type Phase } from "./model";

const plan: DayPlan = { early: 330, waking: 390, active: 420, day: 510, evening: 1080, winddown: 1290, night: 1380 };
const at = (minute: number, mode: Mode = "normal", skip: Phase[] = []) => { const g = lightAt(plan, skip, CURVE, minute, mode); return g && [g.level, g.kelvin]; };

describe("the light through the day", () => {
  it("reaches the goal of each phase", () => {
    expect([345, 420, 430, 555, 1140, 1320, 1395].map((m) => at(m))).toEqual([[15, 2000], [60, 2200], [100, 3000], [100, 3500], [70, 2700], [35, 2200], [5, 2000]]);
  });
  it("glides, worked out by hand", () => {
    expect(at(405)).toEqual([38, 2100]); // waking, half way: 15 to 60 %, 500 to 454.5 mired
    expect(at(1110)).toEqual([85, 3050]); // evening, half way: 100 to 70 %, 285.7 to 370.4 mired
  });
  it("follows the mode", () => {
    expect(at(480, "guests")).toEqual([60, 3000]);
    expect(at(1500, "guests")).toEqual([10, 2000]);
    expect([1320, 1500, 200, 380].map((m) => at(m, "party"))).toEqual(Array(4).fill([70, 2700]));
    expect(at(1200, "away")).toBeUndefined();
  });
  it("lets the light of the time before go on where one is left out", () => {
    expect(at(480, "normal", ["active"])).toEqual([60, 2200]);
    expect(at(1500, "normal", ["night"])).toEqual([35, 2200]);
  });
  it("never jumps and never leaves its limits, whatever the plan", () => {
    let seed = 11; const rnd = (n: number) => (seed = (seed * 48271) % 2147483647) % n;
    for (let i = 0; i < 300; i++) {
      let p = plan; for (let k = 0; k < 4; k++) { const phase = PHASES[rnd(7)], [low, high] = limits(phase); p = movePhase(p, { phase, to: low + rnd(high - low) }); }
      const skip = PHASES.filter(() => rnd(5) === 0).slice(0, 5); let last = lightAt(p, skip, CURVE, 1619)!;
      for (let m = 180; m < 1620; m++) {
        const g = lightAt(p, skip, CURVE, m)!;
        expect(g.level >= 5 && g.level <= 100 && g.kelvin >= 2000 && g.kelvin <= 3500).toBe(true);
        expect(Math.abs(g.level - last.level)).toBeLessThanOrEqual(16); // the shortest glide takes 7.5 minutes
        last = g;
      }
    }
  });
  it("is cosy by sunset, and glides there in the hour before", () => {
    const dark = (minute: number, mode: Mode = "normal", p = plan) => { const g = lightAt(p, [], CURVE, minute, mode, 990); return g && [g.level, g.kelvin]; };
    expect([929, 930, 990, 1080, 1110, 1289].map((m) => dark(m))).toEqual([[100, 3500], [100, 3500], [70, 2700], [70, 2700], [70, 2700], [70, 2700]]);
    expect(dark(960)).toEqual([85, 3050]); // half way, as in the evening
    expect([345, 420, 1320, 1395, 185].map((m) => dark(m))).toEqual([345, 420, 1320, 1395, 185].map((m) => at(m))); // the rest of the day stays as it is
    expect(dark(990, "away")).toBeUndefined();
  });
  it("never gets brighter or whiter by it, whatever the plan", () => {
    for (const sunset of [200, 560, 960, 1090, 1290, 1500]) {
      let last = lightAt(plan, [], CURVE, 180, "normal", sunset)!;
      for (let m = 180; m < 1620; m++) {
        const g = lightAt(plan, [], CURVE, m, "normal", sunset)!, usual = lightAt(plan, [], CURVE, m)!;
        expect(g.level <= usual.level && g.kelvin <= usual.kelvin && Math.abs(g.level - last.level) <= 11).toBe(true);
        last = g;
      }
    }
  });
  it("is what tests/shared/curve.json says", () => {
    for (const c of shared.cases) expect(lightAt(c.plan as DayPlan, c.skip as Phase[], shared.curve, c.minute, c.mode as Mode, (c as { sunset?: number }).sunset) ?? null).toEqual(c.light);
  });
});
