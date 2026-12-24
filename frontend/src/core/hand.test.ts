import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Hand } from "./hand";
import type { HomeDevice } from "./home";
import { lampNow, type Ent, type States } from "./live";
import { toneCss } from "./tone";

const TRUST = 2600, PACE = 180;
const ent = (entity_id: string, state: string, attributes: Record<string, unknown> = {}): Ent => ({ entity_id, state, attributes, last_changed: "", last_updated: "" });
const states = (...list: Ent[]): States => Object.fromEntries(list.map((e) => [e.entity_id, e]));
const white = (id: string, brightness = 128, k = 2700) => ent(id, "on", { color_mode: "color_temp", color_temp_kelvin: k, hs_color: [30, 60], brightness });
const off = (id: string) => ent(id, "off", { color_mode: null, brightness: null });

interface Sent { service: string; data: Record<string, any>; ids: string[]; at: number }
function setup(...list: Ent[]) {
  const base = states(...list), sent: Sent[] = [], changed = vi.fn(), failed = vi.fn(), broken = new Set<string>();
  const hand = new Hand(async (domain, name, data, ids) => { sent.push({ service: `${domain}.${name}`, data, ids, at: Date.now() }); if (broken.has(domain)) throw new Error("no"); }, changed, failed);
  hand.over(base);
  return { hand, base, sent, changed, failed, broken, see: (id: string) => hand.over(base)[id]!, last: (id: string) => sent.filter((s) => s.ids.includes(id)).at(-1) };
}
const later = (ms = 0) => vi.advanceTimersByTimeAsync(ms);

// Hand runs in the browser and takes its timers from window
beforeEach(() => { vi.useFakeTimers({ now: 1_000_000 }); vi.stubGlobal("window", globalThis); });
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

describe("a tap", () => {
  it("shows at once, before the lamp answered", () => {
    const { hand, base, see, changed } = setup(off("light.a"));
    void hand.turn(["light.a"], true, { level: 40, tone: { k: 3000 } });
    expect(see("light.a")).toMatchObject({ state: "on", attributes: { brightness: 102, color_mode: "color_temp", color_temp_kelvin: 3000 } });
    expect(changed).toHaveBeenCalled();
    expect(base["light.a"]!.state).toBe("off"); // what Home Assistant said is not rewritten
  });
  it("says what Home Assistant understands", async () => {
    const { hand, sent } = setup(off("light.a"));
    await hand.turn(["light.a"], true, { level: 40, tone: { k: 2702.7 } });
    await hand.turn(["light.a"], true, { tone: { h: 200, s: 50 }, effect: "candle" });
    await hand.turn(["light.a"], false, { level: 80 });
    expect(sent.map((s) => [s.service, s.data])).toEqual([["light.turn_on", { brightness_pct: 40, color_temp_kelvin: 2703 }], ["light.turn_on", { hs_color: [200, 50], effect: "candle" }], ["light.turn_off", {}]]);
  });
  it("a lamp that goes on looks as it did when it was last on", () => {
    // while a lamp is off, Home Assistant knows neither its brightness nor its colour
    const { hand } = setup(white("light.a", 76, 2200), off("light.b"));
    const dark = states(off("light.a"), off("light.b")), look = () => hand.over(dark);
    look();
    void hand.turn(["light.a", "light.b"], true);
    expect(look()["light.a"]).toMatchObject({ state: "on", attributes: { brightness: 76, color_mode: "color_temp", color_temp_kelvin: 2200 } });
    expect(look()["light.b"]!.attributes.brightness).toBeNull();
    // but a wish comes first
    void hand.turn(["light.a"], true, { level: 100 });
    expect(look()["light.a"]!.attributes.brightness).toBe(255);
  });
  it("counts for a moment, then Home Assistant counts again", async () => {
    const { hand, see, changed } = setup(off("light.a"));
    await hand.turn(["light.a"], true);
    changed.mockClear();
    await later(TRUST - 1);
    expect([see("light.a").state, changed.mock.calls.length]).toEqual(["on", 0]);
    await later(40);
    expect(changed).toHaveBeenCalled(); // draws again by itself
    expect(see("light.a").state).toBe("off");
  });
  it("falls back at once and says so if it didn't work", async () => {
    const { hand, see, broken, failed, changed } = setup(off("light.a"));
    broken.add("light");
    const done = hand.turn(["light.a"], true);
    expect(see("light.a").state).toBe("on");
    changed.mockClear();
    expect(await done).toBe(false);
    expect([see("light.a").state, failed.mock.calls.length, changed.mock.calls.length > 0]).toEqual(["off", 1, true]);
  });
  it("sends lamps and sockets each their own way, and shows both", async () => {
    const { hand, sent, see } = setup(off("light.a"), off("light.b"), ent("switch.p", "off"));
    const done = hand.turn(["light.a", "switch.p", "light.b"], true, { level: 50 });
    expect([see("light.a").state, see("switch.p").state, see("switch.p").attributes.brightness]).toEqual(["on", "on", undefined]);
    expect(await done).toBe(true);
    expect(sent.map((s) => [s.service, s.ids, s.data])).toEqual([["light.turn_on", ["light.a", "light.b"], { brightness_pct: 50 }], ["switch.turn_on", ["switch.p"], {}]]);
  });
  // turn() sends one command per domain, and each one that fails tells the person again
  it("tells a failure only once per tap, even for lamps and sockets together", async () => {
    const { hand, broken, failed } = setup(off("light.a"), ent("switch.p", "off"));
    broken.add("light").add("switch");
    await hand.turn(["light.a", "switch.p"], true);
    expect(failed).toHaveBeenCalledTimes(1);
  });
  it("never calls what is unavailable or unknown to Home Assistant", async () => {
    const { hand, sent, see, failed } = setup(ent("light.a", "unavailable"), off("light.b"));
    await hand.turn(["light.a", "light.b", "light.nowhere"], true);
    expect(sent.map((s) => s.ids)).toEqual([["light.b"]]);
    expect(see("light.a").state).toBe("unavailable");
    expect(await hand.turn(["light.a", "light.nowhere"], true)).toBe(false);
    expect([sent.length, failed.mock.calls.length]).toEqual([1, 0]);
  });
  // over() keeps laying the wish over a lamp that has dropped out in the meantime
  it("shows a lamp as unavailable as soon as it drops out, also right after a tap", () => {
    const { hand } = setup(off("light.a"));
    void hand.turn(["light.a"], true);
    expect(hand.over(states(ent("light.a", "unavailable")))["light.a"]!.state).toBe("unavailable");
  });
  // the wish lies on the lamp only, its parts still tell the old colours and they are what is shown
  it("shows the new colour of a whole strip at once", () => {
    const part = (n: number, h: number) => ent(`light.s_${n}`, "on", { color_mode: "xy", hs_color: [h, 90], brightness: 100 });
    const { hand, base } = setup(ent("light.s", "on", { color_mode: "xy", hs_color: [10, 90], brightness: 100, entity_id: ["light.s_1", "light.s_2"] }), part(1, 10), part(2, 120));
    void hand.turn(["light.s"], true, { tone: { h: 240, s: 90 } });
    const strip = { entities: { main: "light.s" }, segments: ["light.s_1", "light.s_2"] } as HomeDevice;
    expect(lampNow(strip, hand.over(base)).colors).toEqual([toneCss({ h: 240, s: 90 })]);
  });
  it("does any other action, with or without a picture of the result", async () => {
    const { hand, sent, see } = setup(ent("media_player.tv", "playing"), ent("scene.cosy", "unknown"));
    void hand.do("media_player.media_pause", ["media_player.tv"], {}, "paused");
    expect(see("media_player.tv").state).toBe("paused");
    expect(await hand.do("scene.turn_on", ["scene.cosy"])).toBe(true); // a scene nobody chose yet is "unknown", not gone
    expect(sent.map((s) => s.service)).toEqual(["media_player.media_pause", "scene.turn_on"]);
  });
});

describe("while a finger moves", () => {
  /** a finger that moves every 20 ms, from 1 to `steps` percent */
  async function move(hand: Hand, key: string, ids: string[], steps: number) {
    for (let level = 1; level <= steps; level++) { hand.slide(key, ids, { level }); await later(20); }
  }
  it("shows at once, sends at most every 180 ms and always the last value", async () => {
    const { hand, sent, see } = setup(white("light.a"));
    await move(hand, "a", ["light.a"], 50);
    expect(see("light.a").attributes.brightness).toBe(Math.round(50 * 2.55));
    await later(PACE);
    expect(sent.at(-1)!.data).toEqual({ brightness_pct: 50 });
    expect(sent[0].data).toEqual({ brightness_pct: 1 });
    for (let i = 1; i < sent.length; i++) expect(sent[i].at - sent[i - 1].at).toBeGreaterThanOrEqual(PACE);
    expect(sent.length).toBeLessThanOrEqual(7);
  });
  it("sends the last value at once when the finger lifts, and nothing after it", async () => {
    const { hand, sent } = setup(white("light.a"));
    await move(hand, "a", ["light.a"], 5);
    const lifted = Date.now();
    hand.slide("a", ["light.a"], { level: 77 }, true);
    expect([sent.at(-1)!.data, sent.at(-1)!.at]).toEqual([{ brightness_pct: 77 }, lifted]);
    const count = sent.length;
    await later(2000);
    expect(sent).toHaveLength(count);
  });
  it("keeps several slides apart", async () => {
    const { hand, last } = setup(white("light.a"), white("light.b"));
    hand.slide("a", ["light.a"], { level: 10 }); hand.slide("b", ["light.b"], { level: 20 });
    hand.slide("a", ["light.a"], { level: 11 }); hand.slide("b", ["light.b"], { level: 21 });
    await later(PACE);
    expect([last("light.a")!.data, last("light.b")!.data]).toEqual([{ brightness_pct: 11 }, { brightness_pct: 21 }]);
  });
  it("gives each lamp its own brightness, and the same ones in one command", async () => {
    const { hand, sent, see } = setup(white("light.a"), white("light.b"), white("light.c"));
    hand.levels("room", { "light.a": 30, "light.b": 60, "light.c": 30 }, true);
    expect(sent.map((s) => [s.ids, s.data])).toEqual([[["light.a", "light.c"], { brightness_pct: 30 }], [["light.b"], { brightness_pct: 60 }]]);
    expect(see("light.b").attributes.brightness).toBe(153);
  });
  // levels() keeps one slide per distinct brightness: when lamps become equal, the spare one still sends its old value
  it("ends on the last value also when lamps become equally bright on the way", async () => {
    const { hand, last } = setup(white("light.a"), white("light.b"));
    hand.levels("room", { "light.a": 50, "light.b": 60 });
    await later(20);
    hand.levels("room", { "light.a": 90, "light.b": 95 });
    await later(20);
    hand.levels("room", { "light.a": 100, "light.b": 100 }, true);
    await later(1000);
    expect([last("light.a")!.data.brightness_pct, last("light.b")!.data.brightness_pct]).toEqual([100, 100]);
  });
});

describe("taking something back", () => {
  const color = ent("light.c", "on", { color_mode: "xy", hs_color: [210, 70], brightness: 51, effect: "off" });
  const fire = ent("light.f", "on", { color_mode: "xy", hs_color: [20, 90], brightness: 255, effect: "fire" });
  const dim = ent("light.d", "on", { color_mode: "brightness", brightness: 3 });

  it("brings back brightness, white, colour, effect and off", async () => {
    const { hand, sent } = setup(white("light.w", 128, 3000), color, fire, dim, off("light.o"), ent("switch.on", "on"), ent("switch.off", "off"), ent("light.gone", "unavailable"));
    const ids = ["light.w", "light.c", "light.f", "light.d", "light.o", "switch.on", "switch.off", "light.gone", "light.nowhere"];
    const back = hand.before(ids);
    await hand.turn(ids, false);
    sent.length = 0;
    await back();
    // saying "no effect" to a lamp that had none is just as right
    const got = Object.fromEntries(sent.flatMap((s) => s.ids.map((id) => [id, [s.service, Object.fromEntries(Object.entries(s.data).filter(([k, v]) => k !== "effect" || v !== "off"))]])));
    expect(got).toEqual({
      "light.w": ["light.turn_on", { brightness_pct: 50, color_temp_kelvin: 3000 }],
      "light.c": ["light.turn_on", { brightness_pct: 20, hs_color: [210, 70] }],
      "light.f": ["light.turn_on", { brightness_pct: 100, hs_color: [20, 90], effect: "fire" }],
      "light.d": ["light.turn_on", { brightness_pct: 1 }],
      "light.o": ["light.turn_off", {}], "switch.off": ["switch.turn_off", {}], "switch.on": ["switch.turn_on", {}],
    });
  });
  it("shows the same percent afterwards, whatever the brightness was", async () => {
    for (let brightness = 1; brightness <= 255; brightness++) {
      const { hand, sent } = setup(white("light.a", brightness));
      await hand.before(["light.a"])();
      // Home Assistant makes 1..255 of the percent again
      expect(Math.max(1, Math.round(Math.round((sent[0].data.brightness_pct * 255) / 100) / 2.55))).toBe(Math.max(1, Math.round(brightness / 2.55)));
    }
  });
  it("brings lamps that were the same back together", async () => {
    const { hand, sent } = setup(white("light.a"), white("light.b"), white("light.c", 200));
    await hand.before(["light.a", "light.b", "light.c"])();
    expect(sent.map((s) => s.ids)).toEqual([["light.a", "light.b"], ["light.c"]]);
  });
  it("remembers what was just done by hand, not what Home Assistant still says", async () => {
    const { hand, sent } = setup(off("light.a"));
    await hand.turn(["light.a"], true, { level: 30, tone: { h: 120, s: 40 } });
    const back = hand.before(["light.a"]);
    await hand.turn(["light.a"], false);
    await back();
    expect(sent.at(-1)!.data).toEqual({ brightness_pct: 30, hs_color: [120, 40] });
  });
  // wishOf() knows white and colour, not the white mode of colour lamps: only the brightness goes back
  it("brings a lamp back into its white mode", async () => {
    const { hand, sent } = setup(ent("light.a", "on", { supported_color_modes: ["hs", "white"], color_mode: "white", brightness: 255, hs_color: null }));
    const back = hand.before(["light.a"]);
    await hand.turn(["light.a"], true, { tone: { h: 280, s: 90 } });
    await back();
    expect(sent.at(-1)!.data.white).toBeDefined();
  });
  // wishOf() leaves out "off", so an effect chosen after the snapshot goes on running
  it("turns off an effect that was chosen afterwards", async () => {
    const { hand, sent } = setup(color);
    const back = hand.before(["light.c"]);
    await hand.turn(["light.c"], true, { effect: "candle" });
    await back();
    expect(sent.at(-1)!.data.effect).toBe("off");
  });
});

describe("what somebody else is about to do, such as a light moment", () => {
  const three = () => setup(off("light.a"), off("light.b"), off("light.c"));
  const shown = (s: ReturnType<typeof three>) => ["light.a", "light.b", "light.c"].map((id) => s.see(id).state);

  it("plays on screen lamp by lamp, without sending anything", async () => {
    const s = three();
    s.hand.expect({ "light.a": 0, "light.b": 400, "light.c": 900 }, "on", { level: 40, tone: { k: 2700 } });
    expect(shown(s)).toEqual(["on", "off", "off"]);
    expect(s.see("light.a").attributes).toMatchObject({ brightness: 102, color_temp_kelvin: 2700 });
    // the ones to come already say where they are going, the one that is there needs no saying
    expect(["light.a", "light.b", "light.c"].map((id) => s.hand.coming(id))).toEqual([undefined, "on", "on"]);
    s.changed.mockClear();
    await later(400);
    expect([shown(s), s.changed.mock.calls.length > 0]).toEqual([["on", "on", "off"], true]);
    await later(500);
    expect([shown(s), s.hand.coming("light.c"), s.sent]).toEqual([["on", "on", "on"], undefined, []]);
  });
  it("trusts each one as long as a tap, from its own start on, and draws again when that is over", async () => {
    const s = three();
    s.hand.expect({ "light.a": 0, "light.b": 2000 }, "on");
    await later(TRUST - 1);
    expect(shown(s)).toEqual(["on", "on", "off"]);
    s.changed.mockClear();
    await later(40);
    expect([shown(s), s.changed.mock.calls.length > 0]).toEqual([["off", "on", "off"], true]);
    await later(2000 - 39 - 100);
    expect(s.see("light.b").state).toBe("on");
    s.changed.mockClear();
    await later(200);
    expect([s.see("light.b").state, s.changed.mock.calls.length > 0]).toEqual(["off", true]);
  });
  it("gives way to a hand on one of them, the others go on", async () => {
    const s = three();
    s.hand.expect({ "light.a": 0, "light.b": 500, "light.c": 500 }, "on");
    void s.hand.turn(["light.b"], false);
    expect([s.hand.coming("light.b"), s.hand.coming("light.c")]).toEqual([undefined, "on"]);
    await later(500);
    expect(shown(s)).toEqual(["on", "off", "on"]);
  });
  it("gives way to a later one, and to whoever says forget it", async () => {
    const s = three();
    s.hand.expect({ "light.a": 500, "light.b": 500, "light.c": 500 }, "on");
    s.hand.expect({ "light.a": 800 }, "off");
    s.hand.forget(["light.b"]);
    expect([s.hand.coming("light.a"), s.hand.coming("light.b")]).toEqual(["off", undefined]);
    await later(600);
    expect(shown(s)).toEqual(["off", "off", "on"]);
  });
  it("takes back all of it, what was shown and what was to come, but nothing that was done since", async () => {
    const s = three();
    const back = s.hand.expect({ "light.a": 0, "light.b": 0, "light.c": 500 }, "on");
    void s.hand.turn(["light.b"], true, { level: 80 });
    back();
    expect([shown(s), s.hand.coming("light.c")]).toEqual([["off", "on", "off"], undefined]);
    await later(600);
    expect(s.see("light.c").state).toBe("off");
  });
  it("leaves out what is unavailable or unknown, also if that happens in between", async () => {
    const s = setup(ent("light.a", "unavailable"), off("light.b"));
    s.hand.expect({ "light.a": 0, "light.b": 300, "light.nowhere": 0 }, "on");
    expect([s.see("light.a").state, s.hand.coming("light.a"), s.hand.coming("light.nowhere")]).toEqual(["unavailable", undefined, undefined]);
    s.hand.over(states(ent("light.b", "unavailable")));
    await later(300);
    expect(s.hand.over(states(ent("light.b", "unavailable")))["light.b"]!.state).toBe("unavailable");
  });
});
