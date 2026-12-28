import { describe, expect, it } from "vitest";
import { liveIn } from "../core/clock";
import type { Home } from "../core/home";
import type { States } from "../core/live";
import { NATURE, PICTURES, type Picture } from "../core/model";
import { focusAt, thoughtsAt, type View } from "./light";
import { lookOf, wayOf } from "./look";
import { bulbsFor, roomsOf, viewOf } from "./scenery";
import { boxOf, layersOf, tones, type Light, type Scene } from "./scenes";

const VIEWS: View[] = ["tall", "phone", "wide", "tile"], SKIES: Light[] = ["day", "dusk", "dark"], SHOWN = PICTURES.filter((p) => p !== "none");
const scene = (more: Partial<Scene> = {}): Scene => ({ view: "tall", sky: "dark", snow: false, cold: false, away: false, animals: true, dim: false, bulbs: 8, way: { up: true, k: .4, marks: [[.8, "#fff"]] }, ...more });
const drawn = (p: Picture, more: Partial<Scene> = {}) => layersOf(p, scene(more)).map((l) => (typeof l === "string" ? l : l.svg)).join("\n");
const PENGUIN = 'class="pg"', CARAVAN = 'class="caravan"', ICE = "ice-way", HUT = "data-w=";

describe("the pictures", () => {
  it("draws every one for each device, light and weather, without a hole", () => {
    for (const p of SHOWN) for (const view of VIEWS) for (const sky of SKIES) for (const cold of [false, true]) for (const away of [false, true]) for (const dim of [false, true]) {
      const text = drawn(p, { view, sky, cold, snow: cold, away, dim });
      expect(text.length, `${p} ${view} ${sky}`).toBeGreaterThan(3);
      expect(text, `${p} ${view} ${sky}`).not.toMatch(/NaN|undefined|null|Infinity|\[object/);
      expect(tones(p, sky, dim)).not.toMatch(/undefined|NaN/);
      expect(boxOf(p, view).every(Number.isFinite)).toBe(true);
    }
  });
  it("never stands still, whatever the time of day and without any animal", () => {
    for (const p of SHOWN) for (const view of VIEWS) for (const sky of SKIES) {
      const alive = layersOf(p, scene({ view, sky, animals: false })).some((l) => (typeof l === "string" ? true : l.moves && /class="(cloud|drift|wisp|breath|ar|bk|bulb|gl|tw|rays)\b/.test(l.svg)));
      expect(alive, `${p} ${view} ${sky}`).toBe(true);
    }
  });
  it("has nothing without a picture", () => expect(layersOf("none", scene())).toEqual([]));
  it("uses each name for a gradient only once, also when many pictures are on one page", () => {
    const ids = SHOWN.flatMap((p) => [...drawn(p, { away: true, cold: true }).matchAll(/ id="(c\d[^"]*)"/g)].map((m) => m[1]));
    expect(ids.filter((x, i) => ids.indexOf(x) !== i)).toEqual([]);
  });
  it("brings the penguin where it belongs, with the snow and two days ahead", () => {
    for (const p of ["mountains", "forest", "aurora"] as const) for (const sky of SKIES) { expect(drawn(p, { sky, cold: true })).toContain(PENGUIN); expect(drawn(p, { sky })).not.toContain(PENGUIN); }
    for (const p of SHOWN.filter((x) => !["mountains", "forest", "aurora"].includes(x))) expect(drawn(p, { cold: true, snow: true })).not.toContain(PENGUIN);
  });
  it("lets ice drift by on the sea instead", () => {
    expect(drawn("sea", { cold: true })).toContain(ICE);
    expect(drawn("sea", { cold: true, animals: false })).toContain(ICE);
    expect(drawn("sea")).not.toContain(ICE);
  });
  it("sends the caravan through the snow with blankets", () => {
    const warm = drawn("dunes"), cold = drawn("dunes", { sky: "day", cold: true });
    expect([warm.includes(CARAVAN), warm.includes("#a5483a")]).toEqual([true, false]);
    expect([cold.includes(CARAVAN), cold.includes("#a5483a")]).toEqual([true, true]);
    expect(drawn("dunes", { sky: "day" })).not.toContain(CARAVAN);
  });
  it("has no animal once they are switched off", () => {
    for (const p of [...NATURE, "door"] as const) for (const cold of [false, true]) expect(drawn(p, { animals: false, cold })).not.toMatch(/class="(pg|wolf|owl|whale|caravan|ms-h|cat-t|gulls|cm-h)"|class="fly"/);
  });
  it("shows a hut in the forest always, elsewhere in nature only while everybody is away", () => {
    for (const p of NATURE) { expect(drawn(p, { away: true })).toContain(HUT); expect(drawn(p).includes(HUT)).toBe(p === "forest"); }
  });
  it("is darker in the evening without any light at home", () => {
    for (const p of NATURE) expect(tones(p, "dusk", true)).not.toBe(tones(p, "dusk"));
    for (const p of ["door", "arc"] as const) expect(drawn(p, { sky: "dusk", dim: true }).replace(/c\d+-/g, "")).not.toBe(drawn(p, { sky: "dusk" }).replace(/c\d+-/g, ""));
    for (const sky of ["day", "dark"] as const) expect(tones("sea", sky, true)).toBe(tones("sea", sky));
  });
  it("hangs green leaves around the lights by day only", () => {
    expect(drawn("lights", { sky: "day" })).toContain("leaf-way");
    expect(drawn("lights")).not.toContain("leaf-way");
  });
});

describe("the string of lights", () => {
  it("hangs no bulb where a narrow tablet cuts the picture", () => {
    for (const bulbs of [6, 9, 12]) {
      const at = [...drawn("lights", { view: "tall", bulbs }).matchAll(/<g transform="translate\(([\d.]+) [\d.]+\) scale\([\d.]+\)"><g class="bulb"/g)].map((m) => +m[1]);
      expect(at).toHaveLength(bulbs);
      // of 480 there are 360 left at 1024 x 768, and a bulb is a good 12 wide to each side
      expect(Math.min(...at)).toBeGreaterThan(72); expect(Math.max(...at)).toBeLessThan(408);
    }
  });
  it("has a bulb for every room, and every bulb a room", () => {
    for (const rooms of [1, 2, 5, 6, 9, 12, 13, 31]) {
      const n = bulbsFor(rooms), all = Array.from({ length: n }, (_, b) => roomsOf(b, n, rooms));
      expect(n).toBeGreaterThanOrEqual(6); expect(n).toBeLessThanOrEqual(12);
      expect(all.every((x) => x.length)).toBe(true);
      expect([...new Set(all.flat())].sort((a, b) => a - b)).toEqual(Array.from({ length: rooms }, (_, r) => r));
    }
    expect(roomsOf(0, bulbsFor(0), 0)).toEqual([]);
  });
});

describe("the flow", () => {
  it("moves its attention without a jump and never out of sight", () => {
    for (let s = 30; s < 90; s += .04) { expect(Math.abs(focusAt(s + .04) - focusAt(s))).toBeLessThan(.02); expect(focusAt(s)).toBeGreaterThan(.1); expect(focusAt(s)).toBeLessThan(.9); }
  });
  it("always has something on its mind, and lets go of it", () => {
    let quiet = 0;
    for (let s = 40; s < 100; s += .5) { const list = thoughtsAt(s); if (!list.length) quiet++; for (const t of list) { expect(t.age).toBeGreaterThan(0); expect(t.age).toBeLessThan(6); } }
    expect(quiet).toBeLessThan(30);
  });
});

describe("which part of a picture is shown", () => {
  it("goes by the place it gets", () => { expect([viewOf(435, 800), viewOf(390, 257), viewOf(811, 340), viewOf(1100, 430)]).toEqual(["tall", "phone", "wide", "wide"]); });
});

describe("where the sun stands", () => {
  const at = (h: number, m = 0) => new Date(Date.UTC(2026, 5, 10, h, m));
  it("follows the sun of the home", () => {
    liveIn("UTC");
    const sun = { up: true, from: at(4).toISOString(), until: at(20).toISOString() };
    expect(wayOf(sun, [{ phase: "evening", at: at(18).toISOString() }, { phase: "night", at: at(23).toISOString() }], at(12))).toEqual({ up: true, k: .5, marks: [[.875, "#ffb067"]] });
    expect(wayOf(sun, [], at(3)).k).toBe(0); expect(wayOf(sun, [], at(22)).k).toBe(1);
  });
  it("gets along without one", () => {
    liveIn("UTC");
    expect(wayOf(null, [], at(12, 30))).toEqual({ up: true, k: .5, marks: [] });
    expect(wayOf(null, [], at(0, 30))).toEqual({ up: false, k: .5, marks: [] });
    expect(wayOf(null, [], at(18, 30))).toEqual({ up: false, k: 0, marks: [] });
  });
});

describe("what the picture knows about the home", () => {
  const lamp = (id: string, room: string) => ({ id, name: id, kind: "light", room, light: true, entities: { main: `light.${id}` } }), room = (id: string) => ({ id, name: id, icon: "", groups: [], scenes: [], automatic: false, tones: [] });
  const home = { rooms: [room("a"), room("b"), room("c")], devices: [lamp("one", "a"), lamp("two", "b")], modes: { away: { entity: "switch.away", on: true } }, day: null, picture: { is: "forest", animals: false, sky: "dusk", snow: "soon", sun: null } } as unknown as Home;
  const states = { "light.one": { entity_id: "light.one", state: "on", attributes: { brightness: 200, color_mode: "hs", hs_color: [0, 100], supported_color_modes: ["hs"] }, last_changed: "", last_updated: "" } } as States;
  it("counts the rooms with lamps and the colour of their light", () => {
    expect(lookOf(home, states, new Date())).toMatchObject({ picture: "forest", animals: false, sky: "dusk", snow: "soon", away: true, rooms: ["rgb(255 0 0)", ""] });
  });
  it("is nothing as long as nobody has chosen one", () => {
    expect(lookOf({ ...home, picture: null }, states, new Date())).toBeUndefined();
    expect(lookOf({ ...home, picture: undefined }, states, new Date())).toBeUndefined();
  });
});
