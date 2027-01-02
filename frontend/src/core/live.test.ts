import { describe, expect, it } from "vitest";
import type { Home, HomeDevice, HomeRoom } from "./home";
import { LOW, busy, dimmed, domainOf, lampNow, lost, numberOf, roomNow, sceneNow, there, watched, weak, type Ent, type States } from "./live";
import { cssOf, rgbOf, toneCss } from "./tone";

const at = (second: number) => new Date(Date.UTC(2026, 0, 5, 18, 0, second)).toISOString();
const ent = (entity_id: string, state: string, attributes: Record<string, unknown> = {}, updated = 0): Ent => ({ entity_id, state, attributes, last_changed: at(updated), last_updated: at(updated) });
const states = (...list: Ent[]): States => Object.fromEntries(list.map((e) => [e.entity_id, e]));
const device = (id: string, more: Partial<HomeDevice> = {}): HomeDevice => ({ id, name: id, kind: "light", room: "r", light: true, entities: { main: `light.${id}` }, ...more });
const room = (more: Partial<HomeRoom> = {}): HomeRoom => ({ id: "r", name: "Room", icon: "mdi:sofa", groups: [], scenes: [], automatic: false, tones: [], ...more });
const home = (devices: HomeDevice[], more: Partial<Home> = {}): Home => ({ name: "Demo", language: "en", started: true, admin: true, floors: [], rooms: [room()], devices, modes: {}, day: null, light: null, why: {}, messages: [], moments: [], roomModes: [], offer: null, timers: {}, wake: null, evening: null, blinds: {}, air: {}, band: null, outside: null, away: null, guard: null, guests: null, ...more });
const WARM = cssOf([255, 190, 122]);

const modes = (supported_color_modes: string[], more: Record<string, unknown> = {}) => ({ supported_color_modes, ...more });
const lamp = (attributes: Record<string, unknown>, state = "on") => lampNow(device("a"), states(ent("light.a", state, attributes)));

describe("small helpers", () => {
  it("knows what is there and what is a number", () => {
    expect([there(), there(ent("sensor.a", "unavailable")), there(ent("sensor.a", "unknown")), there(ent("sensor.a", "0"))]).toEqual([false, false, false, true]);
    expect([numberOf(ent("sensor.a", "21.4")), numberOf(ent("sensor.a", "0")), numberOf(ent("sensor.a", "on")), numberOf(ent("sensor.a", "")), numberOf(ent("sensor.a", "unavailable")), numberOf()]).toEqual([21.4, 0, undefined, undefined, undefined, undefined]);
    expect(domainOf("binary_sensor.front_door")).toBe("binary_sensor");
  });
});

describe("every kind of lamp", () => {
  it("can only be on or off: 100 percent, warm, nothing to set", () => {
    expect(lamp(modes(["onoff"], { color_mode: "onoff" }))).toEqual({ on: true, reach: true, tone: undefined, level: 100, colors: [WARM], dims: false, colored: false, whites: undefined, effects: [] });
  });
  it("dims: the brightness in percent", () => {
    const l = lamp(modes(["brightness"], { color_mode: "brightness", brightness: 128 }));
    expect([l.level, l.dims, l.colored, l.tone, l.colors]).toEqual([50, true, false, undefined, [WARM]]);
    for (let b = 1; b <= 255; b++) { const level = lamp(modes(["brightness"], { color_mode: "brightness", brightness: b })).level; expect(level).toBeGreaterThanOrEqual(1); expect(level).toBeLessThanOrEqual(100); }
    expect(lamp(modes(["brightness"], { color_mode: "brightness", brightness: 255 })).level).toBe(100);
  });
  it("has warm and cold white, with its own range", () => {
    const l = lamp(modes(["color_temp"], { color_mode: "color_temp", color_temp_kelvin: 2700, brightness: 255, min_color_temp_kelvin: 2202, max_color_temp_kelvin: 6535 }));
    expect([l.tone, l.whites, l.colored, l.colors]).toEqual([{ k: 2700 }, [2202, 6535], false, [toneCss({ k: 2700 })]]);
    expect(lamp(modes(["color_temp"], { color_mode: "color_temp", color_temp_kelvin: 2700 })).whites).toEqual([2200, 6500]);
  });
  it("stays white although Home Assistant also tells a colour for it", () => {
    const l = lamp(modes(["color_temp", "xy"], { color_mode: "color_temp", color_temp_kelvin: 4000, hs_color: [26.8, 34.8], rgb_color: [255, 206, 166], brightness: 200 }));
    expect([l.tone, l.colored, l.colors]).toEqual([{ k: 4000 }, true, [toneCss({ k: 4000 })]]);
  });
  it("is warm white in the white mode of a colour lamp, whatever colour is left over", () => {
    const l = lamp(modes(["hs", "white"], { color_mode: "white", hs_color: [240, 80], brightness: 255 }));
    expect([l.tone, l.colors, l.colored, l.dims, l.level]).toEqual([undefined, [WARM], true, true, 100]);
  });
  for (const mode of ["hs", "xy", "rgb", "rgbw", "rgbww"])
    it(`shows its colour in ${mode} mode`, () => {
      const l = lamp(modes([mode], { color_mode: mode, hs_color: [240, 80], brightness: 100 }));
      expect([l.tone, l.colored, l.dims, l.whites, l.colors]).toEqual([{ h: 240, s: 80 }, true, true, undefined, [cssOf(rgbOf({ h: 240, s: 80 }))]]);
    });
  it("lists effects without the one that means none", () => {
    expect(lamp(modes(["xy"], { color_mode: "xy", hs_color: [1, 2], effect_list: ["off", "candle", "Off", "fire"] })).effects).toEqual(["candle", "fire"]);
  });
  it("is dark when off, and keeps what it can do", () => {
    const l = lamp(modes(["color_temp", "xy"], { color_mode: null, brightness: null, hs_color: null, min_color_temp_kelvin: 2000, max_color_temp_kelvin: 6500 }), "off");
    expect(l).toMatchObject({ on: false, reach: true, level: 0, tone: undefined, colors: [], dims: true, colored: true, whites: [2000, 6500] });
  });
  for (const state of ["unavailable", "unknown"])
    it(`is off and out of reach when ${state}`, () => expect(lamp(modes(["color_temp"]), state)).toMatchObject({ on: false, reach: false, level: 0, colors: [], tone: undefined }));
  it("is out of reach when Home Assistant doesn't know it", () => expect(lampNow(device("gone"), {})).toMatchObject({ on: false, reach: false, level: 0, dims: false, colored: false, colors: [] }));
  it("is a socket with a lamp in it", () => {
    const plug = device("shelf", { kind: "plug", entities: { main: "switch.shelf" } });
    expect(lampNow(plug, states(ent("switch.shelf", "on")))).toMatchObject({ on: true, reach: true, level: 100, dims: false, colored: false, colors: [WARM] });
    expect(lampNow(plug, states(ent("switch.shelf", "off")))).toMatchObject({ on: false, level: 0, colors: [] });
  });
});

describe("a strip with several colours", () => {
  const strip = device("s", { segments: ["light.s_1", "light.s_2", "light.s_3"] });
  const xy = (id: string, h: number, state = "on") => ent(id, state, modes(["xy"], { color_mode: "xy", hs_color: [h, 90], brightness: 100 }));
  const main = (state = "on") => ent("light.s", state, modes(["color_temp", "xy"], { color_mode: "xy", hs_color: [10, 90], brightness: 100 }));
  const now = (...list: Ent[]) => lampNow(strip, states(...list));
  const css = (h: number) => cssOf(rgbOf({ h, s: 90 }));

  it("is one colour while its parts look the same", () => expect(now(main(), xy("light.s_1", 10), xy("light.s_2", 10), xy("light.s_3", 10)).colors).toEqual([css(10)]));
  it("shows the colours side by side, in order, once they differ", () => expect(now(main(), xy("light.s_1", 10), xy("light.s_2", 120), xy("light.s_3", 120)).colors).toEqual([css(10), css(120), css(120)]));
  it("ignores parts that are off, missing or out of reach", () => expect(now(main(), xy("light.s_1", 10), xy("light.s_2", 120, "off"), xy("light.s_3", 240, "unavailable")).colors).toEqual([css(10)]));
  it("shows nothing while the strip is off", () => expect(now(main("off"), xy("light.s_1", 10), xy("light.s_2", 120)).colors).toEqual([]));
});

describe("a room as a whole", () => {
  const dim = (id: string, brightness: number, state = "on") => ent(`light.${id}`, state, modes(["brightness"], { color_mode: "brightness", brightness: state === "on" ? brightness : null }));
  const plug = device("p", { kind: "plug", entities: { main: "switch.p" } }), lamps = [device("a"), device("b"), device("c"), plug];
  const of = (...list: Ent[]) => roomNow(home(lamps), states(...list), room());

  it("averages the lamps that are on and can dim", () => {
    const now = of(dim("a", 255), dim("b", 51), dim("c", 0, "off"), ent("switch.p", "on"));
    expect([now.on, now.reach, now.level, now.dims, now.colors.length, now.lamps.length]).toEqual([3, 4, 60, true, 3, 4]);
  });
  it("is at 100 when only a socket is on, and at 0 when nothing is", () => {
    expect(of(dim("a", 0, "off"), ent("switch.p", "on")).level).toBe(100);
    expect([of(dim("a", 0, "off")).level, of(dim("a", 0, "off")).on, of(dim("a", 0, "off")).colors]).toEqual([0, 0, []]);
  });
  it("counts who can be reached, and offers dimming only if one of them can", () => {
    const now = of(dim("a", 0, "unavailable"), ent("switch.p", "off"));
    expect([now.reach, now.dims]).toEqual([1, false]);
    expect(of(dim("a", 0, "off")).dims).toBe(true);
  });
  it("leaves out devices of other rooms and devices that are no lamps", () => {
    const now = roomNow(home([device("a"), device("x", { room: "other" }), device("tv", { kind: "media", light: false, entities: { main: "media_player.tv" } })]), states(dim("a", 100), dim("x", 100), ent("media_player.tv", "on")), room());
    expect([now.on, now.lamps.map((l) => l.d.id)]).toEqual([1, ["a"]]);
  });
  const motion = device("m", { kind: "motion", light: false, entities: { main: "binary_sensor.m", temperature: "sensor.m_temperature" } });
  const air = device("air", { kind: "air", light: false, entities: { main: "sensor.air_temperature", temperature: "sensor.air_temperature", humidity: "sensor.air_humidity" } });
  it("believes the climate sensor rather than a sensor that is warm from itself", () => {
    const now = roomNow(home([motion, air]), states(ent("sensor.m_temperature", "27.0"), ent("sensor.air_temperature", "20.5"), ent("sensor.air_humidity", "44")), room());
    expect([now.temperature, now.humidity]).toEqual([20.5, 44]);
  });
  it("takes what there is when the climate sensor is silent", () => {
    expect(roomNow(home([air, motion]), states(ent("sensor.m_temperature", "27.0"), ent("sensor.air_temperature", "unavailable")), room()).temperature).toBe(27);
    expect(roomNow(home([device("a")]), {}, room())).toMatchObject({ temperature: undefined, humidity: undefined });
  });
});

describe("dimming several lamps together", () => {
  it("makes the average what was asked for and keeps who is brighter", () => {
    let seed = 11; const rnd = (n: number) => (seed = (seed * 48271) % 2147483647) % n;
    for (let i = 0; i < 3000; i++) {
      const levels = Array.from({ length: 1 + rnd(6) }, () => 1 + rnd(100)), to = 1 + rnd(100), got = dimmed(levels, to);
      expect(got.every((l) => Number.isInteger(l) && l >= 1 && l <= 100)).toBe(true);
      levels.forEach((a, x) => levels.forEach((b, y) => { if (a >= b) expect(got[x]).toBeGreaterThanOrEqual(got[y]); }));
      // nobody goes below 1 percent, which may lift the average a little
      expect(Math.abs(got.reduce((s, l) => s + l, 0) / got.length - to)).toBeLessThanOrEqual(1.5);
    }
  });
  it("copes with both ends and with nothing", () => {
    expect([dimmed([40, 80], 100), dimmed([40, 80], 0), dimmed([100, 100], 50), dimmed([], 50), dimmed([0, 0], 30), dimmed([50], 400)]).toEqual([[100, 100], [1, 1], [50, 50], [], [30, 30], [100]]);
  });
});

describe("the scene a room is in", () => {
  const r = room({ scenes: [{ id: "scene.cosy", name: "Cosy" }, { id: "scene.bright", name: "Bright" }] }), lamps = [device("a"), device("b")];
  const on = (id: string, second: number, state = "on") => ent(`light.${id}`, state, {}, second), scene = (id: string, second: number) => ent(`scene.${id}`, at(second));
  const of = (...list: Ent[]) => sceneNow(r, lamps, states(...list));

  it("is the one chosen last, while the lamps follow it", () => expect(of(scene("cosy", 10), scene("bright", 30), on("a", 31), on("b", 40))).toBe("scene.bright"));
  it("is none once a lamp was changed later", () => expect(of(scene("cosy", 10), on("a", 11), on("b", 60))).toBeUndefined());
  it("is none while everything is off, or before any was chosen", () => {
    expect(of(scene("cosy", 10), on("a", 11, "off"), on("b", 11, "off"))).toBeUndefined();
    expect(of(ent("scene.cosy", "unknown"), on("a", 1), on("b", 1))).toBeUndefined();
  });
  it("is the same one, whichever of several with its name was used", () => {
    const twins = room({ scenes: [{ id: "scene.cosy", name: "Cosy", twins: ["scene.cosy_2"] }, { id: "scene.bright", name: "Bright" }] });
    expect(sceneNow(twins, lamps, states(scene("cosy", 10), scene("bright", 20), scene("cosy_2", 30), on("a", 31), on("b", 31)))).toBe("scene.cosy");
    expect(watched(home([], { rooms: [twins] }))).toContain("scene.cosy_2");
  });
  it("is not upset by a lamp that dropped out later", () => expect(of(scene("cosy", 10), on("a", 11), on("b", 50, "unavailable"))).toBe("scene.cosy"));
});

describe("what is going on", () => {
  const of = (kind: HomeDevice["kind"], state: string) => busy(device("d", { kind, light: false, entities: { main: "x.d" } }), states(ent("x.d", state)));
  it("is busy only while something really happens", () => {
    const yes: [HomeDevice["kind"], string][] = [["climate", "heat"], ["climate", "cool"], ["media", "playing"], ["cover", "opening"], ["cover", "closing"], ["vacuum", "cleaning"], ["vacuum", "returning"]];
    const no: [HomeDevice["kind"], string][] = [["climate", "off"], ["climate", "unavailable"], ["climate", "unknown"], ["media", "paused"], ["media", "on"], ["cover", "open"], ["cover", "closed"], ["vacuum", "docked"], ["vacuum", "paused"], ["light", "on"], ["plug", "on"], ["contact", "on"]];
    expect(yes.map(([k, s]) => of(k, s))).toEqual(yes.map(() => true));
    expect(no.map(([k, s]) => of(k, s))).toEqual(no.map(() => false));
    expect(busy(device("d", { kind: "climate" }), {})).toBe(false);
  });
  it("lists what can't be reached: missing or unavailable, not merely silent", () => {
    const list = [device("a"), device("b"), device("c"), device("d")];
    expect(lost(home(list), states(ent("light.a", "on"), ent("light.b", "unavailable"), ent("light.c", "unknown"))).map((d) => d.id)).toEqual(["b", "d"]);
  });
  it("lists batteries, the emptiest first, without those that say nothing", () => {
    const list = ["a", "b", "c", "d", "e"].map((id) => device(id, id === "e" ? {} : { entities: { main: `light.${id}`, battery: `sensor.${id}` } }));
    const got = weak(home(list), states(ent("sensor.a", "80"), ent("sensor.b", "9"), ent("sensor.c", "unavailable"), ent("sensor.d", String(LOW))));
    expect(got.map((x) => [x.d.id, x.left])).toEqual([["b", 9], ["d", LOW], ["a", 80]]);
  });
  it("watches every entity the page shows, each once", () => {
    const strip = device("s", { segments: ["light.s_1", "light.s_2"], entities: { main: "light.s", battery: "sensor.s", lux: "sensor.s" } });
    const h = home([strip], { rooms: [room({ scenes: [{ id: "scene.cosy", name: "Cosy" }] })], modes: { away: { entity: "switch.tars_away", on: false } }, outside: { temperature: "weather.home@temperature", humidity: "weather.home@humidity" } });
    expect(watched(h).sort()).toEqual(["light.s", "light.s_1", "light.s_2", "scene.cosy", "sensor.s", "switch.tars_away", "weather.home", "zone.home"]);
    // the report beside a thermometer in the garden is what the water in the air is reckoned from
    const garden = home([], { outside: { room: "garden", temperature: "sensor.garden", report: { temperature: "weather.home@temperature", humidity: "weather.home@humidity" } } });
    expect(watched(garden).sort()).toEqual(["sensor.garden", "weather.home", "zone.home"]);
  });
});
