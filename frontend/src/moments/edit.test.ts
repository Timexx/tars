import { describe, expect, it } from "vitest";
import type { Goal, Moment } from "../core/model";
import { lengthOf } from "../core/moment";
import { say } from "../core/texts";
import { andThen, asAlways, differs, faster, kindOf, nudge, setKind, setLevel, setPaint, turnTo } from "./edit";
import { aimAt, gridOf, spanOf, ticksOf, told, type RowBox } from "./line";

const light = { level: 60, kelvin: 2700 }, can = (l: string) => ({ a: "color", b: "temp", c: "dim" })[l] as "color" | "temp" | "dim" | undefined;
const m = (all: Record<string, Goal> = {}): Moment => ({ id: "m", name: "M", icon: "film", room: "r", plays: "button", tracks: [{ id: "t", name: "T", lamps: ["a", "b", "c", "d"] }], on: [{ id: "s1", track: "t", at: 0, len: 1000, to: "look" }], looks: { all } });

describe("changing a light moment", () => {
  it("looks the same when it no longer goes with the day, and back", () => {
    expect(turnTo({ day: 50 }, "fixed", light)).toEqual({ bri: 30, kelvin: 2700 });
    expect(turnTo({ bri: 30, kelvin: 2700 }, "day", light)).toEqual({ day: 50 });
    expect(turnTo({ bri: 30, rgb: [255, 140, 58] }, "day", light)).toEqual({ day: 50, rgb: [255, 140, 58] });
    expect(turnTo({ off: true }, "day", light)).toEqual({ day: 100 });
    expect((["day", "fixed", "off"] as const).map((k) => kindOf(turnTo({ bri: 100 }, k, { level: 5, kelvin: 2000 })))).toEqual(["day", "fixed", "off"]);
  });
  it("asks each lamp only for what it can do", () => {
    const x = m(); setKind(x, ["a", "b", "c", "d"], "fixed", light, can); setPaint(x, ["a", "b", "c", "d"], { rgb: [255, 0, 0] }, can);
    expect(x.looks.all).toEqual({ a: { bri: 60, rgb: [255, 0, 0] }, b: { bri: 60, kelvin: 2200 }, c: { bri: 60 }, d: { bri: 100 } });
  });
  it("keeps the difference between lamps, and those that are off stay off", () => {
    const x = m({ a: { bri: 80 }, b: { bri: 40 }, c: { off: true } }); setLevel(x, ["a", "b", "c"], 30);
    expect(x.looks.all).toEqual({ a: { bri: 40 }, b: { bri: 20 }, c: { off: true } });
  });
  it("changes one time of the day without the others, and takes it back", () => {
    const x = m({ a: { day: 100 } }); setKind(x, ["a"], "off", light, can, "night");
    expect([x.looks.all.a, x.looks.night?.a, differs(x, "night"), differs(x, "night", ["b"]), differs(x, "day")]).toEqual([{ day: 100 }, { off: true }, true, false, false]);
    asAlways(x, ["a"], "night"); expect(x.looks.night).toBeUndefined();
  });
  it("goes on after the last step", () => {
    const x = m(), next = andThen(x.on, "t"); expect(next).toEqual({ id: "s2", track: "t", at: 2000, len: 2000, to: "off" });
    x.on.push(next); expect(andThen(x.on, "t")).toMatchObject({ id: "s3", at: 5000, to: "look" });
  });
  it("is quicker for trying, in the same order", () => {
    const x = m(); x.on.push({ id: "s2", track: "t", at: 1_080_000, len: 120_000, to: "off" });
    expect(lengthOf(faster(x, 120).on)).toBe(10_000); expect(x.on[1].at).toBe(1_080_000); expect(faster(x, 1)).toBe(x);
  });
  it("moves in steps that fit", () => {
    expect([nudge(0, 1), nudge(900, 1), nudge(100, -1), nudge(0, -1), nudge(2000, 1), nudge(2000, -1), nudge(60_000, 1), nudge(900_000, 1), nudge(900_000, -1)]).toEqual([100, 1000, 0, 0, 2500, 1900, 90_000, 960_000, 840_000]);
  });
});

describe("the line of time", () => {
  it("shows a little more than it takes, with few numbers", () => {
    for (const length of [0, 800, 1900, 5000, 60_000, 1_200_000, 7_200_000]) { const span = spanOf(length); expect(span).toBeGreaterThanOrEqual(length); expect(ticksOf(span).length).toBeLessThanOrEqual(6); expect(ticksOf(span).length).toBeGreaterThan(2); expect(gridOf(span)).toBeLessThanOrEqual(span / 30); }
  });
  it("says times the way people do", () => {
    expect([400, 1050, 90_000, 1_200_000].map((x) => told(x, say("de"), "de"))).toEqual(["0,4 s", "1,05 s", "1 Min. 30 s", "20 Min."]);
    expect(told(400, say("en"), "en")).toBe("0.4 s");
  });
});

describe("dragging in the list of lamps", () => {
  // two open groups and a closed one, each row 30 or 24 high
  const tracks = [{ id: "a", lamps: ["1", "2", "3"] }, { id: "b", lamps: ["4", "5"] }, { id: "c", lamps: ["6", "7"] }, { id: "d", lamps: ["8"] }];
  const rows: RowBox[] = []; let y = 100;
  for (const x of tracks) { rows.push({ track: x.id, top: y, bottom: (y += 30) }); if (x.id < "c") for (const lamp of x.lamps) rows.push({ track: x.id, lamp, top: y, bottom: (y += 24) }); }
  const at = (row: string, part: number) => { const r = rows.find((x) => (x.lamp ?? x.track) === row)!; return r.top + (r.bottom - r.top) * part; };
  const to = (row: string, part: number, lamps = ["1"]) => { const { lamps: _l, y: line, same, ...rest } = aimAt(at(row, part), rows, tracks, { lamps }); return same ? "same" : { ...rest, line }; };
  it("puts a lamp in front of another one or behind it", () => {
    expect(to("4", 0.2)).toEqual({ into: "b", lamp: "4", line: at("4", 0) });
    expect(to("4", 0.8)).toEqual({ into: "b", lamp: "5", line: at("4", 1) });
    expect(to("5", 0.8)).toEqual({ into: "b", lamp: undefined, line: at("5", 1) });
    expect([to("1", 0.2), to("1", 0.8), to("2", 0.2)]).toEqual(["same", "same", "same"]);
    expect(to("2", 0.8)).toEqual({ into: "a", lamp: "3", line: at("2", 1) });
  });
  it("puts it into a group by its name, open or closed", () => {
    expect(to("b", 0.7)).toEqual({ into: "b", lamp: "4", line: at("b", 1) });
    expect(to("c", 0.7)).toEqual({ into: "c", line: undefined });
    expect(to("d", 0.7, ["8"])).toBe("same");
  });
  it("makes a new group between two others, and stays inside the list", () => {
    expect(to("b", 0.1)).toEqual({ fresh: true, before: "b", line: at("b", 0) });
    expect(to("d", 0.1, ["8"])).toBe("same");
    expect(to("c", 0.1, ["8"])).toEqual({ fresh: true, before: "c", line: at("c", 0) });
    expect(aimAt(9999, rows, tracks, { lamps: ["1"] })).toMatchObject({ into: "d" });
    expect(aimAt(-50, rows, tracks, { lamps: ["5"] })).toMatchObject({ fresh: true, before: "a" });
    expect(aimAt(10, [], tracks, { lamps: ["5"] })).toEqual({ same: true });
  });
  it("moves a whole group between the others, never into one", () => {
    const go = (row: string, part: number, track: string) => { const x = aimAt(at(row, part), rows, tracks, { track }); return x.same ? "same" : { before: x.before, line: x.y }; };
    expect(go("b", 0.1, "a")).toBe("same"); expect(go("5", 0.9, "a")).toEqual({ before: "c", line: at("5", 1) });
    expect(go("d", 0.9, "a")).toEqual({ before: undefined, line: at("d", 1) }); expect(go("1", 0.1, "c")).toEqual({ before: "a", line: at("a", 0) });
    expect([go("c", 0.9, "c"), go("5", 0.9, "c"), go("d", 0.2, "c")]).toEqual(["same", "same", "same"]);
  });
});
