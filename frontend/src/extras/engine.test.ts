import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Extras, ExtraShown } from "../core/extras";
import type { States } from "../core/live";
import { crc, zip } from "../core/zip";
import { put } from "../setup/order";
import docs from "../../../docs/extras.md?raw";
import { Engine } from "./engine";
import { kit, kitStyle, named } from "./kit";
import { asText, inShort, notes, steps } from "./notes";
import { entitiesFor } from "./viewer";
import { makeX, type Around } from "./x";

const one = (id: string, more: Partial<ExtraShown> = {}): ExtraShown => ({ id, name: id, icon: "mdi:check", places: { overview: "card" }, settings: {}, memory: {}, main: `/x/${id}/1/main.js`, ...more });
const all = (extras: ExtraShown[], order: string[] = ["*", ...extras.map((e) => e.id)]): Extras => ({ extras, order: { overview: order, room: order, climate: order, tech: order }, status: [], next: [], warn: [] });
const settled = () => new Promise((r) => setTimeout(r, 0));

describe("the engine behind extras", () => {
  beforeEach(() => { notes.forget(); vi.spyOn(console, "error").mockImplementation(() => {}); });
  afterEach(() => { vi.restoreAllMocks(); vi.useRealTimers(); });

  it("loads the code once, and gives it the kit", async () => {
    const kit = { api: 1 }, overview = () => "hello", load = vi.fn(async () => ({ default: (k: unknown) => ({ overview, kit: k }) })), e = new Engine(kit, load), told = vi.fn();
    e.addEventListener("change", told); e.hear(all([one("bins")]));
    expect(load).not.toHaveBeenCalled();
    expect(e.parts("bins")).toBeUndefined(); e.parts("bins"); await settled();
    expect(load).toHaveBeenCalledExactlyOnceWith("/x/bins/1/main.js");
    expect(e.parts("bins")).toEqual({ overview, kit }); expect(told).toHaveBeenCalledTimes(2);
  });
  it("keeps the old parts until the new ones are there", async () => {
    let n = 0; const e = new Engine({}, async () => ({ default: () => ({ n: ++n }) }));
    e.hear(all([one("bins")])); e.parts("bins"); await settled();
    e.hear(all([one("bins", { main: "/x/bins/2/main.js" })]));
    expect(e.parts("bins")).toEqual({ n: 1 }); await settled(); expect(e.parts("bins")).toEqual({ n: 2 });
  });
  it.each([["does not load", async () => { throw new Error("404"); }], ["exports nothing", async () => ({})], ["fails at once", async () => ({ default: () => { throw new TypeError("x is undefined"); } })]])("rests when its code %s", async (_, load) => {
    const e = new Engine({}, load as never);
    e.hear(all([one("bins")])); e.parts("bins"); await settled();
    expect(e.rests("bins")).toBe(true); expect(e.error("bins")).not.toBe("");
  });
  it("rests after three mistakes within a minute, and comes back when somebody asks", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    const load = vi.fn(async () => ({ default: () => ({}) })), e = new Engine({}, load);
    e.hear(all([one("bins"), one("other")])); e.parts("bins"); await settled();
    for (const wait of [0, 40_000, 40_000]) { vi.advanceTimersByTime(wait); e.failed("bins", new Error("no")); }
    expect(e.rests("bins")).toBe(false);
    e.failed("bins", new Error("again"));
    expect(e.rests("bins")).toBe(true); expect(e.rests("other")).toBe(false);
    e.again("bins"); expect(e.rests("bins")).toBe(false);
    e.parts("bins"); await settled();
    // the same address would bring the same module
    expect(new Set(load.mock.calls.map(([a]: unknown[]) => a)).size).toBe(2);
  });
  it("forgets what was switched off", async () => {
    const load = vi.fn(async () => ({ default: () => ({}) })), e = new Engine({}, load);
    e.hear(all([one("bins")])); e.parts("bins"); await settled(); e.hear(all([]));
    expect(e.parts("bins")).toBeUndefined(); e.hear(all([one("bins")])); e.parts("bins"); await settled(); expect(load).toHaveBeenCalledTimes(2);
  });
  it("does not load what still has to be set up", () => {
    const load = vi.fn(), e = new Engine({}, load); e.hear(all([one("bins", { main: undefined, missing: true })])); expect(e.parts("bins")).toBeUndefined(); expect(load).not.toHaveBeenCalled();
  });
  it("knows who stands where", () => {
    const e = new Engine({});
    e.hear(all([one("a"), one("b", { places: { room: "card" }, rooms: ["kitchen"] }), one("c", { places: { room: "wide" } })], ["b", "a", "*", "c"]));
    expect(e.sequence("overview")).toEqual(["a", "*"]); expect(e.sequence("room", "kitchen")).toEqual(["b", "*", "c"]); expect(e.sequence("room", "hall")).toEqual(["*", "c"]);
  });
  it("only hears of what was read", () => {
    const known = new Map<string, object>(), same = (state: string) => known.get(state) ?? (known.set(state, { state }), known.get(state)!), e = new Engine({}), s = (a: string, b = "1") => ({ "light.a": same(a), "light.b": same(b) }) as unknown as States;
    void e.watch(s("on"))["light.a"]; void e.watch(s("on"))["light.later"];
    expect(e.cares(s("on"), s("on", "2"))).toBe(false); expect(e.cares(s("on"), s("off"))).toBe(true);
    expect(e.cares(s("on"), { ...s("on"), "light.later": { state: "on" } } as unknown as States)).toBe(true);
    const more = new Engine({}); Object.keys(more.watch(s("on"))); expect(more.cares(s("on"), s("on"))).toBe(true);
  });
  it("lets nobody change the states", () => { const w = new Engine({}).watch({}) as Record<string, unknown>; expect(() => { w["light.a"] = 1; }).toThrow(); });
});

describe("what docs/extras.md promises", () => {
  const asked: { type: string; [key: string]: unknown }[] = [], went: string[] = [];
  let answer: unknown = {};
  const around = (path?: string) => ({ ctx: { home: { roomModes: [], rooms: [], devices: [], moments: [], floors: [], modes: {} }, states: {}, go: (p: string) => went.push(p), ask: async (m: { type: string }) => { asked.push(m); return answer; } }, engine, id: "bins", wide: false, path, leave: () => {} }) as unknown as Around;
  const engine = new Engine(kit);
  beforeEach(() => { asked.length = went.length = 0; });

  it("is there, all of it", () => {
    const x = makeX(() => around()), names = (of: string) => [...new Set([...docs.matchAll(new RegExp(`(?<![\\w./])${of}\\.(\\w+)`, "g"))].map((m) => m[1]))];
    expect(names("x").length).toBeGreaterThan(25); expect(names("x").filter((n) => !(n in x))).toEqual([]);
    expect(names("ui").length).toBeGreaterThan(6); expect(names("ui").filter((n) => !(n in kit.ui))).toEqual([]);
  });
  it("never becomes less", () => {
    expect(Object.keys(kit)).toEqual(expect.arrayContaining(["api", "html", "svg", "css", "nothing", "repeat", "ref", "icon", "ui"]));
    expect(Object.keys(kit.ui)).toEqual(expect.arrayContaining(["card", "box", "button", "choice", "tag", "toggle", "section"]));
    expect(Object.keys(makeX(() => around()))).toEqual(expect.arrayContaining(["id", "language", "now", "wide", "room", "path", "home", "settings", "user", "states", "state", "time", "history", "light", "hold", "release", "play", "mode", "notify", "call", "ask", "listen", "subscribe", "memory", "open", "close", "go", "told", "draw", "log"]));
  });
  it("leaves every name for a part to whoever builds one", () => {
    expect(named(".btn.small { opacity: .5; transition: color .24s; } /* as .btn */ .r > .open:hover {}")).toBe(".tars-btn.tars-small { opacity: .5; transition: color .24s; }  .tars-r > .tars-open:hover {}");
    const names = kitStyle.flatMap((s) => [...s.cssText.matchAll(/\.([a-zA-Z][\w-]*)/g)].map((m) => m[1]));
    expect(names.length).toBeGreaterThan(50); expect(names.filter((n) => !n.startsWith("tars-"))).toEqual([]);
  });
  it("opens its window at what was asked for", () => {
    const x = makeX(() => around("bio%20bin/2")); x.open(); x.open("bio bin/2");
    expect(went).toEqual(["extra/bins", "extra/bins/bio%20bin/2"]); expect(x.path).toBe("bio bin/2"); expect(makeX(() => around()).path).toBe("");
  });
  it("looks back: every change, or the mean of each hour", async () => {
    const x = makeX(() => around());
    answer = { "sensor.a": [{ s: "20", lu: 10 }, { s: "21", lu: 20 }] };
    expect(await x.history("sensor.a", 2)).toEqual({ "sensor.a": [{ at: 10_000, state: "20" }, { at: 20_000, state: "21" }] });
    answer = { "sensor.a": [{ start: 5, mean: 20.5, min: 19, max: 22 }, { start: 6, mean: null }, { start: 7, mean: 3 }] };
    expect(await x.history(["sensor.a", "sensor.b"], 720, { every: "hour" })).toEqual({ "sensor.a": [{ at: 5, state: "20.5", low: 19, high: 22 }, { at: 7, state: "3", low: 3, high: 3 }], "sensor.b": [] });
    expect(asked.map((m) => m.type)).toEqual(["history/history_during_period", "recorder/statistics_during_period"]); expect(asked[1]).toMatchObject({ period: "hour", statistic_ids: ["sensor.a", "sensor.b"] });
  });
  it("draws all parts of one extra, once for many wishes", async () => {
    const e = new Engine(kit), heard: string[] = []; e.addEventListener("draw", (d) => heard.push((d as CustomEvent<string>).detail));
    const x = makeX(() => ({ ...around(), engine: e })); x.draw(); x.draw(); e.draw("other"); expect(heard).toEqual([]);
    await settled(); expect(heard).toEqual(["bins", "other"]); x.draw(); await settled(); expect(heard).toHaveLength(3);
  });
});

describe("what goes with it", () => {
  it("puts one where it was let go", () => {
    expect(put(["a", "*", "b"], "a", 130)).toEqual(["*", "b", "a"]); expect(put(["a", "*", "b"], "b", -40)).toEqual(["b", "a", "*"]); expect(put(["a", "*", "b"], "a", 62)).toEqual(["*", "a", "b"]); expect(put(["a", "*"], "a", 9999)).toEqual(["*", "a"]);
  });
  it("finds what fits to a field", () => {
    const states = { "sensor.a": { state: "21", attributes: { friendly_name: "Warm", device_class: "temperature", unit_of_measurement: "°C" } }, "sensor.b": { state: "x", attributes: {} }, "light.c": { state: "on", attributes: {} } } as unknown as States;
    const field = { key: "k", type: "entity", name: "n", optional: false } as const;
    expect(entitiesFor(states, { ...field, domain: ["sensor"] }).map((x) => x.id)).toEqual(["sensor.a", "sensor.b"]);
    expect(entitiesFor(states, { ...field, domain: ["sensor"], device_class: ["temperature"] })).toEqual([{ id: "sensor.a", name: "Warm", now: "21\u202f°C" }]);
    expect(entitiesFor(states, field).length).toBe(3);
  });
  it("packs a template that others can open", () => {
    expect(crc(new TextEncoder().encode("123456789"))).toBe(0xcbf43926);
    const z = zip({ "a/b.txt": "hä", "c.js": "" }), view = new DataView(z.buffer);
    expect(view.getUint32(0, true)).toBe(0x04034b50); expect(view.getUint32(z.length - 22, true)).toBe(0x06054b50); expect(view.getUint16(z.length - 12, true)).toBe(2);
  });
});

describe("what went wrong, for whoever repairs it", () => {
  const KEY = "5f1c.9ab3", AT = `http://h:8123/api/tars/extras/${KEY}/bins/0a1b2c/`;
  const wrong = (stack: string, text = "x is undefined") => Object.assign(new TypeError(text), { stack: `TypeError: ${text}\n${stack}` });
  beforeEach(() => notes.forget());

  it("names the file, the line and the way there, and leaves out what belongs to TARS", () => {
    notes.error("bins", wrong(`    at draw (${AT}parts/plan.js:42:7)\n    at Object.overview (${AT}main.js:9:3)\n    at om.updated (http://h:8123/tars_files/tars.js?7f:255:2160)`), "overview");
    expect(notes.of("bins")).toMatchObject([{ kind: "error", doing: "overview", file: "parts/plan.js", line: 42, text: "TypeError: x is undefined", way: ["draw parts/plan.js:42:7", "overview main.js:9:3"], times: 1 }]);
    expect(inShort(notes.of("bins")[0])).toBe("parts/plan.js, line 42: TypeError: x is undefined");
  });
  it("reads the steps of Safari and Firefox as well", () => expect(steps(`overview@${AT}main.js?17:12:5\n@${AT}main.js:1:1`)).toEqual([{ name: "overview", file: "main.js", line: 12, column: 5 }, { name: "", file: "main.js", line: 1, column: 1 }]));
  it("never tells the key of a sign-in", () => {
    notes.error("bins", wrong(`    at ${AT}main.js:3:1`, `Failed to fetch dynamically imported module: ${AT}main.js?99`), "load"); notes.log("bins", [{ url: `${AT}line.js` }, "and", `${AT}a.png`]); notes.overhear("Script error", `${AT}main.js`, 4);
    const all = JSON.stringify(notes.of("bins")) + asText("bins", "", notes.of("bins"));
    expect(notes.of("bins")).toHaveLength(3); expect(all).not.toContain(KEY); expect(all).not.toContain("/api/"); expect(all).toContain("imported module: main.js");
  });
  it("knows whose mistake it is when it happens later, and keeps out of others", () => {
    notes.overhear(wrong(`    at HTMLButtonElement.press (${AT}main.js:20:5)`)); notes.overhear(wrong("    at http://h:8123/tars_files/tars.js:1:1")); notes.overhear("Script error", `${AT}main.js`, 7); notes.overhear(undefined);
    expect(notes.of("bins").map((n) => [n.file, n.line])).toEqual([["main.js", 7], ["main.js", 20]]);
  });
  it("says what Home Assistant refused", () => { notes.error("bins", { code: "unauthorized", message: "Unauthorized" }, "light.turn_on"); expect(asText("bins", "", notes.of("bins"))).toMatch(/error \(light\.turn_on\): Unauthorized$/); });
  it("counts the same one instead of repeating it, and keeps no more than twenty", () => {
    for (let i = 0; i < 3; i++) notes.error("bins", "no"); expect(notes.of("bins")).toMatchObject([{ times: 3 }]);
    for (let i = 0; i < 40; i++) notes.log("bins", [i]); expect(notes.of("bins")).toHaveLength(20); expect(notes.of("bins")[0].text).toBe("39"); expect(notes.of("other")).toEqual([]);
  });
  it("writes down whatever it is given", () => { const round: Record<string, unknown> = {}; round.me = round; notes.log("bins", ["a", 1, null, undefined, { b: 2 }, round]); expect(notes.of("bins")[0].text).toBe('a 1 null undefined {"b":2} [object Object]'); notes.log("bins", ["y".repeat(900)]); expect(notes.of("bins")[0].text).toHaveLength(500); });
});
