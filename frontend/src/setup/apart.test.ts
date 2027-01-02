import { describe, expect, it } from "vitest";
import { inventory } from "../../preview/homes";
import { suggest } from "../core/model";
import { AFTER, LUX, differ, nearest, rises, stepped, wakes } from "./apart";

const home = () => suggest(inventory("house", "en"), "en");

describe("a room of its own", () => {
  it("is only written down as long as something is different", () => {
    const s = home();
    differ(s, "kitchen", (e) => (e.after = 30));
    expect(s.options.motion.each).toEqual({ kitchen: { after: 30 } });
    differ(s, "kitchen", (e) => { delete e.after; });
    expect(s.options.motion.each).toEqual({});
  });
  it("is never bright enough below the point at which it is dark", () => {
    const s = home();
    differ(s, "kitchen", (e) => { e.bright = 450; e.lux = 250; });
    expect(s.options.motion.each.kitchen).toEqual({ bright: 450, lux: 250 });
    differ(s, "kitchen", (e) => (e.lux = 1000));
    expect(s.options.motion.each.kitchen.bright).toBeGreaterThan(1000);
    differ(s, "hallway", (e) => (e.bright = 30));
    expect(s.options.motion.each.hallway.bright).toBeGreaterThan(40);
  });
  it("goes from any value to the next step", () => {
    expect([stepped(AFTER, 30, 1), stepped(AFTER, 37, 1), stepped(AFTER, 37, -1), stepped(AFTER, 5, -1)]).toEqual([45, 45, 30, 5]);
    expect([LUX[nearest(LUX, 55)], LUX[nearest(LUX, 9999)]]).toEqual([55, 5000]);
  });
});

describe("a lamp that wakes", () => {
  it("is only written down as long as it is different", () => {
    const s = home(), lamp = s.options.wake.lamps[0];
    wakes(s, lamp, (e) => (e.after = 5));
    wakes(s, lamp, (e) => (e.most = 12));
    expect(s.options.wake.each).toEqual({ [lamp]: { after: 5, most: 12 } });
    wakes(s, lamp, (e) => { e.after = 0; e.most = 100; });
    expect(s.options.wake.each).toBeUndefined();
  });
  // the same numbers as in tests/tars/test_feature_wake.py
  it("gets brighter as the server does it", () => {
    expect([0, 5, 10, 20].map((m) => rises(m, 60))).toEqual([1, 5, 16, 60]);
    expect([4, 5, 20].map((m) => rises(m, 60, { after: 5, most: 50 }))).toEqual([0, 1, 50]);
    // with less time, a lamp that comes late still comes, in the last minute
    expect([8, 9, 10].map((m) => rises(m, 60, { after: 15 }, 10))).toEqual([0, 1, 60]);
  });
});
