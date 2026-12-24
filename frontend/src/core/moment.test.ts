import { describe, expect, it } from "vitest";
import { inventory } from "../../preview/homes";
import { TEMPLATES, compose, fitting, guess, heightAt, heightIn, MOST, canSplit, leave, parts, arrange, reorder, split, spots } from "./compose";
import { suggest, type Moment } from "./model";
import { goalOf, lengthOf, resolve, stepsOf, value, wayBack } from "./moment";
import { say } from "./texts";

const inv = inventory("house", "de"), s = suggest(inv, "de"), t = say("de"), light = { level: 60, kelvin: 2700 };
const id = (part: string) => inv.devices.find((d) => d.id.includes(part))!.id;
const arrive = () => compose("arrive", inv, s, "living_room", t);

describe("a proposal", () => {
  it("knows below from above by the name", () => {
    const at = (n: string) => heightAt(guess(n).y);
    expect(["Deckenlampe", "Spot Fenster", "Pendel links", "Ceiling light"].map(at)).toEqual(["high", "high", "high", "high"]);
    expect(["Sofa-Streifen", "Lichterkette", "Under cabinet"].map(at)).toEqual(["low", "low", "low"]);
    expect(["Leselampe", "Bogenlampe", "Floor lamp", "Arbeitsplatte", "Nachttisch links", "Spiegellampe"].map(at)).toEqual(["mid", "mid", "mid", "mid", "mid", "mid"]);
    expect([guess("Nachttisch links").x, guess("Bedside right").x, guess("Lamp").x]).toEqual([20, 80, undefined]);
  });
  it("believes the person more than the name", () => {
    const own = structuredClone(s), d = inv.devices.find((x) => x.id === id("reading_lamp"))!;
    expect(heightIn(own, d)).toBe("mid"); own.devices[d.id].at = [70, 12]; expect(heightIn(own, d)).toBe("high");
    expect(spots(own, [d]).get(d.id)).toEqual({ x: 70, y: 12 });
    expect(compose("arrive", inv, own, "living_room", t).tracks.find((x) => x.id === "high")!.lamps).toContain(d.id);
  });
  it("never draws one lamp on top of another", () => {
    for (const home of [inv, inventory("flat", "de")]) { const own = suggest(home, "de"); for (const r of own.rooms) {
      const all = [...spots(own, home.devices.filter((d) => own.devices[d.id]?.room === r.id && d.kind === "light")).values()];
      all.forEach((a, i) => all.slice(i + 1).forEach((b) => expect(Math.hypot(a.x - b.x, (a.y - b.y) / 2)).toBeGreaterThan(5)));
      expect(all.every((p) => p.x >= 4 && p.x <= 96)).toBe(true);
    } }
  });
  it("comes from below, and at night only from there", () => {
    const m = arrive();
    expect(m.tracks.map((x) => x.name)).toEqual(["Unten", "In der Mitte", "Oben"]);
    expect(m.on.map((x) => x.at)).toEqual([0, 400, 800]);
    const night = resolve(m, true, "night", light);
    expect(night.filter((c) => c.on).map((c) => c.lamp)).toEqual(m.tracks[0].lamps);
    expect(resolve(m, true, "evening", light).every((c) => c.on)).toBe(true);
  });
  it("goes lamp by lamp where there is only one height", () => {
    const m = compose("arrive", inv, s, "dining_room", t);
    expect(m.tracks.map((x) => x.name)).toEqual(["Pendel links", "Pendel rechts"]);
    expect(m.on.map((x) => x.at)).toEqual([0, 250]);
    expect(m.looks.night).toBeUndefined();
  });
  it("never asks a lamp for what it can't do", () => {
    expect(fitting({ bri: 25, rgb: [255, 140, 58] }, "temp")).toEqual({ bri: 25, kelvin: 2200 });
    expect(fitting({ day: 80, kelvin: 2200 }, "dim")).toEqual({ day: 80 });
    expect(fitting({ day: 80 })).toEqual({ bri: 100 });
    expect(fitting({ bri: 8, kelvin: 2200 })).toEqual({ off: true });
  });
  it("has every lamp of the room exactly once, in every room and for every idea", () => {
    for (const r of s.rooms) for (const kind of TEMPLATES) {
      const m = compose(kind, inv, s, r.id, t), lamps = m.tracks.flatMap((x) => x.lamps), here = inv.devices.filter((d) => s.devices[d.id]?.room === r.id && (d.kind === "light" || s.devices[d.id]?.lamp));
      expect([...lamps].sort()).toEqual(here.map((d) => d.id).sort());
      expect(new Set(m.on.map((x) => x.track)).size).toBe(m.tracks.length);
      expect(lamps.every((l) => m.looks.all[l])).toBe(true);
    }
  });
  it("ends dark after winding down", () => {
    const cues = resolve(compose("calm", inv, s, "living_room", t), true, "evening", light), end = lengthOf(cues);
    expect(end).toBe(20 * 60_000);
    expect(new Set(cues.map((c) => value(cues, c.lamp, end, { on: true, level: 80 }).on))).toEqual(new Set([false]));
  });
  it("takes the light a room has", () => {
    const lamp = id("sofa_strip"), m = compose("now", inv, s, "living_room", t, { [lamp]: { bri: 33, rgb: [1, 2, 3] } });
    expect(goalOf(m, lamp)).toEqual({ bri: 33, rgb: [1, 2, 3] });
  });
  it("leaves nothing behind when a lamp or a group goes", () => {
    const m = arrive(), [first, ...rest] = m.tracks[0].lamps;
    arrange(m, [first], { track: "high" }); expect(m.tracks.at(-1)!.lamps).toContain(first);
    leave(m, [first, ...rest]);
    expect(m.tracks.map((x) => x.id)).toEqual(["mid", "high"]);
    expect(m.on.map((x) => x.track)).toEqual(["mid", "high"]);
    expect(m.looks.all[first]).toBeUndefined();
    expect(parts([], s, t)).toEqual([]);
  });
});

describe("putting lamps somewhere else", () => {
  const m = (off = false): Moment => ({ id: "m", name: "M", icon: "film", room: "r", plays: "room", tracks: [{ id: "a", name: "A", lamps: ["1", "2", "3", "4"] }, { id: "b", name: "B", lamps: ["5"] }, { id: "c", name: "C", lamps: ["6", "7"] }], on: [{ id: "s1", track: "a", at: 0, len: 900, to: "look" }, { id: "s2", track: "b", at: 400, len: 900, to: "look" }, { id: "s3", track: "c", at: 800, len: 900, to: "look" }, { id: "s4", track: "c", at: 5000, len: 100, to: "off" }], ...(off ? { off: [{ id: "o1", track: "a", at: 700, len: 300, to: "off" as const }, { id: "o2", track: "b", at: 0, len: 300, to: "off" as const }, { id: "o3", track: "c", at: 0, len: 300, to: "off" as const }] } : {}), looks: { all: Object.fromEntries("1234567".split("").map((l) => [l, { day: 50 }])) } });
  const order = (x: Moment) => x.tracks.map((y) => `${y.id}:${y.lamps.join("")}`).join(" ");
  const put = (lamps: string[], to: Parameters<typeof arrange>[2], off = false) => { const x = m(off); arrange(x, lamps, to); return x; };
  it("sorts within a group, several keep their order", () => {
    expect(order(put(["4"], { track: "a", lamp: "1" }))).toBe("a:4123 b:5 c:67");
    expect(order(put(["3", "1"], { track: "a" }))).toBe("a:2413 b:5 c:67");
    // in front of one that moves itself
    expect(order(put(["2", "3"], { track: "a", lamp: "3" }))).toBe("a:1234 b:5 c:67");
    expect(order(put(["1"], { track: "a", lamp: "1" }))).toBe("a:1234 b:5 c:67");
  });
  it("takes them to another group, and an empty one goes with its steps", () => {
    const x = put(["5", "2"], { track: "c", lamp: "7" }, true);
    expect(order(x)).toBe("a:134 c:6257");
    expect([x.on.map((y) => y.id), x.off!.map((y) => y.id)]).toEqual([["s1", "s3", "s4"], ["o1", "o3"]]);
  });
  it("makes a new group that keeps the times", () => {
    const x = put(["7"], { fresh: { id: "n", name: "N" }, before: "b" }, true);
    expect(order(x)).toBe("a:1234 n:7 b:5 c:6");
    expect(x.on.filter((y) => y.track === "n")).toEqual([{ id: "s1_n", track: "n", at: 800, len: 900, to: "look" }, { id: "s2_n", track: "n", at: 5000, len: 100, to: "off" }]);
    expect(x.off!.filter((y) => y.track === "n")).toEqual([{ id: "o1_n", track: "n", at: 0, len: 300, to: "off" }]);
    expect(new Set([...x.on, ...x.off!].map((y) => y.id)).size).toBe(x.on.length + x.off!.length);
  });
  it("moves the group itself if all of it is taken", () => {
    expect(order(put(["7", "6"], { fresh: { id: "n", name: "N" }, before: "a" }))).toBe("c:67 a:1234 b:5");
    const x = m(); reorder(x, "a"); expect(order(x)).toBe("b:5 c:67 a:1234"); reorder(x, "a", "a"); reorder(x, "c", "b"); expect(order(x)).toBe("c:67 b:5 a:1234");
  });
  it("splits a group up, every lamp keeps the times", () => {
    const x = m(true), times = (l: string) => { const id = x.tracks.find((y) => y.lamps.includes(l))!.id, of = (list: Moment["on"]) => list.filter((y) => y.track === id).map((y) => [y.at, y.len, y.to]); return [of(x.on), of(x.off!)]; }, before = times("1");
    split(x, "a", (l) => `Lamp ${l}`);
    expect(x.tracks.map((y) => [y.name, y.lamps.join("")])).toEqual([["Lamp 1", "1"], ["Lamp 2", "2"], ["Lamp 3", "3"], ["Lamp 4", "4"], ["B", "5"], ["C", "67"]]);
    expect(["1", "2", "3", "4"].map(times)).toEqual(Array(4).fill(before));
    expect(new Set([...x.on, ...x.off!].map((y) => y.id)).size).toBe(x.on.length + x.off!.length);
    split(x, "b", String); expect(x.tracks).toHaveLength(6);
    const full = m(); full.tracks.push(...Array.from({ length: MOST.tracks - 5 }, (_, i) => ({ id: `t${i}`, name: "", lamps: [`x${i}`] })));
    expect([canSplit(full, "a"), canSplit(full, "c")]).toEqual([false, true]);
  });
  it("brings in a lamp that was not there, on and off again", () => {
    const x = put(["9"], { track: "b" }, true); expect([order(x), x.looks.all["9"]]).toEqual(["a:1234 b:59 c:67", { day: 50 }]);
    const y = put(["9"], { fresh: { id: "n", name: "N" } }, true);
    expect([order(y), y.looks.all["9"], y.on.at(-1), y.off!.at(-1)]).toEqual(["a:1234 b:5 c:67 n:9", { day: 100 }, { id: "s1_n", track: "n", at: 0, len: 1500, to: "look" }, { id: "o1_n", track: "n", at: 0, len: 1500, to: "off" }]);
  });
});

describe("what a lamp does", () => {
  const m = (over: Partial<Moment> = {}): Moment => ({ id: "m", name: "M", icon: "film", room: "r", plays: "room", tracks: [{ id: "a", name: "A", lamps: ["x", "y"] }, { id: "b", name: "B", lamps: ["z"] }], on: [{ id: "1", track: "a", at: 0, len: 1000, to: "look" }, { id: "2", track: "b", at: 500, len: 1000, to: "look" }], looks: { all: { x: { day: 50 }, y: { bri: 80, kelvin: 2000 } } }, ...over });
  it("goes with the day, or stays the same", () => {
    expect(resolve(m(), true, "evening", light)).toEqual([
      { lamp: "x", at: 0, len: 1000, on: true, level: 30, kelvin: 2700 }, { lamp: "y", at: 0, len: 1000, on: true, level: 80, kelvin: 2000 }, { lamp: "z", at: 500, len: 1000, on: true, level: 60, kelvin: 2700 }]);
  });
  it("is different only at the time of the day that says so", () => {
    const x = m({ looks: { all: { x: { day: 50 } }, night: { x: { off: true } } } });
    expect(goalOf(x, "x", "night")).toEqual({ off: true }); expect(goalOf(x, "z", "night")).toEqual({ day: 100 }); expect(goalOf(x, "x", "day")).toEqual({ day: 50 });
  });
  it("goes the way back, unless it has one of its own", () => {
    expect(wayBack(m().on).map((s) => [s.track, s.at, s.to])).toEqual([["b", 0, "off"], ["a", 500, "off"]]);
    expect(stepsOf(m({ off: [] }), false)).toEqual([]);
  });
  it("goes on from wherever it is", () => {
    const cues = [{ lamp: "x", at: 0, len: 1000, on: true, level: 100 }, { lamp: "x", at: 500, len: 1000, on: false }];
    expect(value(cues, "x", 500).level).toBe(50); expect(value(cues, "x", 1000).level).toBe(25); expect(value(cues, "x", 1500)).toEqual({ on: false, level: 0 });
    expect(value(cues, "y", 700, { on: true, level: 7 })).toEqual({ on: true, level: 7 });
  });
});
