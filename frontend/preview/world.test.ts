import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Hand } from "../src/core/hand";
import { lampsOf, type Home } from "../src/core/home";
import { busy, lampNow, lost, roomNow, sceneNow, watched, weak } from "../src/core/live";
import { suggest } from "../src/core/model";
import { alike } from "../src/core/tone";
import { inventory, type HomeId } from "./homes";
import { World } from "./world";

beforeEach(() => { vi.useFakeTimers({ now: new Date(2026, 0, 6, 19, 0) }); vi.stubGlobal("window", globalThis); });
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

/** A command, and the moment it takes */
async function call(w: World, service: string, data: Record<string, unknown> = {}, ...ids: string[]) {
  const [domain, name] = service.split(".");
  const done = w.call(domain, name, data, ids);
  done.catch(() => {});
  await vi.advanceTimersByTimeAsync(250);
  return done;
}
const a = (w: World, id: string) => w.states[id]!.attributes;
const state = (w: World, id: string) => w.states[id]!.state;
const roomOf = (w: World, id: string) => w.home.rooms.find((r) => r.id === id)!;

/** What must hold for every light at any time */
function consistent(w: World) {
  for (const e of Object.values(w.states)) {
    if (!e?.entity_id.startsWith("light.")) continue;
    const at = e.attributes, id = e.entity_id, modes: string[] = at.supported_color_modes;
    expect(modes.length, id).toBeGreaterThan(0);
    if (e.state === "unavailable") { expect([at.color_mode, at.brightness], id).toEqual([undefined, undefined]); continue; }
    expect(["on", "off"], id).toContain(e.state);
    if (e.state === "off") {
      expect([at.color_mode, at.brightness ?? null, at.hs_color ?? null, at.color_temp_kelvin ?? null, at.effect ?? null], id).toEqual([null, null, null, null, null]);
    } else {
      expect(modes, id).toContain(at.color_mode);
      // a socket of Hue is only on or off
      if (modes.includes("onoff")) { expect([modes, at.brightness ?? null], id).toEqual([["onoff"], null]); continue; }
      expect(Number.isInteger(at.brightness) && at.brightness >= 1 && at.brightness <= 255, `${id} ${at.brightness}`).toBe(true);
      if (at.color_mode === "color_temp") expect(at.color_temp_kelvin >= at.min_color_temp_kelvin && at.color_temp_kelvin <= at.max_color_temp_kelvin, `${id} ${at.color_temp_kelvin}`).toBe(true);
      else expect(at.color_temp_kelvin ?? null, id).toBe(null);
      if (at.color_mode !== "brightness") {
        const [h, s] = at.hs_color;
        expect(h >= 0 && h < 360.001 && s >= 0 && s <= 100, `${id} ${at.hs_color}`).toBe(true);
        for (const c of at.rgb_color) expect(Number.isInteger(c) && c >= 0 && c <= 255, id).toBe(true);
        for (const c of at.xy_color) expect(c >= 0 && c <= 1, id).toBe(true);
      }
      if (at.effect_list) expect(at.effect_list, id).toContain(at.effect);
    }
    // the parts of a strip are one lamp with it
    for (const part of (at.entity_id ?? []) as string[]) expect([w.states[part]!.state, w.states[part]!.attributes.brightness], part).toEqual([e.state, at.brightness]);
  }
}

describe("a played home", () => {
  for (const id of ["house", "flat"] as const)
    for (const lang of ["en", "de"] as const)
      it(`has everything the page shows: ${id} in ${lang}`, () => {
        const w = new World(id, lang), inv = inventory(id, lang);
        expect(w.home.devices.map((d) => d.id).sort()).toEqual(inv.devices.filter((d) => d.kind !== "camera").map((d) => d.id).sort());
        expect(w.home.devices.map((d) => d.name.toLowerCase())).toEqual(w.home.devices.map((d) => d.name.toLowerCase()).sort((x, y) => x.localeCompare(y)));
        for (const entity of watched(w.home)) expect(w.states[entity], entity).toBeDefined();
        expect(lost(w.home, w.states)).toEqual([]);
        expect([w.home.name, w.home.language, w.home.started]).toEqual([inv.name, lang, true]);
        for (const r of w.home.rooms) expect(r.automatic).toBe(r.id === "hallway");
        for (const r of w.home.rooms) expect(r.tones.length).toBe(r.id === "living_room" ? 8 : 5);
        for (const d of w.home.devices) if (d.room) expect(w.home.rooms.some((r) => r.id === d.room)).toBe(true);
        expect(w.home.messages.map((m) => m.level)).toEqual(["normal"]);
        expect(w.home.day!.phase).toBe("evening");
        // everything that begins within a day, at most six
        expect(w.home.day!.next.map((n) => n.phase)).toEqual(["winddown", "night", "early", "waking", "active", "day"]);
        for (const n of w.home.day!.next) expect(Date.parse(n.at)).toBeGreaterThan(Date.now());
        expect(w.home.light!.level).toBeGreaterThan(0);
        consistent(w);
      });
  it("puts scenes into their rooms and makes groups of zones inside one room", () => {
    const house = new World("house", "en"), flat = new World("flat", "en");
    expect(house.home.rooms.flatMap((r) => r.scenes.map((s) => `${r.id} ${s.id}`))).toEqual(["living_room scene.bright", "living_room scene.cosy", "living_room scene.evening", "dining_room scene.dinner", "bedroom scene.night"]);
    expect(roomOf(house, "living_room").scenes[2]).toMatchObject({ id: "scene.evening", name: "Evening", also: ["dining_room", "kitchen"] });
    expect(roomOf(flat, "living_room").scenes).toMatchObject([{ id: "scene.movie", name: "Movie" }]);
    expect(roomOf(house, "living_room").groups.map((g) => g.name)).toEqual(["Sofa corner"]);
  });
  it("takes other settings", () => {
    const s = suggest(inventory("flat", "en"), "en");
    s.rooms[0].name = "Lounge";
    s.devices.living_tv = { room: "living_room", hidden: true };
    s.house.modes.party = true;
    const w = new World("flat", "en", s);
    expect([w.home.rooms[0].name, w.home.devices.some((d) => d.id === "living_tv"), Object.keys(w.home.modes)]).toEqual(["Lounge", false, ["holiday", "away", "party"]]);
  });
  it("takes the settings of a home that has no rooms yet, as the preview does", () => {
    const w = new World("flat", "de", suggest(inventory("empty", "de"), "de"));
    expect([w.home.rooms, w.home.devices.some((d) => d.room)]).toEqual([[], false]);
    expect(lost(w.home, w.states)).toEqual([]);
  });
  it("gives attributes as Home Assistant does", () => {
    const w = new World("house", "en");
    expect(a(w, "light.sofa_strip")).toMatchObject({ supported_color_modes: ["color_temp", "xy"], color_mode: "xy", brightness: 115, color_temp_kelvin: null, entity_id: [1, 2, 3, 4, 5].map((n) => `light.sofa_strip_segment_${n}`) });
    expect(a(w, "light.sofa_strip_segment_1").supported_color_modes).toEqual(["xy"]);
    expect(a(w, "light.reading_lamp")).toMatchObject({ color_mode: "color_temp", color_temp_kelvin: 2700, effect: "off" });
    expect(a(w, "light.reading_lamp").hs_color).toHaveLength(2);
    expect(a(w, "light.kitchen_counter")).toMatchObject({ supported_color_modes: ["brightness"], color_mode: "brightness", brightness: 179 });
    expect(a(w, "cover.living_blind")).toMatchObject({ current_position: 70, device_class: "blind", supported_features: 15 });
    expect(a(w, "climate.living_climate")).toMatchObject({ hvac_modes: ["off", "heat", "cool"], temperature: 22, current_temperature: 21.2, target_temp_step: 0.5, min_temp: 16, max_temp: 30, hvac_action: "off" });
    expect(a(w, "sensor.living_air_temperature")).toMatchObject({ unit_of_measurement: "°C", device_class: "temperature" });
    expect([a(w, "binary_sensor.front_door").device_class, a(w, "binary_sensor.living_presence").device_class, a(w, "binary_sensor.hallway_motion").device_class]).toEqual(["door", "occupancy", "motion"]);
    expect(state(w, "scene.cosy")).toBe("unknown");
    expect(state(w, "zone.home")).toBe("2");
  });
});

describe("what can be done", () => {
  it("takes a moment, then tells with new objects for what changed only", async () => {
    const w = new World("house", "en"), seen = vi.fn(), before = w.states;
    w.addEventListener("change", seen);
    const done = w.call("light", "turn_off", {}, ["light.reading_lamp"]);
    await vi.advanceTimersByTimeAsync(249);
    expect([w.states, seen.mock.calls.length]).toEqual([before, 0]);
    await vi.advanceTimersByTimeAsync(1);
    await done;
    expect(seen).toHaveBeenCalledTimes(1);
    expect(w.states).not.toBe(before);
    expect(w.states["light.reading_lamp"]).not.toBe(before["light.reading_lamp"]);
    expect(w.states["light.arc_lamp"]).toBe(before["light.arc_lamp"]);
    expect(before["light.reading_lamp"]!.state).toBe("on");
    expect(Object.isFrozen(w.states["light.reading_lamp"]!.attributes)).toBe(true);
    await call(w, "light.turn_off", {}, "light.reading_lamp");
    expect(seen).toHaveBeenCalledTimes(1); // nothing changed, nothing to tell
  });
  it("rejects what it does not know", async () => {
    const w = new World("house", "en");
    await expect(call(w, "light.explode", {}, "light.arc_lamp")).rejects.toThrow("not found");
    await expect(call(w, "lock.unlock")).rejects.toThrow("not found");
    await expect(call(w, "climate.set_temperature", { temperature: 99 }, "climate.living_climate")).rejects.toThrow("Invalid");
    await expect(w.ask({ type: "tars/save" })).rejects.toThrow("Unknown");
  });
  it("remembers brightness and colour while a lamp is off", async () => {
    const w = new World("house", "en");
    await call(w, "light.turn_on", { brightness_pct: 40, hs_color: [240, 80] }, "light.arc_lamp");
    expect([a(w, "light.arc_lamp").brightness, a(w, "light.arc_lamp").color_mode]).toEqual([102, "xy"]);
    await call(w, "light.toggle", {}, "light.arc_lamp");
    expect(state(w, "light.arc_lamp")).toBe("off");
    await call(w, "light.toggle", {}, "light.arc_lamp");
    expect([state(w, "light.arc_lamp"), a(w, "light.arc_lamp").brightness, a(w, "light.arc_lamp").color_mode]).toEqual(["on", 102, "xy"]);
    await call(w, "light.turn_on", { color_temp_kelvin: 1000, effect: "candle" }, "light.arc_lamp");
    expect([a(w, "light.arc_lamp").color_temp_kelvin, a(w, "light.arc_lamp").effect]).toEqual([2000, "candle"]);
    await call(w, "light.turn_on", { color_temp_kelvin: 3000, hs_color: [0, 100] }, "light.kitchen_counter");
    expect(a(w, "light.kitchen_counter").color_mode).toBe("brightness"); // a lamp that only dims ignores colours
    await call(w, "light.turn_on", { brightness_pct: 0 }, "light.arc_lamp");
    expect(state(w, "light.arc_lamp")).toBe("off");
  });
  it("colours a whole strip or one part of it", async () => {
    const w = new World("house", "en"), parts = [1, 2, 3, 4, 5].map((n) => `light.sofa_strip_segment_${n}`), strip = w.home.devices.find((d) => d.id === "sofa_strip")!;
    expect(strip.segments).toEqual(parts);
    expect(new Set(lampNow(strip, w.states).colors).size).toBeGreaterThan(1);
    await call(w, "light.turn_on", { hs_color: [240, 90] }, "light.sofa_strip");
    expect(lampNow(strip, w.states).colors).toHaveLength(1);
    await call(w, "light.turn_on", { hs_color: [0, 90] }, parts[2]);
    expect(new Set(lampNow(strip, w.states).colors).size).toBe(2);
    await call(w, "light.turn_off", {}, parts[0]);
    expect([state(w, "light.sofa_strip"), ...parts.map((p) => state(w, p))]).toEqual(Array(6).fill("off"));
    consistent(w);
  });
  it("sets a scene, which the room then shows until somebody changes a lamp", async () => {
    const w = new World("house", "en"), r = roomOf(w, "living_room"), lamps = lampsOf(w.home, r.id), now = () => sceneNow(r, lamps, w.states);
    await call(w, "scene.turn_on", {}, "scene.cosy");
    expect([state(w, "light.tv_strip"), a(w, "light.reading_lamp").color_temp_kelvin, a(w, "light.reading_lamp").brightness, now()]).toEqual(["off", 2200, 77, "scene.cosy"]);
    expect(Date.parse(state(w, "scene.cosy"))).toBe(Date.now());
    await vi.advanceTimersByTimeAsync(60_000);
    await call(w, "light.turn_off", {}, "light.arc_lamp");
    expect(now()).toBeUndefined();
  });
  it("switches sockets, with the power they draw, and does both at once", async () => {
    const w = new World("flat", "en");
    await call(w, "homeassistant.turn_off", {}, "switch.living_tv_plug", "light.living_ceiling");
    expect([state(w, "switch.living_tv_plug"), state(w, "sensor.living_tv_plug_power"), state(w, "light.living_ceiling")]).toEqual(["off", "0", "off"]);
    await call(w, "switch.toggle", {}, "switch.living_tv_plug");
    expect(state(w, "sensor.living_tv_plug_power")).toBe("84");
  });
  it("moves a blind over a few seconds, and stops it", async () => {
    const w = new World("flat", "en"), blind = () => [state(w, "cover.living_blind"), a(w, "cover.living_blind").current_position, a(w, "cover.living_blind").is_closed];
    const d = w.home.devices.find((x) => x.id === "living_blind")!;
    await call(w, "cover.close_cover", {}, "cover.living_blind");
    expect(blind()).toEqual(["closing", 100, false]);
    expect(busy(d, w.states)).toBe(true);
    await vi.advanceTimersByTimeAsync(3000);
    expect(blind()).toEqual(["closing", 50, false]);
    await call(w, "cover.stop_cover", {}, "cover.living_blind");
    await vi.advanceTimersByTimeAsync(3000);
    expect(blind()[0]).toBe("open");
    await call(w, "cover.set_cover_position", { position: 0 }, "cover.living_blind");
    await vi.advanceTimersByTimeAsync(6000);
    expect(blind()).toEqual(["closed", 0, true]);
    await call(w, "cover.open_cover", {}, "cover.living_blind");
    await vi.advanceTimersByTimeAsync(6000);
    expect(blind()).toEqual(["open", 100, false]);
    expect(vi.getTimerCount()).toBe(0);
  });
  it("has a blind that says wrong things about its way, and a server that knows better", async () => {
    const w = new World("house", "en"), id = "cover.living_blind", says = () => [state(w, id), a(w, id).current_position];
    expect(w.home.devices.find((x) => x.id === "living_blind")!.entities.lock).toBe("switch.living_blind_lock");
    await call(w, "cover.close_cover", {}, id);
    expect([says(), w.home.blinds.living_blind]).toEqual([["closing", 0], { from: 30, to: 100, seconds: 20, passed: 0 }]);
    await vi.advanceTimersByTimeAsync(7000);
    await call(w, "cover.stop_cover", {}, id);
    expect(w.home.blinds.living_blind.stopped).toBe(true);
    await vi.advanceTimersByTimeAsync(1000);
    expect(says()[1]).toBeGreaterThan(30);
    expect(w.home.blinds).toEqual({});
    await call(w, "switch.turn_on", {}, "switch.living_blind_lock");
    expect(state(w, "switch.living_blind_lock")).toBe("on");
  });
  it("runs the air conditioner, the television and the robot", async () => {
    const w = new World("house", "en"), ac = "climate.living_climate", tv = "media_player.living_tv", robot = "vacuum.vacuum";
    await call(w, "climate.set_hvac_mode", { hvac_mode: "heat" }, ac);
    expect([state(w, ac), a(w, ac).hvac_action]).toEqual(["heat", "heating"]);
    await call(w, "climate.set_temperature", { temperature: 19 }, ac);
    await call(w, "climate.set_fan_mode", { fan_mode: "low" }, ac);
    expect([a(w, ac).temperature, a(w, ac).hvac_action, a(w, ac).fan_mode]).toEqual([19, "idle", "low"]);
    expect([state(w, tv), a(w, tv).volume_level]).toEqual(["off", undefined]);
    await call(w, "media_player.media_play", {}, tv);
    await call(w, "media_player.volume_set", { volume_level: 0.5 }, tv);
    const title = a(w, tv).media_title;
    await call(w, "media_player.media_next_track", {}, tv);
    expect([state(w, tv), a(w, tv).volume_level, a(w, tv).media_title !== title, !!a(w, tv).media_artist]).toEqual(["playing", 0.5, true, true]);
    await call(w, "media_player.media_pause", {}, tv);
    expect(state(w, tv)).toBe("paused");
    await call(w, "vacuum.start", {}, robot);
    expect(state(w, robot)).toBe("cleaning");
    await call(w, "vacuum.pause", {}, robot);
    expect(state(w, robot)).toBe("paused");
    await call(w, "vacuum.return_to_base", {}, robot);
    expect(state(w, robot)).toBe("returning");
    await vi.advanceTimersByTimeAsync(3000);
    expect(state(w, robot)).toBe("docked");
  });
  it("changes the light of the moment with the house mode", async () => {
    const w = new World("house", "en"), evening = w.home.light;
    await call(w, "switch.turn_on", {}, "switch.tars_away");
    expect([w.home.modes.away!.on, w.home.light, state(w, "switch.tars_away")]).toEqual([true, null, "on"]);
    await call(w, "switch.turn_off", {}, "switch.tars_away");
    expect(w.home.light).toEqual(evening);
  });
  it("holds rooms and releases them", async () => {
    const w = new World("house", "en"), held = () => w.home.rooms.filter((r) => r.hold).map((r) => r.id), before: Home = w.home;
    await call(w, "tars.hold", { room: "kitchen", until: "hour" });
    expect([held(), Date.parse(roomOf(w, "kitchen").hold!) - Date.now()]).toEqual([["kitchen"], 3600_000]);
    expect(w.home).not.toBe(before);
    expect(before.rooms.some((r) => r.hold)).toBe(false);
    await call(w, "tars.hold", { room: ["hallway", "study"] });
    expect(new Date(roomOf(w, "study").hold!).getHours()).toBe(Math.floor((w.settings.house.plan.work.night % 1440) / 60));
    await call(w, "tars.release", { room: "kitchen" });
    expect(held()).toEqual(["hallway", "study"]);
    await call(w, "tars.release");
    expect(held()).toEqual([]);
  });
});

describe("what can be asked", () => {
  it("keeps the colours of a room and forgets a message that was read, as the server takes it", async () => {
    const w = new World("house", "en");
    await w.ask({ type: "tars/home/tones", room: "kitchen", tones: [{ k: 2000, used: 1 }] });
    expect(roomOf(w, "kitchen").tones).toEqual([{ k: 2000, used: 1 }]);
    await expect(w.ask({ type: "tars/home/tones", room: "attic", tones: [] })).rejects.toThrow("room");
    // `id` numbers the messages of the connection, the server would not take it
    await expect(w.ask({ type: "tars/home/dismiss", id: "message_1" })).rejects.toThrow("Which");
    await w.ask({ type: "tars/home/dismiss", message_id: "message_1" });
    expect(w.home.messages).toEqual([]);
  });
  it("calls a service over the connection too", async () => {
    const w = new World("house", "en"), done = w.ask({ type: "call_service", domain: "tars", service: "hold", service_data: { room: "kitchen" } });
    await vi.advanceTimersByTimeAsync(250);
    await done;
    expect(roomOf(w, "kitchen").hold).toBeDefined();
  });
  const request = () => ({ type: "history/history_during_period", start_time: new Date(Date.now() - 86400_000).toISOString(), entity_ids: ["sensor.living_air_temperature", "sensor.living_air_humidity", "sensor.streaming_box_power", "sensor.bathroom_air_humidity", "light.arc_lamp", "sensor.nowhere_temperature"], minimal_response: true, no_attributes: true });
  it("remembers a believable day, the same every time", async () => {
    const w = new World("house", "en"), first = await w.ask<Record<string, { s: string; lu: number; a?: object }[]>>(request());
    expect(Object.keys(first)).toEqual(["sensor.living_air_temperature", "sensor.living_air_humidity", "sensor.streaming_box_power", "sensor.bathroom_air_humidity"]);
    for (const [id, points] of Object.entries(first)) {
      expect(points.length).toBe(145);
      expect(points.at(-1)!.s).toBe(Number(state(w, id)).toFixed(id.includes("temperature") ? 1 : 0));
      expect(points[0].a).toEqual({});
      expect(points[1].a).toBeUndefined();
      for (let i = 1; i < points.length; i++) expect(points[i].lu).toBeGreaterThan(points[i - 1].lu);
      expect((points.at(-1)!.lu - points[0].lu) / 3600).toBeCloseTo(24, 5);
      for (const p of points) expect(Number.isFinite(Number(p.s))).toBe(true);
    }
    const temperatures = first["sensor.living_air_temperature"].map((p) => Number(p.s));
    expect(Math.max(...temperatures) - Math.min(...temperatures)).toBeGreaterThan(0.5);
    expect(Math.max(...temperatures) - Math.min(...temperatures)).toBeLessThan(4);
    expect(await w.ask(request())).toEqual(first);
    expect(await new World("house", "en").ask(request())).toEqual(first);
  });
  it("tells what a thermostat measured, for the line of its attribute", async () => {
    const w = new World("house", "en"), got = await w.ask<Record<string, { s: string; a: Record<string, unknown> }[]>>({ type: "history/history_during_period", entity_ids: ["climate.living_climate"], minimal_response: false, no_attributes: false });
    const points = got["climate.living_climate"];
    expect([points.length, points.at(-1)!.s, points.at(-1)!.a.current_temperature]).toEqual([145, "off", 21.2]);
  });
  it("answers only for the time that was asked", async () => {
    const w = new World("house", "en"), start = Date.now() - 3600_000;
    const got = await w.ask<Record<string, { lu: number; a: object }[]>>({ type: "history/history_during_period", start_time: new Date(start).toISOString(), entity_ids: ["sensor.living_air_temperature"] });
    const points = got["sensor.living_air_temperature"];
    expect([points.length, points[0].lu]).toEqual([7, start / 1000]);
    expect(points[3].a).toMatchObject({ device_class: "temperature" });
  });
});

describe("life and trouble", () => {
  it("moves a little by itself until told to stop", async () => {
    const w = new World("house", "en"), seen = vi.fn(), motion: string[] = [], warm = state(w, "sensor.living_air_temperature"), values = new Set([warm]);
    w.addEventListener("change", seen);
    w.addEventListener("change", () => { motion.push(state(w, "binary_sensor.hallway_motion")); values.add(state(w, "sensor.living_air_temperature")); });
    w.play();
    await vi.advanceTimersByTimeAsync(120_000);
    expect(seen).toHaveBeenCalled();
    expect(motion).toContain("on");
    expect([...values].sort()).toEqual(["21.2", "21.3"]);
    w.stop();
    seen.mockClear();
    await vi.advanceTimersByTimeAsync(120_000);
    expect(seen).not.toHaveBeenCalled();
  });
  for (const id of ["house", "flat"] as HomeId[])
    it(`shows every warning when asked: ${id}`, async () => {
      const w = new World(id, "en"), seen = vi.fn();
      w.addEventListener("change", seen);
      w.trouble();
      w.trouble();
      expect(seen).toHaveBeenCalled();
      expect(lost(w.home, w.states).map((d) => d.kind)).toEqual(["light"]);
      expect(weak(w.home, w.states)[0].left).toBe(9);
      expect(state(w, id === "house" ? "binary_sensor.front_door" : "binary_sensor.bedroom_window")).toBe("on");
      expect(w.home.messages.map((m) => m.level)).toEqual(["urgent", "normal"]);
      const gone = lost(w.home, w.states)[0];
      await call(w, "light.turn_on", {}, gone.entities.main);
      expect(state(w, gone.entities.main)).toBe("unavailable");
      consistent(w);
    });
});

describe("together with the hand", () => {
  const setup = (id: HomeId) => {
    const w = new World(id, "en"), hand = new Hand(w.call, () => {}, () => { throw new Error("failed"); });
    hand.over(w.states);
    w.addEventListener("change", () => hand.over(w.states));
    return { w, hand };
  };
  const settle = async (work: Promise<unknown>) => { await vi.advanceTimersByTimeAsync(5000); await work; };
  const strip = ["light.sofa_strip", ...[1, 2, 3, 4, 5].map((n) => `light.sofa_strip_segment_${n}`)];

  it("brings a room back as it was, with all colours of its strips", async () => {
    const { w, hand } = setup("house"), ids = [...strip, "light.reading_lamp", "light.living_spot_1", "light.arc_lamp"];
    const was = ids.map((id) => lampNow({ entities: { main: id } } as never, w.states)), back = hand.before(ids);
    await settle(hand.turn(["light.sofa_strip", "light.reading_lamp", "light.living_spot_1", "light.arc_lamp"], true, { level: 9, tone: { h: 280, s: 90 } }));
    await settle(back());
    ids.forEach((id, i) => {
      const now = lampNow({ entities: { main: id } } as never, w.states);
      expect([now.on, now.level], id).toEqual([was[i].on, was[i].level]);
      if (was[i].tone) expect(alike(now.tone!, was[i].tone!), `${id} ${JSON.stringify([was[i].tone, now.tone])}`).toBe(true);
    });
    consistent(w);
  });
  // the parts of a white strip report a colour of their own, and before() sends it back to them: the white is lost
  it("brings a strip that was white back to white", async () => {
    const { w, hand } = setup("house");
    await settle(hand.turn(["light.sofa_strip"], true, { tone: { k: 2700 } }));
    const back = hand.before(strip);
    await settle(hand.turn(["light.sofa_strip"], true, { tone: { h: 280, s: 90 } }));
    await settle(back());
    expect(a(w, "light.sofa_strip").color_mode).toBe("color_temp");
  });
  it("dims a whole room as the page does", async () => {
    const { w, hand } = setup("house");
    await settle(Promise.resolve(hand.levels("kitchen", { "light.kitchen_spot_1": 20, "light.kitchen_spot_2": 40, "light.kitchen_counter": 40 }, true)));
    expect(roomNow(w.home, w.states, roomOf(w, "kitchen")).level).toBe(33);
  });
});

describe("whatever is done", () => {
  for (const id of ["house", "flat"] as HomeId[])
    it(`every light stays consistent: ${id}`, async () => {
      let seed = id === "house" ? 3 : 4;
      const rnd = (n: number) => (seed = (seed * 48271) % 2147483647) % n, some = <T,>(list: readonly T[]) => list[rnd(list.length)], maybe = (x: Record<string, unknown>) => (rnd(3) ? {} : x);
      const w = new World(id, "en"), ids = Object.keys(w.states).filter((x) => /^(light|switch|scene|cover|climate|media_player|vacuum)\./.test(x));
      for (let i = 0; i < 1500; i++) {
        if (i === 700) w.trouble();
        const data = {
          ...maybe({ brightness_pct: rnd(101) }), ...maybe(rnd(2) ? { color_temp_kelvin: 1000 + rnd(9000) } : { hs_color: [rnd(361), rnd(101)] }), ...maybe({ effect: some(["off", "candle", "fire", "nonsense"]) }),
          hvac_mode: some(["off", "heat", "cool"]), temperature: 16 + rnd(29) / 2, fan_mode: some(["auto", "low"]), position: rnd(101), volume_level: rnd(101) / 100,
        };
        const target = some(ids), domain = target.slice(0, target.indexOf("."));
        const service = some({
          light: ["turn_on", "turn_on", "turn_on", "turn_off", "toggle"], switch: ["turn_on", "turn_off", "toggle"], scene: ["turn_on"], cover: ["open_cover", "close_cover", "stop_cover", "set_cover_position"],
          climate: ["set_temperature", "set_hvac_mode", "set_fan_mode"], media_player: ["media_play", "media_pause", "media_next_track", "volume_set", "turn_on", "turn_off"], vacuum: ["start", "pause", "return_to_base"],
        }[domain]!);
        await call(w, `${domain}.${service}`, data, target, ...(domain === "light" && !rnd(4) ? [some(ids.filter((x) => x.startsWith("light.")))] : []));
        consistent(w);
      }
      await vi.advanceTimersByTimeAsync(20_000);
      expect(vi.getTimerCount()).toBe(0);
    });
});

describe("light moments", () => {
  const living = ["sofa_strip", "tv_strip", "reading_lamp", "arc_lamp", "living_spot_1", "living_spot_2"].map((id) => `light.${id}`);
  /** by its picture: the one that `suggest()` brings along has a name of its own making */
  const find = (w: World, icon: string) => w.home.moments.find((m) => m.icon === icon)!;
  const lit = (w: World) => living.filter((id) => state(w, id) === "on");
  const dark = async (w: World) => { await call(w, "light.turn_off", {}, ...living); };
  const moment = async (w: World, message: Record<string, unknown>) => { await w.ask({ type: "tars/home/moment", ...message }); };
  const tap = (w: World, icon: string) => moment(w, { moment: find(w, icon).id });

  it("the house has three in the living room, the flat none", () => {
    const w = new World("house", "de");
    expect(w.home.moments.map((m) => [m.room, m.plays, m.icon])).toEqual([["living_room", "room", "arrive"], ["living_room", "button", "film"], ["living_room", "button", "winddown"]]);
    expect(w.home.moments.map((m) => m.name)).toEqual(["Ankommen", "Filmabend", "Ausklang"]);
    expect(w.settings.features.choreo).toBe(true);
    expect(Object.keys(find(w, "arrive").off!)).toHaveLength(6);
    expect(find(w, "film").off).toBeUndefined();
    expect(new World("flat", "en").home.moments).toEqual([]);
  });
  it("has them too when the feature is on already, as the preview's start does it", () => {
    const s = suggest(inventory("house", "en"), "en");
    s.features.choreo = true;
    expect(new World("house", "en", s).home.moments.map((m) => m.icon)).toEqual(["arrive", "film", "winddown"]);
  });
  it("plays the light of a room lamp after lamp, when `on` says so", async () => {
    const w = new World("house", "en"), starts = find(w, "arrive").on, order = Object.entries(starts).sort((a, b) => a[1] - b[1]);
    await dark(w);
    await moment(w, { room: "living_room", on: true });
    expect([lit(w), find(w, "arrive").now]).toEqual([[], true]);
    await vi.advanceTimersByTimeAsync(250 + order[0][1]);
    expect(lit(w).length).toBeGreaterThan(0);
    expect(lit(w).length).toBeLessThan(6);
    await vi.advanceTimersByTimeAsync(order.at(-1)![1]);
    expect(lit(w).map((id) => id.slice(6)).sort()).toEqual(order.map((x) => x[0]).sort());
    consistent(w);
    // and off again, all of them
    await moment(w, { room: "living_room", on: false });
    await vi.advanceTimersByTimeAsync(3000);
    expect([lit(w), find(w, "arrive").now]).toEqual([[], undefined]);
    consistent(w);
  });
  it("leaves lamps dark at night, and says so beforehand", async () => {
    vi.setSystemTime(new Date(2026, 0, 6, 2, 0));
    const w = new World("house", "en"), starts = Object.keys(find(w, "arrive").on);
    expect(w.home.day!.phase).toBe("night");
    expect(starts.length).toBeLessThan(6);
    await dark(w);
    await moment(w, { room: "living_room", on: true });
    await vi.advanceTimersByTimeAsync(5000);
    expect(lit(w).map((id) => id.slice(6)).sort()).toEqual(starts.sort());
  });
  it("switches a room without one as a whole", async () => {
    const w = new World("house", "en"), kitchen = ["light.kitchen_spot_1", "light.kitchen_spot_2", "light.kitchen_counter"];
    await moment(w, { room: "kitchen", on: false });
    await vi.advanceTimersByTimeAsync(250);
    expect(kitchen.map((id) => state(w, id))).toEqual(["off", "off", "off"]);
    await moment(w, { room: "kitchen", on: true });
    await vi.advanceTimersByTimeAsync(250);
    expect(kitchen.map((id) => state(w, id))).toEqual(["on", "on", "on"]);
    await expect(moment(w, { room: "nowhere", on: true })).rejects.toThrow("Unknown");
    await expect(moment(w, { moment: "none" })).rejects.toThrow("no such thing");
  });
  it("shows one as chosen until somebody changes one of its lamps, one lamp in one moment only", async () => {
    const w = new World("house", "en");
    await tap(w, "film");
    await vi.advanceTimersByTimeAsync(10_000);
    expect([find(w, "film").now, state(w, "light.living_spot_1"), a(w, "light.reading_lamp").color_temp_kelvin]).toEqual([true, "off", 2200]);
    await tap(w, "winddown");
    expect([find(w, "film").now, find(w, "winddown").now]).toEqual([undefined, true]);
    await call(w, "light.turn_on", { brightness_pct: 90 }, "light.reading_lamp");
    expect(find(w, "winddown").now).toBeUndefined();
    consistent(w);
  });
  it("says until when a long one runs, and takes a lamp out that a hand touches", async () => {
    const w = new World("house", "en");
    await tap(w, "winddown");
    const until = Date.parse(find(w, "winddown").until!);
    expect(until - Date.now()).toBeGreaterThan(19 * 60_000);
    await vi.advanceTimersByTimeAsync(1000);
    await call(w, "light.turn_on", { brightness_pct: 90, color_temp_kelvin: 4000 }, "light.reading_lamp");
    expect([find(w, "winddown").now, !!find(w, "winddown").until]).toEqual([undefined, true]);
    await vi.advanceTimersByTimeAsync(21 * 60_000);
    expect([state(w, "light.reading_lamp"), a(w, "light.reading_lamp").brightness, state(w, "light.arc_lamp"), find(w, "winddown").until]).toEqual(["on", 230, "off", undefined]);
    expect(vi.getTimerCount()).toBe(0);
    consistent(w);
  });
  it("says nothing of a run that was taken over as a whole", async () => {
    const w = new World("house", "en");
    await tap(w, "winddown");
    await dark(w);
    expect([find(w, "winddown").now, find(w, "winddown").until]).toEqual([undefined, undefined]);
    await vi.advanceTimersByTimeAsync(21 * 60_000);
    expect([lit(w), vi.getTimerCount()]).toEqual([[], 0]);
  });
  it("follows the settings: what was made or removed in the editor", async () => {
    const s = suggest(inventory("house", "en"), "en"), w = new World("house", "en", s);
    s.options.choreo.moments = s.options.choreo.moments.filter((m) => m.icon === "film").map((m) => ({ ...m, name: "Cinema" }));
    await dark(w);
    expect(w.home.moments.map((m) => m.name)).toEqual(["Cinema"]);
    s.options.choreo.moments = [];
    expect(new World("house", "en", structuredClone(s)).home.moments).toEqual([]);
    s.features.choreo = false;
    s.options.choreo.moments = [{ id: "x", name: "X", icon: "moment", room: "living_room", plays: "button", tracks: [], on: [], looks: { all: {} } }];
    expect(new World("house", "en", s).home.moments).toEqual([]);
  });
});
