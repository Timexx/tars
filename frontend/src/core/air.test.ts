import { describe, expect, it } from "vitest";
import type { Ctx } from "../home/ctx";
import { tipWords } from "../home/air";
import { GARDEN, airOf, allGood, outsideOf, tipOf, tipsOf, valueAt, water, waterOutside, wordOf } from "./air";
import type { Home, HomeDevice, HomeRoom } from "./home";
import type { Ent, States } from "./live";
import { say } from "./texts";

const NOW = Date.UTC(2026, 0, 5, 18, 0), ago = (minutes: number) => new Date(NOW - minutes * 60_000).toISOString();
const ent = (entity_id: string, state: string, attributes: Record<string, unknown> = {}, minutes = 0): Ent => ({ entity_id, state, attributes, last_changed: ago(minutes), last_updated: ago(minutes) });
const states = (...list: Ent[]): States => Object.fromEntries(list.map((e) => [e.entity_id, e]));
const room = (more: Partial<HomeRoom> = {}): HomeRoom => ({ id: "bath", name: "Bathroom", icon: "mdi:shower", groups: [], scenes: [], automatic: false, tones: [], ...more });
const device = (id: string, kind: HomeDevice["kind"], entities: HomeDevice["entities"]): HomeDevice => ({ id, name: id, kind, room: "bath", light: false, entities });
const SENSOR = device("air", "air", { main: "sensor.t", temperature: "sensor.t", humidity: "sensor.h" }), WINDOW = device("window", "contact", { main: "binary_sensor.w" }), HEATER = device("heater", "climate", { main: "climate.c" });
const home = (more: Partial<Home> = {}): Home => ({ name: "Demo", language: "en", started: true, admin: true, floors: [], rooms: [room()], devices: [SENSOR, WINDOW, HEATER], modes: {}, day: null, light: null, why: {}, messages: [], moments: [], roomModes: [], offer: null, timers: {}, wake: null, evening: null, blinds: {}, air: {}, band: null, outside: { temperature: "weather.home@temperature", humidity: "weather.home@humidity" }, away: null, guard: null, guests: null, ...more });
const inside = (t: number | string, h: number | string) => [ent("sensor.t", String(t), { unit_of_measurement: "°C" }), ent("sensor.h", String(h))];
const weather = (temperature?: number, humidity?: number) => ent("weather.home", "cloudy", { temperature, humidity, temperature_unit: "°C" });
const open = (minutes: number) => ent("binary_sensor.w", "on", {}, minutes), heating = ent("climate.c", "heat", { hvac_action: "heating", current_temperature: 20, temperature: 22 });
const tip = (h: Home, ...list: Ent[]) => { const s = states(...list), air = airOf(h, s, h.rooms[0])!; return tipOf(h, s, air, outsideOf(h, s), NOW)?.is; };

describe("the air of a room", () => {
  it("reads entities and attributes", () => {
    const s = states(ent("sensor.t", "21.5"), weather(4.2), ent("sensor.x", "unknown"));
    expect([valueAt(s, "sensor.t"), valueAt(s, "weather.home@temperature"), valueAt(s, "weather.home@humidity"), valueAt(s, "sensor.x"), valueAt(s, undefined)]).toEqual([21.5, 4.2, undefined, undefined, undefined]);
  });
  it("prefers a climate sensor, then any other, then what a thermostat knows", () => {
    const motion = device("motion", "motion", { main: "binary_sensor.m", temperature: "sensor.m" }), s = states(...inside(21, 50), ent("sensor.m", "25"), heating);
    expect(airOf(home({ devices: [motion, SENSOR, HEATER] }), s, room())).toMatchObject({ warm: 21, damp: 50, temperature: "sensor.t" });
    expect(airOf(home({ devices: [motion, HEATER] }), s, room())).toMatchObject({ warm: 25, temperature: "sensor.m", humidity: undefined });
    expect(airOf(home({ devices: [HEATER] }), s, room())).toMatchObject({ warm: 20, temperature: "climate.c@current_temperature" });
    expect(airOf(home({ devices: [HEATER] }), states(ent("climate.c", "off")), room())).toBeUndefined();
    expect(airOf(home({ devices: [WINDOW] }), s, room())).toBeUndefined();
  });
  it("stays in the list while its sensor is away", () => {
    expect(airOf(home(), states(...inside("unavailable", "unavailable")), room())).toMatchObject({ warm: undefined, damp: undefined, temperature: "sensor.t" });
  });
  it("reckons in Celsius, whatever is shown", () => {
    expect(airOf(home(), states(ent("sensor.t", "68", { unit_of_measurement: "°F" })), room())).toMatchObject({ warm: 68, celsius: 20 });
    expect(airOf(home({ devices: [HEATER], unit: "°F" }), states(ent("climate.c", "heat", { current_temperature: 68 })), room())!.celsius).toBe(20);
  });
  it("knows how much water air holds", () => {
    // from tables: saturated air of 20 degrees holds 17.3 g, of 0 degrees 4.8 g
    expect(water(20, 100)).toBeCloseTo(17.3, 0);
    expect(water(0, 100)).toBeCloseTo(4.85, 1);
  });
});

describe("what would help", () => {
  it("says to air a damp room when it is drier outside, though the percentage is higher there", () => expect(tip(home(), ...inside(23, 70), weather(4, 90))).toBe("damp"));
  it("warns when airing would not help", () => expect(tip(home(), ...inside(18, 70), weather(24, 65))).toBe("wet"));
  it("says to air when nothing is known about outside", () => expect(tip(home({ outside: null }), ...inside(23, 70))).toBe("damp"));
  it("is sure that airing dries only with temperature and humidity on both sides", () => {
    const sure = (h: Home, ...list: Ent[]) => { const s = states(...list), t = tipOf(h, s, airOf(h, s, h.rooms[0])!, outsideOf(h, s), NOW)!; return [t.is, t.sure]; };
    expect(sure(home(), ...inside(23, 70), weather(4, 90))).toEqual(["damp", true]);
    expect([
      sure(home(), ...inside("unavailable", 70), weather(30, 90)),
      sure(home({ devices: [device("h", "air", { main: "sensor.h", humidity: "sensor.h" })] }), ent("sensor.h", "70"), weather(30, 90)),
      sure(home(), ...inside(23, 70), weather(undefined, 90)),
      sure(home(), ...inside(23, 70), weather(4)),
      sure(home({ outside: null }), ...inside(23, 70)),
    ]).toEqual(Array(5).fill(["damp", false]));
  });
  it("says that it is drier outside only where that was reckoned", () => {
    const why = (lang: "en" | "de", ...list: Ent[]) => { const h = home(), s = states(...list), out = outsideOf(h, s), t = tipOf(h, s, airOf(h, s, h.rooms[0])!, out, NOW)!; return tipWords({ t: say(lang), lang, home: h, states: s, now: new Date(NOW) } as Ctx, t, out).why; };
    expect(why("en", ...inside(23, 70), weather(4, 90))).toContain("drier outside");
    // both values of the report are there, so the sentence may not be decided by what is known outside alone
    expect(why("en", ...inside("unavailable", 70), weather(30, 90))).toBe("70\u202f% humidity. Airing may help.");
    expect(why("de", ...inside("unavailable", 70), weather(30, 90))).toBe("70\u202f% Luftfeuchte. Lüften kann helfen.");
  });
  it("reckons the water outside from the garden only when it knows both, else from the weather report", () => {
    const report = { temperature: "weather.home@temperature", humidity: "weather.home@humidity" };
    const thermometer = home({ outside: { room: "garden", temperature: "sensor.g", report } }), both = home({ outside: { room: "garden", temperature: "sensor.g", humidity: "sensor.gh", report } });
    const g = (t: number | string) => ent("sensor.g", String(t), { unit_of_measurement: "°C" }), gh = (h: number | string) => ent("sensor.gh", String(h));
    // the report is full of water, though the garden in the sun says 21 degrees
    expect(tip(thermometer, ...inside(23, 66), g(21), weather(22, 97))).toBe("wet");
    expect(waterOutside(thermometer, states(g(21), weather(22, 97)))).toBeCloseTo(water(22, 97));
    expect(outsideOf(thermometer, states(g(21), weather(22, 97)))).toMatchObject({ warm: 21, damp: undefined });
    expect(waterOutside(both, states(g(21), gh(40), weather(22, 97)))).toBeCloseTo(water(21, 40));
    expect(waterOutside(both, states(g(21), gh("unavailable"), weather(22, 97)))).toBeCloseTo(water(22, 97));
    expect(waterOutside(both, states(g("unavailable"), gh("unavailable"), weather(22, 97)))).toBeCloseTo(water(22, 97));
    // a thermometer here and a humidity there are never put together
    expect(waterOutside(thermometer, states(g(21), weather(undefined, 97)))).toBeUndefined();
    expect(waterOutside(home({ outside: { room: "garden", temperature: "sensor.g" } }), states(g(21), weather(22, 97)))).toBeUndefined();
  });
  it("is quiet while somebody airs already, and with good air", () => {
    expect(tip(home(), ...inside(23, 70), weather(15, 60), open(3))).toBeUndefined();
    expect(tip(home(), ...inside(21, 50), weather(4, 80))).toBeUndefined();
  });
  it("heating with an open window comes first, but not for the first minutes", () => {
    expect(tip(home(), ...inside(19, 70), weather(4, 80), open(10), heating)).toBe("heat");
    expect(tip(home(), ...inside(19, 50), weather(4, 80), open(2), heating)).toBeUndefined();
    expect(tip(home(), ...inside(19, 50), weather(4, 80), open(10), ent("climate.c", "heat", { current_temperature: 23, temperature: 21 }))).toBeUndefined();
    expect(tip(home(), ...inside(19, 50), weather(4, 80), open(10), ent("climate.c", "heat", { current_temperature: 18, temperature: 21 }))).toBe("heat");
  });
  it("reminds of a window that is open for long when it is cold", () => {
    expect(tip(home(), ...inside(19, 50), weather(4, 80), open(45))).toBe("cold");
    expect(tip(home(), ...inside(19, 50), weather(18, 60), open(45))).toBeUndefined();
  });
  it("cools with fresh air, and keeps the heat out", () => {
    expect(tip(home(), ...inside(27, 50), weather(20, 60))).toBe("cool");
    expect(tip(home(), ...inside(27, 50), weather(31, 40), open(5))).toBe("shut");
    expect(tip(home(), ...inside(27, 50), weather(31, 40))).toBeUndefined();
    expect(tip(home(), ...inside(27, 50), weather(20, 60), ent("climate.c", "cool"))).toBeUndefined();
  });
  it("goes by the whole day where TARS watches the air, and by a shower", () => {
    const watched = (bad?: "damp" | "dry") => home({ band: { from: 40, to: 60 }, air: { bath: { mean: 50, bad } } });
    expect(tip(watched(), ...inside(23, 67), weather(4, 80))).toBeUndefined();
    expect(tip(watched(), ...inside(23, 82), weather(4, 80))).toBe("damp");
    expect(tip(watched("damp"), ...inside(23, 58), weather(4, 80))).toBe("damp");
    expect(tip(watched("dry"), ...inside(21, 38), weather(4, 80))).toBe("dry");
  });
  it("has nothing to say about a garden", () => expect(tip(home({ rooms: [room({ icon: GARDEN })] }), ...inside(3, 95))).toBeUndefined());
  it("puts the most important first", () => {
    const h = home({ rooms: [room({ id: "dry" }), room()], devices: [SENSOR, WINDOW, HEATER, { ...device("other", "air", { main: "sensor.o", humidity: "sensor.o" }), room: "dry" }] }), s = states(...inside(23, 70), ent("sensor.o", "20"), weather(4, 80));
    expect(tipsOf(h, s, h.rooms.map((r) => airOf(h, s, r)!), outsideOf(h, s), NOW).map((x) => [x.air.room.id, x.is])).toEqual([["bath", "damp"], ["dry", "dry"]]);
  });
});

describe("in a word", () => {
  const of = (h: Home, t: number, humidity: number | string) => airOf(h, states(...inside(t, humidity)), h.rooms[0])!;
  it("damp or dry, by the day where TARS watches", () => {
    expect([64, 65, 35, 34].map((v) => wordOf(home(), of(home(), 21, v)))).toEqual([undefined, "damp", undefined, "dry"]);
    const watched = home({ band: { from: 40, to: 60 }, air: { bath: { mean: 50 } } });
    expect(wordOf(watched, of(watched, 21, 80))).toBeUndefined();
  });
  it("good air only when all of it is known and good", () => {
    const h = home();
    expect([[21, 50], [21, 70], [15, 50], [27, 50]].map(([t, v]) => allGood(h, [of(h, t, v)]))).toEqual([true, false, false, false]);
    expect(allGood(h, [of(h, 21, "unavailable")])).toBe(false);
    expect(allGood(h, [])).toBe(false);
  });
  it("good air looks at every room something is known of, and at the shower a moment ago", () => {
    const h = home(), fine = of(h, 21, 50), thermometer = (t: number | string) => ({ ...of(h, 0, 0), damp: undefined, celsius: typeof t === "number" ? t : undefined });
    expect([9, 16, 21, 31].map((t) => allGood(h, [fine, thermometer(t)]))).toEqual([false, false, true, false]);
    expect(allGood(h, [fine, thermometer("unavailable")])).toBe(true);
    // a thermometer alone says nothing about the air
    expect(allGood(h, [thermometer(21)])).toBe(false);
    expect(allGood(h, [fine, { ...thermometer(3), room: room({ icon: GARDEN }) }])).toBe(true);
    const watched = home({ band: { from: 40, to: 60 }, air: { bath: { mean: 50 } } });
    expect([69, 70, 84].map((v) => allGood(watched, [of(watched, 23, v)]))).toEqual([true, false, false]);
  });
});
