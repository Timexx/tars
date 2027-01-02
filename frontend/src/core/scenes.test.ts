import { describe, expect, it } from "vitest";
import type { HomeScene } from "./home";
import type { Ent, States } from "./live";
import { shades } from "./tone";
import { kept, orderOf, playable, put, same, slot, step, usedLast, where, type Order } from "./scenes";

const o: Order = { top: ["a", "b", "c"], more: ["d", "e"] };
const all = (x: Order) => [...x.top, ...x.more].sort().join("");

describe("sorting scenes", () => {
  it("reads the order the server tells", () => {
    const scenes: HomeScene[] = [{ id: "a", name: "A" }, { id: "b", name: "B" }, { id: "c", name: "C", more: true }];
    expect(orderOf(scenes)).toEqual({ top: ["a", "b"], more: ["c"] });
  });
  it("puts one somewhere else, and loses none", () => {
    expect(put(o, "a", "top", 2)).toEqual({ top: ["b", "c", "a"], more: ["d", "e"] });
    expect(put(o, "a", "more", 1)).toEqual({ top: ["b", "c"], more: ["d", "a", "e"] });
    expect(put(o, "e", "top", 99)).toEqual({ top: ["a", "b", "c", "e"], more: ["d"] });
    expect(put(o, "x", "top", 0)).toBe(o);
    for (const id of "abcde") for (const part of ["top", "more"] as const) for (let at = -1; at < 7; at++) expect(all(put(o, id, part, at))).toBe("abcde");
  });
  it("goes one step with the arrow keys", () => {
    expect(step(o, "b", "ArrowLeft").top).toEqual(["b", "a", "c"]);
    expect(step(o, "b", "ArrowRight").top).toEqual(["a", "c", "b"]);
    expect(step(o, "b", "ArrowDown")).toEqual({ top: ["a", "c"], more: ["b", "d", "e"] });
    expect(step(o, "e", "ArrowUp")).toEqual({ top: ["a", "b", "c", "e"], more: ["d"] });
    for (const [id, key] of [["a", "ArrowLeft"], ["c", "ArrowRight"], ["a", "ArrowUp"], ["d", "ArrowDown"], ["x", "ArrowDown"], ["a", "Enter"]]) expect(step(o, id, key)).toBe(o);
  });
  it("keeps what came in the meantime, and lets go of what is gone", () => {
    expect(kept({ top: ["c", "a", "b"], more: ["d", "e"] }, { top: ["a", "b", "new"], more: ["first", "d"] })).toEqual({ top: ["a", "b", "new"], more: ["d", "first"] });
  });
  it("finds the place under the hand", () => {
    const g = { columns: 2, width: 100, height: 60, count: 5 };
    expect([slot(10, 10, g), slot(110, 10, g), slot(10, 70, g), slot(150, 500, g), slot(-20, -5, g), slot(999, 0, g)]).toEqual([0, 1, 2, 5, 0, 1]);
    expect(slot(10, 10, { ...g, count: 0 })).toBe(0);
  });
  it("compares", () => expect([same(o, { top: ["a", "b", "c"], more: ["d", "e"] }), same(o, put(o, "a", "top", 1)), where(o, "e")]).toEqual([true, false, { part: "more", at: 1 }]));
});

describe("the colours of a scene", () => {
  it("are as bright as the light, and say which writing can be read on them", () => {
    const bright = shades([{ k: 4000, l: 100 }]), dim = shades([{ k: 2200, l: 4 }, { h: 240, s: 100, l: 10 }]);
    expect([bright.dark, dim.dark]).toEqual([false, true]);
    expect(bright.css[0]).toMatch(/^rgb\(25\d /);
    expect(shades([]).css).toEqual([]);
  });
});

describe("scenes of one name", () => {
  const ent = (id: string, state: string): Ent => ({ entity_id: id, state, attributes: {}, last_changed: "", last_updated: "" });
  const states = (...list: Ent[]): States => Object.fromEntries(list.map((e) => [e.entity_id, e]));
  const read: HomeScene = { id: "scene.read", name: "Read", twins: ["scene.read_2"] };
  it("plays the one that was used last", () => {
    expect(usedLast(read, states(ent("scene.read", "2027-01-01T10:00:00Z"), ent("scene.read_2", "2027-01-02T10:00:00Z")))).toBe("scene.read_2");
    expect(usedLast(read, states(ent("scene.read", "unknown"), ent("scene.read_2", "unknown")))).toBe("scene.read");
    expect(usedLast(read, states(ent("scene.read", "unavailable"), ent("scene.read_2", "unknown")))).toBe("scene.read_2");
  });
  it("is there as long as one of them is", () => {
    expect(playable(read, states(ent("scene.read", "unavailable"), ent("scene.read_2", "unknown")))).toBe(true);
    expect(playable(read, states(ent("scene.read", "unavailable")))).toBe(false);
  });
});
