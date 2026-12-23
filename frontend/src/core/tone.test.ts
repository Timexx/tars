import { describe, expect, it } from "vitest";
import { FIRST, TONES, alike, cssOf, isBright, isWhite, rgbOf, toneCss, use, type Place, type Tone } from "./tone";

let seed = 5;
const rnd = (n: number) => (seed = (seed * 48271) % 2147483647) % n;
const any = (): Tone => (rnd(2) ? { k: 1500 + rnd(8000) } : { h: rnd(361), s: rnd(101) });
const plain = ({ used: _, ...tone }: Place) => tone;

describe("colours nobody can tell apart", () => {
  it("judges whites by how they look, not by the number of kelvin", () => {
    expect([alike({ k: 2200 }, { k: 2250 }), alike({ k: 6000 }, { k: 6500 }), alike({ k: 2200 }, { k: 2400 }), alike({ k: 2700 }, { k: 3000 })]).toEqual([true, true, false, false]);
  });
  it("goes around the colour circle", () => {
    expect([alike({ h: 355, s: 80 }, { h: 4, s: 80 }), alike({ h: 0, s: 80 }, { h: 360, s: 80 }), alike({ h: 100, s: 80 }, { h: 110, s: 94 }), alike({ h: 100, s: 80 }, { h: 111, s: 80 }), alike({ h: 100, s: 80 }, { h: 100, s: 65 })]).toEqual([true, true, true, false, false]);
  });
  // alike() compares the hue even where there is too little colour to see it
  it("takes two colours without any colour in them for the same", () => {
    expect(rgbOf({ h: 0, s: 0 })).toEqual(rgbOf({ h: 180, s: 0 }));
    expect(alike({ h: 0, s: 0 }, { h: 180, s: 0 })).toBe(true);
  });
  it("never takes a white for a colour, and works both ways", () => {
    expect(alike({ k: 2700 }, { h: 30, s: 60 })).toBe(false);
    for (let i = 0; i < 2000; i++) {
      const a = any(), b = any();
      expect(alike(a, b)).toBe(alike(b, a));
      expect(alike(a, a)).toBe(true);
      expect(isWhite(a)).toBe("k" in a);
    }
  });
});

describe("how a colour looks", () => {
  it("gets the primaries right", () => {
    expect([rgbOf({ h: 0, s: 100 }), rgbOf({ h: 120, s: 100 }), rgbOf({ h: 240, s: 100 }), rgbOf({ h: 360, s: 100 }), rgbOf({ h: 77, s: 0 })]).toEqual([[255, 0, 0], [0, 255, 0], [0, 0, 255], [255, 0, 0], [255, 255, 255]]);
  });
  it("goes from orange over white to blue", () => {
    const warm = rgbOf({ k: 2000 }), day = rgbOf({ k: 6600 }), cold = rgbOf({ k: 10000 });
    expect(warm[0]).toBe(255);
    expect(warm[2]).toBeLessThan(40);
    expect(day).toEqual([255, 255, 255]);
    expect([cold[0] < 255, cold[2]]).toEqual([true, 255]);
  });
  it("stays within bounds far outside of what lamps do", () => {
    expect(rgbOf({ k: 0 })).toEqual(rgbOf({ k: 1000 }));
    expect(rgbOf({ k: 1e6 })).toEqual(rgbOf({ k: 12000 }));
    expect(rgbOf({ k: 1900 })[2]).toBe(0);
    for (let k = 500; k <= 20000; k += 50) for (const c of rgbOf({ k })) expect(Number.isInteger(c) && c >= 0 && c <= 255).toBe(true);
    for (let h = 0; h <= 360; h += 3) for (const s of [0, 50, 100]) for (const c of rgbOf({ h, s })) expect(Number.isInteger(c) && c >= 0 && c <= 255).toBe(true);
  });
  it("writes it as CSS and knows where dark writing is needed", () => {
    expect([cssOf([1, 2, 3]), toneCss({ h: 0, s: 100 })]).toEqual(["rgb(1 2 3)", "rgb(255 0 0)"]);
    expect([isBright([255, 255, 255]), isBright([0, 0, 0]), isBright(rgbOf({ h: 60, s: 100 })), isBright(rgbOf({ h: 240, s: 100 }))]).toEqual([true, false, true, false]);
  });
});

describe("the colours a room used last", () => {
  it("fills up to eight places, in the order they came", () => {
    let row: Place[] = [];
    const tones: Tone[] = [0, 45, 90, 135, 180, 225, 270, 315].map((h) => ({ h, s: 80 }));
    for (const t of tones) row = use(row, t);
    expect(row.map(plain)).toEqual(tones);
    expect(row.map((p) => p.used)).toEqual([1, 2, 3, 4, 5, 6, 7, 8]);
  });
  it("leaves a known colour in its place and takes its new value", () => {
    const row = use(FIRST, { k: 2720 });
    expect(row).toHaveLength(FIRST.length);
    expect(row[1]).toEqual({ k: 2720, used: 1 });
    expect(row.filter((_, i) => i !== 1)).toEqual(FIRST.filter((_, i) => i !== 1));
  });
  it("replaces the one unused the longest, where it is", () => {
    let row: Place[] = [];
    for (let i = 0; i < TONES; i++) row = use(row, { h: i * 45, s: 80 });
    row = use(row, { h: 0, s: 80 }); // the first one again, now the second is the oldest
    const next = use(row, { k: 2700 });
    expect(next.map(plain)).toEqual(row.map((p, i) => (i === 1 ? { k: 2700 } : plain(p))));
    expect(next[1].used).toBe(10);
  });
  it("changes nothing that it was given", () => {
    const row: Place[] = FIRST.map((t) => Object.freeze({ ...t }));
    expect(use(Object.freeze(row) as Place[], { h: 250, s: 50 })).toHaveLength(FIRST.length + 1);
    expect(row).toEqual(FIRST);
  });
  it("keeps its promises whatever is used", () => {
    let row: Place[] = FIRST.map((t) => ({ ...t }));
    for (let i = 0; i < 3000; i++) {
      const tone = any(), before = row;
      row = use(row, tone);
      const changed = row.flatMap((p, at) => (p === before[at] ? [] : [at]));
      expect(row.length).toBeLessThanOrEqual(TONES);
      expect(changed).toHaveLength(1);
      expect(plain(row[changed[0]])).toEqual(tone);
      expect(row[changed[0]].used).toBeGreaterThan(Math.max(0, ...before.map((p) => p.used ?? 0)));
      if (before.length === TONES && !before.some((p) => alike(p, tone))) expect(before[changed[0]].used ?? 0).toBe(Math.min(...before.map((p) => p.used ?? 0)));
    }
    expect(row).toHaveLength(TONES);
  });
});
