// A played Home Assistant for the design preview and for tests: the two invented homes, with states that look and react
// as Home Assistant 2026.12 does. Nothing is real and nothing leaves the page.
import { Shelf } from "./extras";
import { GARDEN } from "../src/core/air";
import { compose } from "../src/core/compose";
import { lightAt, type Mode } from "../src/core/curve";
import type { Home, HomeDevice, HomeMessage, HomeMoment, HomeRoom, HomeRoomMode, HomeScene, ModeName, SceneColour } from "../src/core/home";
import type { Ent, States } from "../src/core/live";
import { NATURE, PHASES, isLamp, suggest, type Device, type Inventory, type Lang, type Moment, type Phase, type Settings } from "../src/core/model";
import { lengthOf, resolve, shineOf, type Cue } from "../src/core/moment";
import { ideas } from "../src/core/room-mode";
import { say } from "../src/core/texts";
import { FIRST, alike, hsOf as wheel, rgbOf, type Place, type Rgb, type Tone } from "../src/core/tone";
import { Eyes, type Wish } from "./cameras";
import { HOMES, SUN, inventory, type HomeId } from "./homes";
import { Hosts } from "./hosts";

/** How long a command takes, how long a blind needs for its whole way, and the robot to come home. `SLOW`: the one that says
 *  wrong things about its way, as some real ones do. */
const LATENCY = 250, TRAVEL = 6000, SLOW = 20_000, HOMEWARD = 3000, LIFE = 4000;
const ASLEEP: Phase[] = ["early", "waking", "active", "day"];
const EFFECTS = ["off", "candle", "fire", "prism", "sparkle", "opal", "glisten", "sunrise"];
const FANS = ["auto", "low", "medium", "high"], HVAC = ["off", "heat", "cool"];
const SONGS: [string, string][] = [["Demo Song", "Demo Band"], ["Another Demo Song", "Demo Band"], ["Third Demo Song", "Demo Trio"]];
/** A strip that shows several colours from the start. The lamp itself tells the colour of its first part. */
const GRADIENT: [number, number][] = [[0.55, 0.4], [0.58, 0.38], [0.62, 0.35], [0.5, 0.42], [0.45, 0.41]];
const LIVING: Tone[] = [...FIRST, { k: 3200 }, { h: 265, s: 60 }, { h: 200, s: 70 }];

type Xy = [number, number];
type Data = Record<string, any>;
interface Bulb { name: string; modes: string[]; white: [number, number]; effects: string[]; features: number; parts?: string[]; of?: string; on: boolean; bri: number; mode: string; k: number; xy: Xy; effect: string; gone?: boolean }
interface Climate { mode: string; target: number; current: number; humidity: number; fan: string }
interface Media { state: "off" | "on" | "playing" | "paused"; volume: number; muted: boolean; song: number; source: string }
/** A light moment that was played: its lamps that nobody else has touched since, and what is still to come for them. */
interface Run { lamps: Set<string>; coming: Map<string, Set<ReturnType<typeof setTimeout>>>; stands: boolean; until?: number; end?: ReturnType<typeof setTimeout> }
/** From this long on, a moment says until when it runs. */
const LONG = 10_000;

/** The house shows what light moments can do: three of them in the living room. `suggest()` brings the first one along. Only
 *  once for these settings, so what is changed or removed in the editor stays that way (the mark goes along with copies). */
export function furnish(id: HomeId, inv: Inventory, s: Settings & { furnished?: boolean }, lang: Lang) {
  const room = "living_room", mine = s.options.choreo.moments;
  if (id !== "house" || s.furnished || !s.rooms.some((r) => r.id === room)) return;
  s.furnished = true;
  // somebody who has made one to tap has found the way already
  if (mine.some((m) => m.plays === "button")) return;
  const kinds = [...(mine.some((m) => m.room === room && m.plays === "room") ? [] : ["arrive" as const]), "film" as const, "calm" as const];
  s.features.choreo = true;
  // and a room mode where it helps most, and one for a party
  const first = (room: string, icon: string) => ideas(inv, s, room, say(lang)).filter((m) => m.icon === icon).map((m) => ({ ...m, id: `mode_${icon}` }));
  if (!s.roomModes.length) s.roomModes = [...first("bathroom", "bath"), ...first("kitchen", "party")];
  s.options.choreo.moments = [...mine, ...kinds.map((kind): Moment => ({ ...compose(kind, inv, s, room, say(lang)), id: `moment_${kind}` })).filter((m) => m.tracks.length)];
}

const clamp = (x: number, low: number, high: number) => Math.min(high, Math.max(low, x));
const round = (x: number, digits = 3) => Math.round(x * 10 ** digits) / 10 ** digits;

// ------------------------------------------------------------------ colours, the way color_util of Home Assistant does it

function hsOf([r, g, b]: Rgb): [number, number] {
  const max = Math.max(r, g, b), d = max - Math.min(r, g, b);
  const h = !d ? 0 : max === r ? ((g - b) / d + 6) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return [round(h * 60), round(max ? (d / max) * 100 : 0)];
}
function xyOf(rgb: Rgb): Xy {
  const [r, g, b] = rgb.map((c) => { const v = c / 255; return v > 0.04045 ? ((v + 0.055) / 1.055) ** 2.4 : v / 12.92; });
  const x = r * 0.664511 + g * 0.154324 + b * 0.162028, y = r * 0.283881 + g * 0.668433 + b * 0.047685, z = r * 0.000088 + g * 0.07231 + b * 0.986039;
  return x + y + z ? [round(x / (x + y + z)), round(y / (x + y + z))] : [0, 0];
}
function rgbOfXy([vx, vy]: Xy): Rgb {
  const y = vy || 1e-11, X = vx / y, Z = (1 - vx - y) / y;
  let c = [X * 1.656492 - 0.354851 - Z * 0.255038, -X * 0.707196 + 1.655397 + Z * 0.036152, X * 0.051713 - 0.121364 + Z * 1.01153].map((v) => Math.max(0, v <= 0.0031308 ? 12.92 * v : 1.055 * v ** (1 / 2.4) - 0.055));
  const max = Math.max(...c);
  if (max > 1) c = c.map((v) => v / max);
  return c.map((v) => Math.floor(v * 255)) as Rgb;
}

/** Same numbers for the same word, on every computer */
function random(word: string) {
  let a = 2166136261;
  for (const c of word) a = Math.imul(a ^ c.charCodeAt(0), 16777619);
  return () => { a = (a + 0x6d2b79f5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}

export class World extends EventTarget {
  states: States = {};
  home!: Home;
  readonly settings: Settings;
  private readonly inv: Inventory;
  private readonly born = Date.now();
  private draft: States = {};
  private dirty = false;
  private bulbs = new Map<string, Bulb>();
  private climates = new Map<string, Climate>();
  private players = new Map<string, Media>();
  private moving = new Map<string, ReturnType<typeof setInterval>>();
  private runs = new Map<string, Run>();
  private life?: ReturnType<typeof setInterval>;
  private ticks = 0;
  /** the invented cameras and the server's side of them */
  readonly eyes: Eyes;
  /** the examples of docs/examples */
  readonly shelf: Shelf;

  constructor(readonly id: HomeId, readonly lang: Lang, settings?: Settings, cameras: Wish = "", mine = false) {
    super();
    this.inv = inventory(id, lang);
    // it plays cameras of its own, one of each kind, see cameras.ts
    this.inv.devices = this.inv.devices.filter((d) => (d.kind as string) !== "camera");
    this.settings = settings ?? suggest(this.inv, lang);
    furnish(id, this.inv, this.settings, lang);
    this.hosts = new Hosts(this.settings, () => !!this.home?.modes.away?.on, () => { this.tell({ guests: this.settings.features.guests ? this.hosts.rooms : null }); this.publish(); });
    for (const d of this.inv.devices) this.create(d);
    for (const s of HOMES[id].scenes) this.write(`scene.${s.id}`, "unknown", { entity_id: Object.keys(s.lights).map((l) => this.mainOf(l)), id: s.id, friendly_name: s.name[lang] });
    const { location, persons, weather } = HOMES[id];
    if (weather) this.write("weather.home", "cloudy", { ...weather, temperature_unit: "°C", friendly_name: this.de("Weather", "Wetter") });
    this.write("zone.home", String(persons.length), { latitude: location.latitude, longitude: location.longitude, radius: 100, passive: false, persons: persons.map((p: any) => `person.${p.id}`), editable: true, icon: "mdi:home", friendly_name: this.inv.name });
    this.home = this.firstHome();
    this.arrange();
    for (const [mode, m] of Object.entries(this.home.modes)) this.write(m.entity, m.on ? "on" : "off", { friendly_name: `TARS ${mode}` });
    this.eyes = new Eyes(cameras, lang, this.inv, {
      home: () => this.home, states: () => this.draft, write: (id, state, attributes) => this.write(id, state, attributes),
      changed: () => this.publish(),
      quiet: () => { if (this.home.guard) this.tell({ guard: { ...this.home.guard, seen: [] } }); this.guardSays(); },
    });
    this.shelf = new Shelf(lang, () => this.draft, (id, state, attributes) => this.write(id, state, attributes), mine);
    this.clockwork();
    this.refresh();
    this.eyes.refresh();
    this.states = Object.freeze({ ...this.draft });
    this.dirty = false;
  }

  private de(en: string, de: string) { return this.lang === "de" ? de : en; }

  // ------------------------------------------------------------------ what there is

  private mainOf(id: string) {
    const d = this.inv.devices.find((x) => x.id === id)!;
    if ((d.kind as string) === "camera") return `camera.${id}`;
    if (d.kind === "plug") return `${d.hue ? "light" : "switch"}.${id}`;
    if (d.kind === "motion" || d.kind === "presence" || d.kind === "contact") return `binary_sensor.${id}`;
    if (d.kind === "air") return `sensor.${id}_temperature`;
    return `${{ light: "light", cover: "cover", climate: "climate", media: "media_player", vacuum: "vacuum", button: "event", camera: "camera" }[d.kind]}.${id}`;
  }

  private sensor(d: Device, suffix: string, value: number) {
    const [name, unit, kind] = {
      temperature: [this.de("Temperature", "Temperatur"), "°C", "temperature"], humidity: [this.de("Humidity", "Luftfeuchtigkeit"), "%", "humidity"], illuminance: [this.de("Illuminance", "Beleuchtungsstärke"), "lx", "illuminance"],
      battery: [this.de("Battery", "Batterie"), "%", "battery"], power: [this.de("Power", "Leistung"), "W", "power"],
    }[suffix]!;
    this.write(`sensor.${d.id}_${suffix}`, String(value), { state_class: "measurement", unit_of_measurement: unit, device_class: kind, friendly_name: `${d.name} ${name}` });
  }

  private create(d: Device) {
    // cameras are written by what plays them
    if ((d.kind as string) === "camera") return;
    const raw = HOMES[this.id].devices.find((x: any) => x.id === d.id), s = raw.state ?? {}, main = this.mainOf(d.id), friendly_name = d.name;
    if (d.kind === "light") {
      const can = d.can ?? "dim", hue = !!d.hue, strip = can === "gradient", effects = hue && can === "color" && /lamp|tub/.test(d.id) ? EFFECTS : !hue && d.id.endsWith("floor_lamp") ? EFFECTS : [];
      const modes = can === "dim" ? ["brightness"] : can === "temp" ? ["color_temp"] : ["color_temp", "xy"];
      const parts = strip ? Array.from({ length: raw.points ?? 5 }, (_, i) => `${main}_segment_${i + 1}`) : undefined;
      const b: Bulb = {
        name: d.name, modes, white: hue ? [can === "temp" ? 2202 : 2000, 6535] : [2000, 6500], effects, features: (hue ? 40 : 32) + (effects.length ? 4 : 0), parts,
        on: !!s.on, bri: Math.max(1, Math.round(((s.bri ?? 100) * 255) / 100)), mode: can === "dim" ? "brightness" : s.xy && modes.includes("xy") ? "xy" : "color_temp", k: s.kelvin ?? 2700, xy: s.xy ?? [0.46, 0.41], effect: "off",
      };
      b.k = clamp(b.k, ...b.white);
      if (strip && d.id.startsWith("sofa")) b.xy = GRADIENT[0];
      this.bulbs.set(main, b);
      parts?.forEach((id, i) => this.bulbs.set(id, {
        name: `${d.name} ${this.de("Gradient segment", "Verlaufssegment")} ${i + 1}`, modes: ["xy"], white: b.white, effects: [], features: 32, of: main,
        on: b.on, bri: b.bri, mode: "xy", k: b.k, xy: d.id.startsWith("sofa") ? GRADIENT[i % GRADIENT.length] : b.xy, effect: "off",
      }));
      for (const id of [main, ...(parts ?? [])]) this.shine(id);
    } else if (d.kind === "plug") {
      // Hue shows a socket as a light that is only on or off
      this.write(main, s.on ? "on" : "off", d.hue ? { supported_color_modes: ["onoff"], color_mode: s.on ? "onoff" : null, friendly_name } : { device_class: "outlet", friendly_name });
      if (d.power) this.sensor(d, "power", s.on ? s.watts ?? 0 : 0);
    } else if (d.kind === "motion" || d.kind === "presence" || d.kind === "contact") {
      const on = d.kind === "motion" ? s.motion : d.kind === "presence" ? s.occupied : s.open;
      this.write(main, on ? "on" : "off", { device_class: d.kind === "motion" ? "motion" : d.kind === "presence" ? "occupancy" : d.id.includes("door") ? "door" : "window", friendly_name });
      if (d.kind !== "contact") this.sensor(d, "illuminance", s.lux ?? 0);
      if (d.kind !== "presence") this.sensor(d, "battery", s.battery ?? 100);
    } else if (d.kind === "air") {
      this.sensor(d, "temperature", s.temperature ?? 21); this.sensor(d, "humidity", s.humidity ?? 45); this.sensor(d, "battery", s.battery ?? 100);
    } else if (d.kind === "cover") { this.blind(main, s.position ?? 100, undefined, friendly_name); if (raw.odd) this.write(`switch.${d.id}_lock`, "off", { friendly_name: this.de("Child lock", "Kindersicherung") }); }
    else if (d.kind === "climate") {
      const air = HOMES[this.id].devices.find((x: any) => x.kind === "air" && x.area === raw.area)?.state;
      this.climates.set(main, { mode: s.mode ?? "off", target: s.target ?? 21, current: s.temperature ?? air?.temperature ?? 21, humidity: s.humidity ?? air?.humidity ?? 45, fan: "auto" });
      this.conditioner(main, friendly_name);
    } else if (d.kind === "media") {
      this.players.set(main, { state: s.on ? "playing" : "off", volume: 0.25, muted: false, song: 0, source: "TV" });
      this.player(main, friendly_name);
    } else if (d.kind === "vacuum") {
      this.write(main, s.status ?? "docked", { supported_features: 4096 + 8192 + 4 + 8 + 16, friendly_name });
      this.sensor(d, "battery", s.battery ?? 100);
    } else this.write(main, "unknown", { event_types: ["initial_press", "short_release", "long_press", "long_release", "double_press"], event_type: null, device_class: "button", friendly_name });
  }

  // ------------------------------------------------------------------ from values to states

  /** A new object only if something is different, as in Home Assistant */
  private write(id: string, state: string, attributes: Data) {
    const before = this.draft[id];
    if (before && before.state === state && JSON.stringify(before.attributes) === JSON.stringify(attributes)) return;
    const now = new Date().toISOString();
    this.draft[id] = Object.freeze({ entity_id: id, state, attributes: Object.freeze(attributes), last_changed: before && before.state === state ? before.last_changed : now, last_updated: now }) as Ent;
    this.dirty = true;
  }
  private publish() {
    this.refresh();
    const seen = this.eyes.refresh();
    if (!this.dirty && !seen) return;
    this.dirty = false;
    this.states = Object.freeze({ ...this.draft });
    this.dispatchEvent(new Event("change"));
  }

  private shine(id: string) {
    const b = this.bulbs.get(id)!, temp = b.modes.includes("color_temp"), color = b.modes.includes("xy"), effects = b.effects.length > 0;
    const a: Data = {
      ...(temp ? { min_color_temp_kelvin: b.white[0], max_color_temp_kelvin: b.white[1] } : {}), ...(effects ? { effect_list: b.effects } : {}), supported_color_modes: b.modes,
    };
    if (!b.gone) {
      const mode = b.on ? b.mode : null;
      Object.assign(a, effects ? { effect: b.on ? b.effect : null } : {}, { color_mode: mode, brightness: b.on ? b.bri : null }, temp ? { color_temp_kelvin: mode === "color_temp" ? b.k : null } : {});
      if (temp || color) {
        const rgb = mode === "color_temp" ? rgbOf({ k: b.k }) : mode === "xy" ? rgbOfXy(b.xy) : null, hs = rgb && hsOf(rgb);
        Object.assign(a, { hs_color: hs, rgb_color: rgb, xy_color: mode === "xy" ? b.xy : hs && xyOf(rgbOf({ h: hs[0], s: hs[1] })) });
      }
    }
    Object.assign(a, b.parts ? { entity_id: b.parts } : {}, { friendly_name: b.name, supported_features: b.features });
    this.write(id, b.gone ? "unavailable" : b.on ? "on" : "off", a);
  }

  private blind(id: string, position: number, moving?: "opening" | "closing", name = this.draft[id]!.attributes.friendly_name) {
    this.write(id, moving ?? (position ? "open" : "closed"), { is_closed: position === 0, current_position: position, device_class: "blind", friendly_name: name, supported_features: 15 });
  }

  private conditioner(id: string, name = this.draft[id]!.attributes.friendly_name) {
    const c = this.climates.get(id)!;
    const action = c.mode === "off" ? "off" : c.mode === "heat" && c.current < c.target ? "heating" : c.mode === "cool" && c.current > c.target ? "cooling" : "idle";
    this.write(id, c.mode, {
      hvac_modes: HVAC, temperature_unit: "°C", min_temp: 16, max_temp: 30, target_temp_step: 0.5, fan_modes: FANS,
      current_temperature: c.current, temperature: c.target, current_humidity: c.humidity, fan_mode: c.fan, hvac_action: action, friendly_name: name, supported_features: 1 + 8 + 128 + 256,
    });
  }

  private player(id: string, name = this.draft[id]!.attributes.friendly_name) {
    const m = this.players.get(id)!, song = m.state === "playing" || m.state === "paused" ? SONGS[m.song] : undefined;
    this.write(id, m.state, {
      source_list: ["TV", "Streaming", "HDMI"],
      ...(m.state === "off" ? {} : { volume_level: m.volume, is_volume_muted: m.muted, ...(song ? { media_content_type: "music", media_title: song[0], media_artist: song[1] } : {}), source: m.source }),
      device_class: "tv", friendly_name: name, supported_features: 1 + 4 + 8 + 16 + 32 + 128 + 256 + 1024 + 2048 + 4096 + 16384,
    });
  }

  // ------------------------------------------------------------------ what TARS tells about the home

  private firstHome(): Home {
    const s = this.settings, rooms = new Set(s.rooms.map((r) => r.id)), lang = this.lang;
    const byName = (a: { id: string; name: string }, b: { id: string; name: string }) => a.name.toLowerCase().localeCompare(b.name.toLowerCase()) || a.id.localeCompare(b.id);
    const devices: HomeDevice[] = this.inv.devices.filter((d) => !s.devices[d.id]?.hidden).map((d): HomeDevice => {
      const room = s.devices[d.id]?.room, has = (suffix: string) => (this.draft[`sensor.${d.id}_${suffix}`] ? `sensor.${d.id}_${suffix}` : undefined), main = this.mainOf(d.id);
      const entities: HomeDevice["entities"] = { main, ...(this.draft[`switch.${d.id}_lock`] ? { lock: `switch.${d.id}_lock` } : {}) };
      for (const [role, suffix] of [["power", "power"], ["battery", "battery"], ["temperature", "temperature"], ["humidity", "humidity"], ["lux", "illuminance"]] as const) if (has(suffix)) entities[role] = has(suffix);
      if (d.kind === "motion" || d.kind === "presence") entities.occupancy = main;
      const segments = this.bulbs.get(main)?.parts;
      return { id: d.id, name: s.devices[d.id]?.name ?? d.name, kind: d.kind, ...(room && rooms.has(room) ? { room } : {}), light: isLamp(d, s), ...(s.features.timer && s.options.timer.devices.includes(d.id) ? { timer: true } : {}), ...(d.kind === "light" && d.can ? { can: d.can } : {}), entities, ...(segments ? { segments } : {}) };
    }).sort(byName);
    const placed: { room: string; scene: HomeScene }[] = HOMES[this.id].scenes.flatMap((x: any) => {
      const group = this.inv.groups.find((g) => g.id === x.group), count = Map.groupBy((group?.members ?? []).filter((m) => rooms.has(s.devices[m]?.room ?? "")), (m) => s.devices[m]!.room!);
      // the room with most of its lamps, as the server does it
      const [room, ...also] = x.area ? [x.area] : s.rooms.map((r) => r.id).filter((r) => count.has(r)).sort((a, b) => count.get(b)!.length - count.get(a)!.length);
      if (!room || !rooms.has(room)) return [];
      // a zone that leaves out lamps of the room is only a part of it
      const part = !also.length && group?.source === "hue_zone" && devices.some((d) => d.light && d.room === room && !group.members.includes(d.id));
      return [{ room, scene: { id: `scene.${x.id}`, name: x.name[lang], ...(part ? { part: group.name } : {}), ...(also.length ? { also } : {}) } }];
    });
    const list: HomeRoom[] = s.rooms.map((r) => ({
      id: r.id, name: r.name, icon: r.icon, ...(r.floor ? { floor: r.floor } : {}), groups: r.groups, scenes: placed.filter((p) => p.room === r.id).map((p) => p.scene).sort((a, b) => +!!a.part - +!!b.part || byName(a, b)), automatic: r.id === "hallway",
      tones: r.id === "living_room" ? LIVING.map((t, i) => ({ ...t, used: i + 1 })) : FIRST.map((t) => ({ ...t })),
    }));
    const modes: Home["modes"] = {};
    for (const [mode, used] of Object.entries(s.house.modes) as [ModeName, boolean][]) if (used) modes[mode] = { entity: `switch.tars_${mode}`, on: false };
    const message: HomeMessage = { id: "message_1", level: "normal", title: this.de("Recycling", "Altpapier"), message: this.de("Paper is collected tomorrow.", "Morgen wird das Altpapier abgeholt."), at: new Date(this.born - 40 * 60_000).toISOString() };
    return { name: this.inv.name, language: lang, started: true, admin: true, floors: s.floors, rooms: list, devices, modes, day: null, light: null, why: {}, messages: [message], moments: [], roomModes: [], offer: "start_page", timers: {}, wake: null, evening: null, blinds: {}, air: this.airOf(), band: s.features.climate ? { from: s.options.climate.from, to: s.options.climate.to } : null, outside: this.outside(devices), unit: "°C", away: null, guard: null, guests: s.features.guests ? [] : null };
  }

  /** As the server says it: what measures in the garden with the weather report beside it, else the report alone */
  private outside(devices: HomeDevice[]): Home["outside"] {
    const report = HOMES[this.id].weather ? { temperature: "weather.home@temperature", humidity: "weather.home@humidity" } : undefined;
    const knows = (d: HomeDevice) => +!!d.entities.temperature + +!!d.entities.humidity;
    for (const room of this.settings.rooms.filter((r) => r.icon === GARDEN)) {
      const best = devices.filter((d) => d.room === room.id).sort((a, b) => knows(b) - knows(a))[0];
      if (!best || !knows(best)) continue;
      const { temperature, humidity } = best.entities;
      return { room: room.id, ...(temperature ? { temperature } : {}), ...(humidity ? { humidity } : {}), ...(report ? { report } : {}) };
    }
    return report ?? null;
  }

  /** The mean of a day in the rooms where TARS watches the air */
  private airOf(): Home["air"] {
    const s = this.settings, { rooms, from, to } = s.options.climate;
    if (!s.features.climate) return {};
    return Object.fromEntries(rooms.flatMap((room) => {
      const d = this.inv.devices.find((x) => s.devices[x.id]?.room === room && this.draft[`sensor.${x.id}_humidity`]), mean = d ? +this.draft[`sensor.${d.id}_humidity`]!.state : NaN;
      return Number.isNaN(mean) ? [] : [[room, { mean, ...(mean > to ? { bad: "damp" as const, since: new Date(this.born).toISOString() } : mean < from ? { bad: "dry" as const, since: new Date(this.born).toISOString() } : {}) }]];
    }));
  }
  /** Everybody has left, or is back: the light goes off, and TARS begins to watch. */
  private leave(on: boolean) {
    const s = this.settings, now = new Date(), since = now.toISOString(), at = (minute: number) => new Date(now.getFullYear(), now.getMonth(), now.getDate(), 0, minute).toISOString(), { plan } = this.planOf(now);
    if (on) for (const d of this.inv.devices) if (isLamp(d, s) && this.draft[this.mainOf(d.id)]!.state === "on") { this.take([this.mainOf(d.id)]); if (this.bulbs.has(this.mainOf(d.id))) this.lamp(this.mainOf(d.id), "turn_off", {}); else this.socket(this.mainOf(d.id), false); }
    this.tell(on ? { away: { gone: true, since, ...(s.features.simulation ? { simulation: { from: at(plan.evening - 47), until: at(plan.night + 12) } } : {}) }, guard: s.features.guard ? { state: "waiting", since, seen: [] } : null } : { away: null, guard: null });
    if (!on) this.guardSays();
  }
  /** Something moved while nobody is there. */
  private sight(id: string) {
    const report = this.home.guard?.state === "watching" || !this.home.guard ? this.eyes.moves(id) : undefined;
    const g = this.home.guard, d = this.home.devices.find((x) => x.id === id), at = new Date().toISOString();
    if (!g || g.state !== "watching" || !d || !this.settings.options.guard.sensors.includes(id) || g.seen.length > 5) return;
    this.tell({ guard: { ...g, seen: [{ id: `seen_${id}_${at}`, device: id, name: d.name, room: d.room, at, until: at }, ...g.seen] } });
    const where = d.kind === "contact" ? d.name : (this.home.rooms.find((r) => r.id === d.room)?.name ?? d.name), time = new Date(at).toLocaleTimeString(this.lang === "de" ? "de-DE" : "en-GB", { hour: "2-digit", minute: "2-digit" });
    this.guardSays({ id: "message_guard", level: "urgent", title: `${d.kind === "contact" ? this.de("Opened", "Geöffnet") : this.de("Movement", "Bewegung")}: ${where}`, message: this.de(`${time}.`, `${time} Uhr.`), at, ...(report ? { report } : {}) });
  }
  private guardSays(m?: HomeMessage) { this.tell({ messages: [...(m ? [m] : []), ...this.home.messages.filter((x) => x.id !== "message_guard")] }); }
  /** What runs out by itself */
  private ends() {
    const now = Date.now(), over = Object.entries(this.home.timers).filter(([, end]) => Date.parse(end) <= now).map(([id]) => id);
    if (!over.length) return;
    this.tell({ timers: Object.fromEntries(Object.entries(this.home.timers).filter(([id]) => !over.includes(id))) });
    for (const id of over) { const main = this.mainOf(id), own = main.slice(0, main.indexOf(".")); this.act(own, "turn_off", {}, [main]); }
  }

  private on(mode: ModeName) { return !!this.home.modes[mode]?.on; }

  /** The plan of one day: its morning follows the day itself, its evening the day after it */
  private turn?: { to: "night" | "up"; day: string; minute: number };
  private planOf(date: Date, usual = false) {
    const h = this.settings.house, off = (days: number) => this.on("holiday") || h.freeDays.includes((new Date(date.getFullYear(), date.getMonth(), date.getDate() + days).getDay() + 6) % 7);
    const morning = off(0), evening = off(1), kind = (p: Phase) => ((ASLEEP.includes(p) ? morning : evening) ? "free" : "work");
    const plan = Object.fromEntries(PHASES.map((p) => [p, h.plan[kind(p)][p]])) as Record<Phase, number>;
    const skip = PHASES.filter((p) => h.skip[kind(p)].includes(p)), turn = this.turn?.day === date.toDateString() ? this.turn : undefined;
    if (turn && !usual) for (const p of PHASES.slice(0, PHASES.indexOf(turn.to === "night" ? "night" : "active") + 1)) plan[p] = Math.min(plan[p], turn.minute);
    return { plan, skip, off: (p: Phase) => (ASLEEP.includes(p) ? morning : evening) };
  }

  /** Phase, what comes next and the light for this moment */
  /** The cover picture as the server tells it. The sun of this home rises at 7 and sets at 19 o'clock. The address may choose
   *  the sky: &sky=dusk&snow=soon */
  private pictured(minute: number): Home["picture"] {
    const { picture, animals } = this.settings.look, q = new URLSearchParams(globalThis.location?.search ?? ""), up = minute >= 420 && minute < 1140, nature = (NATURE as readonly string[]).includes(picture);
    if (picture === "none") return null;
    const at = (m: number) => new Date(Date.now() + (m - minute) * 60_000).toISOString(), from = up ? 420 : minute < 420 ? -300 : 1140;
    return {
      is: picture, animals, sky: (q.get("sky") as "day" | null) ?? (minute < 380 || minute >= 1180 ? "dark" : minute < 460 || minute >= 1100 ? "dusk" : "day"),
      snow: nature ? ((q.get("snow") as "now" | null) ?? null) : null, sun: picture === "arc" ? { up, from: at(from), until: at(from + 720) } : null,
    };
  }

  private clockwork() {
    const now = new Date(), today = new Date(now.getTime() - 180 * 60_000);
    const row = [-1, 0, 1, 2].flatMap((days) => {
      const date = new Date(today.getFullYear(), today.getMonth(), today.getDate() + days), { plan, skip, off } = this.planOf(date);
      return PHASES.filter((p) => !skip.includes(p)).map((phase) => ({ phase, off: off(phase), at: new Date(date.getFullYear(), date.getMonth(), date.getDate(), 0, plan[phase]) }));
    }).sort((a, b) => a.at.getTime() - b.at.getTime());
    const i = row.findLastIndex((x) => x.at <= now), current = row[Math.max(0, i)];
    const { plan, skip } = this.planOf(today), minute = now.getHours() * 60 + now.getMinutes();
    const mode: Mode = this.on("away") ? "away" : this.on("party") ? "party" : this.on("guests") ? "guests" : this.on("holiday") ? "holiday" : "normal";
    const day = { phase: current.phase, off: current.off, next: row.slice(i + 1).filter((x) => x.at.getTime() <= now.getTime() + 86400_000).slice(0, 6).map((x) => ({ phase: x.phase, at: x.at.toISOString() })) } as NonNullable<Home["day"]>;
    // the night, or the day, before its time
    const gone = Math.floor((now.getTime() - new Date(today.getFullYear(), today.getMonth(), today.getDate()).getTime()) / 60_000), { plan: would } = this.planOf(today, true), sleeps = ["night", "early", "waking"].includes(current.phase);
    if (this.turn?.day === today.toDateString() && gone < would[this.turn.to === "night" ? "night" : "active"]) day.turned = this.turn.to;
    if (!day.turned) { if (!sleeps && gone < would.night) day.may = "night"; else if (sleeps && today.getDate() === now.getDate() && gone < would.active) day.may = "up"; }
    const light = lightAt(plan, skip, this.settings.house.curve, minute < 180 ? minute + 1440 : minute, mode, this.settings.house.dusk && !skip.includes("evening") ? SUN.set : undefined) ?? null;
    const wake = this.waking(now), evening = this.evening(now);
    // whoever looks in the evening finds its lamps on
    if (!this.lit) { this.lit = true; for (const e of evening ?? []) if (Date.parse(e.from) <= now.getTime()) for (const id of Object.keys(e.lamps)) if (this.draft[this.mainOf(id)]!.state !== "on") this.evenlit(id, true); }
    const picture = this.pictured(minute);
    if (JSON.stringify([day, light, wake, evening, picture?.sky]) === JSON.stringify([this.home.day, this.home.light, this.home.wake, this.home.evening, this.home.picture?.sky])) return;
    this.tell({ day, light, wake, evening, picture });
  }
  /** What somebody has chosen for one morning, by date. null: no light */
  private mornings: Record<string, number | null> = {};
  private waking(now: Date): Home["wake"] {
    const w = this.settings.options.wake;
    if (!this.settings.features.wake || this.on("away") || !w.room || !w.lamps.length) return null;
    const minute = now.getHours() * 60 + now.getMinutes(), name = (d: Date) => new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate())).toISOString().slice(0, 10);
    const days = Array.from({ length: 15 }, (_, i) => {
      const day = new Date(now.getFullYear(), now.getMonth(), now.getDate() + i), { plan, skip } = this.planOf(day, true), date = name(day), usual = skip.includes("waking") ? null : plan.waking;
      return { date, usual, at: date in this.mornings ? this.mornings[date] : usual };
    });
    const ahead = days.filter((_, i) => i > 0 || minute < (days[0].at ?? days[0].usual ?? 0)).slice(0, 14), next = ahead.find((d) => d.at !== null || d.usual !== null) ?? ahead[0], [y, m, d] = next.date.split("-").map(Number);
    return { room: w.room, at: new Date(y, m - 1, d, 0, next.at ?? next.usual ?? 420).toISOString(), before: w.before ?? 20, skip: next.at === null, now: false, days: ahead };
  }
  private last?: number;
  private lit = false;
  private evenlit(id: string, on: boolean) { const main = this.mainOf(id); if (this.bulbs.has(main)) this.lamp(main, on ? "turn_on" : "turn_off", on ? { brightness_pct: this.settings.options.evening.level ?? 70, color_temp_kelvin: 2700 } : {}); else this.socket(main, on); }
  /** The same for the light of the evening: until when each lamp stays on, by the day it begins and the lamp */
  private evenings: Record<string, string | null> = {};
  private evening(now: Date): Home["evening"] {
    const o = this.settings.options.evening;
    if (!this.settings.features.evening || !o.on.length) return null;
    const on = (is: "evening" | "morning", days: number) => {
      const day = new Date(now.getFullYear(), now.getMonth(), now.getDate() + days), at = (minute: number) => new Date(day.getFullYear(), day.getMonth(), day.getDate(), 0, minute).toISOString(), { plan } = this.planOf(day), m = o.morning;
      const from = is === "evening" ? (o.when === "dark" ? SUN.set : plan.evening) : m!.from, to = is === "evening" ? (o.until ? (this.settings.house.freeDays.includes(day.getDay()) ? o.until.free : o.until.work) : plan.night) : m!.until === "light" ? SUN.rise : m!.until, lamps = is === "evening" ? o.on : m!.lamps;
      return { is, from: at(from), to: at(to), most: at(is === "evening" ? to + 300 : to), ...(is === "morning" && m!.until === "light" ? { light: true } : {}), lamps: Object.fromEntries(lamps.map((id) => { const key = `${is} ${at(from)} ${id}`; return [id, key in this.evenings ? this.evenings[key] : at(to)]; })) };
    };
    const next = (is: "evening" | "morning") => [-1, 0, 1].map((d) => on(is, d)).find((e) => Math.max(Date.parse(e.to), ...Object.values(e.lamps).map((x) => (x ? Date.parse(x) : 0))) > now.getTime())!;
    return [next("evening"), ...(o.morning?.lamps.length ? [next("morning")] : [])];
  }


  private tell(change: Partial<Home>) {
    this.home = { ...this.home, ...change };
    this.dirty = true;
  }

  private until(wish?: string): string {
    const now = new Date(), what = wish ?? this.settings.house.hold;
    if (what === "hour") return new Date(now.getTime() + 3600_000).toISOString();
    const clock = /^(\d{1,2}):(\d\d)/.exec(what);
    const { plan, skip } = this.planOf(now), morning = ASLEEP.find((p) => !skip.includes(p)) ?? "early";
    if (what !== "night" && what !== "morning" && !clock) return new Date(what).toISOString();
    const minute = clock ? +clock[1] * 60 + +clock[2] : plan[what === "night" ? "night" : morning] % 1440;
    const at = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 0, minute);
    if (at <= now) at.setDate(at.getDate() + 1);
    return at.toISOString();
  }

  // ------------------------------------------------------------------ what can be done

  /** Plays one action. The answer comes when the device has done it, or with the reason why it can't. */
  readonly call = (domain: string, service: string, data: Data, entities: string[]): Promise<unknown> =>
    new Promise((done, fail) => setTimeout(() => {
      try { this.act(domain, service, data, entities); done(undefined); } catch (error) { fail(error); }
      this.publish();
    }, LATENCY));

  private act(domain: string, service: string, data: Data, entities: string[]) {
    const unknown = () => new Error(`Service ${domain}.${service} not found`);
    if (domain === "tars") {
      if (service !== "hold" && service !== "release") throw unknown();
      const named: string[] | undefined = data.room === undefined ? undefined : [data.room].flat();
      if (service === "hold" && !named) throw new Error("A hold needs a room");
      const hold = service === "hold" ? this.until(data.until) : undefined;
      this.tell({ rooms: this.home.rooms.map((r) => (named && !named.includes(r.id) ? r : { ...r, hold })).map((r) => { if (r.hold === undefined) delete r.hold; return r; }) });
      return;
    }
    const known: Record<string, string[]> = {
      light: ["turn_on", "turn_off", "toggle"], switch: ["turn_on", "turn_off", "toggle"], homeassistant: ["turn_on", "turn_off", "toggle"], scene: ["turn_on"],
      cover: ["open_cover", "close_cover", "stop_cover", "set_cover_position"], climate: ["set_temperature", "set_hvac_mode", "set_fan_mode", "turn_on", "turn_off"],
      media_player: ["media_play", "media_pause", "media_play_pause", "media_next_track", "media_previous_track", "volume_set", "turn_on", "turn_off"], vacuum: ["start", "pause", "stop", "return_to_base"],
    };
    if (!known[domain]?.includes(service)) throw unknown();
    this.check(domain, service, data);
    for (const id of entities) {
      const e = this.draft[id], own = id.slice(0, id.indexOf("."));
      if (!e || e.state === "unavailable" || (domain !== "homeassistant" && own !== domain)) continue;
      // a hand in the middle of a light moment takes the lamp out of it
      if (own === "light" || own === "switch") this.take([this.bulbs.get(id)?.of ?? id]);
      if (own === "light" && this.bulbs.has(id)) this.lamp(id, service, data);
      else if (own === "switch" || own === "light") this.socket(id, service === "toggle" ? e.state !== "on" : service === "turn_on");
      else if (own === "scene") this.scene(id);
      else if (own === "cover") this.cover(id, service, data);
      else if (own === "climate") this.climate(id, service === "toggle" ? (e.state === "off" ? "turn_on" : "turn_off") : service, data);
      else if (own === "media_player") this.media(id, service === "toggle" ? (e.state === "off" ? "turn_on" : "turn_off") : service, data);
      else if (own === "vacuum") this.vacuum(id, service);
    }
  }
  /** What Home Assistant refuses before it reaches any device */
  private check(domain: string, service: string, data: Data) {
    const inside = (x: unknown, low: number, high: number) => typeof x === "number" && x >= low && x <= high;
    const ok = service === "set_temperature" ? inside(data.temperature, 16, 30) : service === "set_hvac_mode" ? HVAC.includes(data.hvac_mode) : service === "set_fan_mode" ? FANS.includes(data.fan_mode)
      : service === "set_cover_position" ? inside(data.position, 0, 100) : service === "volume_set" ? inside(data.volume_level, 0, 1) : true;
    if (!ok || (domain === "light" && data.brightness_pct !== undefined && !inside(data.brightness_pct, 0, 100))) throw new Error(`Invalid data for ${domain}.${service}`);
  }

  private lamp(id: string, service: string, data: Data) {
    const b = this.bulbs.get(id)!, whole = b.of ?? id, main = this.bulbs.get(whole)!, all = [whole, ...(main.parts ?? [])];
    const on = service === "toggle" ? !b.on : service === "turn_on" && data.brightness_pct !== 0 && data.brightness !== 0;
    // a strip is one lamp: its parts share on, off and brightness, only the colour is their own
    for (const x of all) this.bulbs.get(x)!.on = on;
    if (on) {
      const bri = data.brightness_pct !== undefined ? Math.max(1, Math.round((data.brightness_pct * 255) / 100)) : data.brightness;
      if (bri !== undefined) for (const x of all) this.bulbs.get(x)!.bri = clamp(bri, 1, 255);
      for (const x of b.of ? [id] : all) this.paint(this.bulbs.get(x)!, data);
      if (b.of && (data.hs_color || data.xy_color || data.color_temp_kelvin)) { main.mode = "xy"; main.xy = this.bulbs.get(main.parts![0])!.xy; main.effect = "off"; }
    }
    for (const x of all) this.shine(x);
  }
  /** Colour, white and effect. What a lamp can't do is translated or left out, as Home Assistant does it. */
  private paint(b: Bulb, data: Data) {
    const color = b.modes.includes("xy"), temp = b.modes.includes("color_temp");
    const rgb: Rgb | undefined = data.hs_color ? rgbOf({ h: data.hs_color[0], s: data.hs_color[1] }) : undefined, xy: Xy | undefined = data.xy_color ?? (rgb && xyOf(rgb)), k: number | undefined = data.color_temp_kelvin;
    if (k !== undefined) {
      if (temp) { b.k = clamp(Math.round(k), ...b.white); b.mode = "color_temp"; b.effect = "off"; }
      else if (color) { b.xy = xyOf(rgbOf({ k })); b.mode = "xy"; b.effect = "off"; }
    } else if (xy) {
      if (color) { b.xy = xy; b.mode = "xy"; b.effect = "off"; }
      else if (temp) { const [x, y] = xy, n = (x - 0.332) / (0.1858 - y); b.k = clamp(Math.round(449 * n ** 3 + 3525 * n ** 2 + 6823.3 * n + 5520.33), ...b.white); }
    }
    if (data.effect !== undefined && b.effects.includes(data.effect)) b.effect = data.effect;
  }

  private socket(id: string, on: boolean) {
    const { color_mode, ...rest } = this.draft[id]!.attributes;
    this.write(id, on ? "on" : "off", color_mode === undefined ? rest : { ...rest, color_mode: on ? "onoff" : null });
    // a mode changes what TARS tells, and with it the light of the moment
    const mode = (Object.keys(this.home.modes) as ModeName[]).find((m) => this.home.modes[m]!.entity === id);
    if (mode === "guests" && on && this.on("away")) { this.write(id, "off", this.draft[id]!.attributes); return; }
    if (mode === "away" && on && this.on("guests")) this.socket(this.home.modes.guests!.entity, false);
    if (mode) { this.tell({ modes: { ...this.home.modes, [mode]: { entity: id, on } } }); if (mode === "away") this.leave(on); this.clockwork(); return; }
    const d = this.inv.devices.find((x) => this.mainOf(x.id) === id);
    if (d?.power) this.sensor(d, "power", on ? HOMES[this.id].devices.find((x: any) => x.id === d.id).state?.watts ?? 0 : 0);
  }

  /** Light that was saved here, and the order somebody has made */
  private saved = new Map<string, { scene: HomeScene; room: string; lights: Record<string, unknown> }>();
  private sorted: Record<string, { top: string[]; more: string[] }> = {};
  private deleted = new Map<string, { scene: HomeScene; room: string; lights: Record<string, unknown> }>();
  private looks(rooms: string[]) {
    return Object.fromEntries(this.home.devices.filter((d) => d.light && rooms.includes(d.room ?? "")).map((d) => { const e = this.draft[d.entities.main], a = e?.attributes ?? {}; return [d.id, { on: e?.state === "on", ...(a.brightness ? { bri: Math.max(1, Math.round(a.brightness / 2.55)) } : {}), ...(a.color_mode === "color_temp" ? { kelvin: a.color_temp_kelvin } : a.xy_color ? { xy: a.xy_color } : {}) }]; }));
  }
  /** As custom_components/tars/scenes.py does it: without an order by name, new ones of TARS above, others below. */
  private arrange() {
    const colours = (id: string): HomeScene["colors"] => {
      const all = Object.values<any>([...this.saved.values()].find((x) => x.scene.id === id)?.lights ?? this.extra.get(id) ?? HOMES[this.id].scenes.find((x: any) => `scene.${x.id}` === id)?.lights ?? {}).filter((l) => l.on).map((l): SceneColour => ({ ...(l.h !== undefined ? { h: l.h, s: l.s } : l.xy ? wheel(rgbOfXy(l.xy)) : { k: l.kelvin ?? 2700 }), l: l.bri ?? 100 }));
      return all.filter((c, i) => all.findIndex((x) => alike(x, c)) === i).slice(0, 5);
    };
    this.tell({ rooms: this.home.rooms.map((r) => {
      const own = [...this.saved].filter(([, x]) => x.room === r.id).map(([, x]) => x.scene), all = [...r.scenes.filter((x) => !x.own).map(({ more: _, ...x }) => x), ...own].sort((a, b) => +!!a.part - +!!b.part || a.name.localeCompare(b.name)), by = new Map(all.map((x) => [x.id, x])), o = this.sorted[r.id];
      const top = o ? [...o.top.filter((id) => by.has(id)), ...own.map((x) => x.id).filter((id) => !o.top.includes(id) && !o.more.includes(id))] : all.slice(0, 8).map((x) => x.id), more = all.map((x) => x.id).filter((id) => !top.includes(id));
      if (o) more.sort((a, b) => o.more.indexOf(a) - o.more.indexOf(b));
      const seen = (id: string): HomeScene => { const colors = colours(id); return { ...by.get(id)!, ...(colors?.length ? { colors } : {}) }; };
      return { ...r, scenes: [...top.map(seen), ...more.map((id) => ({ ...seen(id), more: true }))] };
    }) });
  }
  /** `&scenes=40`: so many more in the living room, to see how that looks */
  many(count: number) {
    const names = this.de("Sunset,Reading,Film,Breakfast,Concentrate,Energise,Nightlight,Dinner,Forest,Lake,Candles,Autumn,Winter morning,Cleaning,Guests,Music,Storm,First light,Meadow,Harbour", "Sonnenuntergang,Lesen,Film,Frühstück,Konzentrieren,Energie,Nachtlicht,Essen,Waldweg,See,Kerzenschein,Herbst,Wintermorgen,Putzen,Besuch,Musik,Gewitter,Erstes Licht,Wiese,Hafen").split(",");
    const first = HOMES[this.id].scenes[0], room = this.home.rooms.find((r) => r.scenes.some((x) => x.id === `scene.${first.id}`))!;
    for (let i = 0; i < count; i++) {
      const scene: HomeScene = { id: `scene.more_${i}`, name: names[i % names.length] + (i < names.length ? "" : ` ${Math.floor(i / names.length) + 1}`), ...(i % 7 === 3 ? { part: this.de("Sofa corner", "Sofaecke") } : {}) };
      room.scenes.push(scene); this.write(scene.id, "unknown", { friendly_name: scene.name }); this.extra.set(scene.id, Object.fromEntries(Object.keys(first.lights).map((id, n) => [id, { on: true, bri: 25 + ((i * 17 + n * 9) % 70), ...(i % 3 === 0 ? { kelvin: 2200 + ((i * 700 + n * 300) % 3600) } : { h: (i * 47 + n * 16) % 360, s: 55 + (i % 4) * 12 }) }])));
    }
    this.arrange(); this.publish();
  }
  private extra = new Map<string, Record<string, unknown>>();
  private scenes(m: Data): unknown {
    const what = m.type.slice("tars/home/scenes/".length);
    if (what === "sort") { this.sorted[m.room] = { top: m.top, more: m.more }; this.arrange(); return null; }
    if (what === "save") {
      const own = `own_${this.saved.size + this.deleted.size + 1}`, id = `scene.tars_${own}`, lights = this.looks([m.room, ...m.with]);
      this.saved.set(own, { room: m.room, lights, scene: { id, name: m.name, own, ...(m.with.length ? { also: m.with } : {}) } });
      this.write(id, "unknown", { friendly_name: m.name }); this.arrange();
      return { scene: own };
    }
    const was = this.saved.get(m.scene) ?? this.deleted.get(m.scene);
    if (!was) throw new Error("There is no such thing right now");
    if (m.do === "delete") { this.saved.delete(m.scene); this.deleted.set(m.scene, was); }
    else if (m.do === "back") { this.deleted.delete(m.scene); this.saved.set(m.scene, was); }
    else this.saved.set(m.scene, m.do === "light" ? { ...was, lights: this.looks([was.room, ...(was.scene.also ?? [])]) } : { ...was, scene: { ...was.scene, name: m.name } });
    this.arrange();
    return null;
  }

  private scene(id: string) {
    const own = [...this.saved.values()].find((x) => x.scene.id === id)?.lights ?? this.extra.get(id), scene = own ? { lights: own } : HOMES[this.id].scenes.find((x: any) => `scene.${x.id}` === id);
    for (const [device, s] of Object.entries<any>(scene.lights)) {
      const main = this.mainOf(device);
      if (this.draft[main]?.state === "unavailable") continue;
      this.take([main]);
      if (!this.bulbs.has(main)) this.socket(main, !!s.on);
      else this.lamp(main, s.on ? "turn_on" : "turn_off", { ...(s.bri !== undefined ? { brightness_pct: s.bri } : {}), ...(s.kelvin ? { color_temp_kelvin: s.kelvin } : {}), ...(s.xy ? { xy_color: s.xy } : {}), effect: "off" });
    }
    this.write(id, new Date().toISOString(), this.draft[id]!.attributes);
  }

  /** One that tells its target at once, and takes the wrong way for the right one when it is sent elsewhere in the middle. */
  private odd = new Map<string, { from: number; to: number; at: number }>();
  private oddly(id: string, service: string, data: Data) {
    const told = this.draft[id]!.attributes.current_position as number, run = this.odd.get(id), now = Date.now();
    const is = run ? run.from + (run.to - run.from) * Math.min(1, Math.max(0, (now - run.at) / Math.max(1, (Math.abs(run.to - run.from) / 100) * SLOW))) : told;
    clearInterval(this.moving.get(id));
    const device = id.slice("cover.".length), tells = (run?: Home["blinds"][string]) => { const { [device]: _, ...others } = this.home.blinds; this.tell({ blinds: run ? { ...others, [device]: run } : others }); };
    if (service === "stop_cover") { this.odd.delete(id); tells({ from: 100 - is, to: 100 - is, seconds: SLOW / 1000, passed: 0, stopped: true }); this.moving.set(id, setTimeout(() => { this.blind(id, Math.round(is)); this.publish(); tells(); }, 900)); return; }
    const to = service === "open_cover" ? 100 : service === "close_cover" ? 0 : Math.round(data.position);
    this.odd.set(id, { from: is, to, at: now + 300 });
    tells({ from: 100 - is, to: 100 - to, seconds: SLOW / 1000, passed: 0 });
    this.blind(id, to, to > told ? "opening" : "closing");
    this.moving.set(id, setTimeout(() => { this.odd.delete(id); this.blind(id, to); this.publish(); tells(); }, 300 + (Math.abs(to - is) / 100) * SLOW + 400));
  }
  private cover(id: string, service: string, data: Data) {
    if (this.draft[`switch.${id.slice("cover.".length)}_lock`]) return this.oddly(id, service, data);
    const at = () => this.draft[id]!.attributes.current_position as number;
    const halt = () => { clearInterval(this.moving.get(id)); this.moving.delete(id); };
    halt();
    if (service === "stop_cover") return this.blind(id, at());
    const goal = service === "open_cover" ? 100 : service === "close_cover" ? 0 : Math.round(data.position);
    if (goal === at()) return this.blind(id, goal);
    const way = goal > at() ? "opening" : "closing";
    this.blind(id, at(), way);
    this.moving.set(id, setInterval(() => {
      const next = way === "opening" ? Math.min(goal, at() + 5) : Math.max(goal, at() - 5);
      if (next === goal) halt();
      this.blind(id, next, next === goal ? undefined : way);
      this.publish();
    }, TRAVEL / 20));
  }

  private climate(id: string, service: string, data: Data) {
    const c = this.climates.get(id)!;
    if (service === "set_temperature") { c.target = data.temperature; if (data.hvac_mode) c.mode = data.hvac_mode; }
    else if (service === "set_hvac_mode") c.mode = data.hvac_mode;
    else if (service === "set_fan_mode") c.fan = data.fan_mode;
    else c.mode = service === "turn_on" ? "cool" : "off";
    this.conditioner(id);
  }

  private media(id: string, service: string, data: Data) {
    const m = this.players.get(id)!;
    if (service === "turn_on") { if (m.state === "off") m.state = "on"; }
    else if (service === "turn_off") m.state = "off";
    else if (service === "volume_set") m.volume = data.volume_level;
    else if (service === "media_play") m.state = "playing";
    else if (service === "media_pause") m.state = "paused";
    else if (service === "media_play_pause") m.state = m.state === "playing" ? "paused" : "playing";
    else m.song = (m.song + (service === "media_next_track" ? 1 : SONGS.length - 1)) % SONGS.length;
    this.player(id);
  }

  private vacuum(id: string, service: string) {
    const set = (state: string) => this.write(id, state, this.draft[id]!.attributes);
    set({ start: "cleaning", pause: "paused", stop: "idle", return_to_base: "returning" }[service]!);
    if (service === "return_to_base") setTimeout(() => { if (this.draft[id]!.state === "returning") { set("docked"); this.publish(); } }, HOMEWARD);
  }

  // ------------------------------------------------------------------ light moments

  private moments(): Moment[] {
    const s = this.settings;
    return s.features.choreo ? s.options.choreo.moments.filter((m) => s.rooms.some((r) => r.id === m.room)) : [];
  }
  /** What each lamp of a moment does, now, at this time of the day. Lamps that are gone are left out. */
  private cues(m: Moment, on: boolean): Cue[] {
    const here = new Set(this.home.devices.filter((d) => d.light && d.room && (m.plays !== "room" || d.room === m.room)).map((d) => d.id));
    return resolve(m, on, this.home.day?.phase, this.home.light ?? { level: 60, kelvin: 2700 }).filter((c) => here.has(c.lamp));
  }
  /** What `tars/home` tells about them, those that are the light of a room first */
  private momentsNow(): HomeMoment[] {
    const starts = (cues: Cue[]) => Object.fromEntries([...cues].reverse().map((c) => [c.lamp, c.at]));
    return this.moments().flatMap((m): HomeMoment[] => {
      const on = this.cues(m, true), run = this.runs.get(m.id), room = m.plays === "room";
      if (!on.length) return [];
      const stands = !!run?.stands && (run.coming.size > 0 || [...run.lamps].some((id) => this.draft[id]!.state === "on"));
      return [{
        id: m.id, name: m.name, icon: m.icon, room: m.room, plays: m.plays,
        // for the light of a room: who lights up and when, so that the screen can play along
        on: starts(room ? on.filter((c) => c.on) : on), ...(room ? { off: starts(this.cues(m, false)) } : {}),
        ...(room ? {} : { colors: ((last) => (last.length ? last : on.filter((c) => c.on)))([...new Map(on.map((c) => [c.lamp, c])).values()].filter((c) => c.on)).map((c): SceneColour => ({ ...(c.rgb ? wheel(c.rgb) : { k: c.kelvin ?? 2700 }), l: Math.round(c.level ?? 100) })).filter((c, i, all) => all.findIndex((x) => alike(x, c)) === i).slice(0, 5) }),
        ...(stands ? { now: true } : {}), ...(run?.until && run.until > Date.now() ? { until: new Date(run.until).toISOString() } : {}),
      }];
    }).sort((a, b) => +(b.plays === "room") - +(a.plays === "room"));
  }
  private refresh() {
    const moments = this.momentsNow();
    if (JSON.stringify(moments) !== JSON.stringify(this.home.moments)) this.tell({ moments });
    const roomModes = this.roomModesNow();
    if (JSON.stringify(roomModes) !== JSON.stringify(this.home.roomModes)) this.tell({ roomModes });
  }
  // ------------------------------------------------------------------ room modes

  /** Which mode is on in a room, and since when */
  private readonly spells = new Map<string, { mode: string; since: string }>();
  private roomModesNow(): HomeRoomMode[] {
    const here = new Map(this.home.devices.filter((d) => d.light).map((d) => [d.id, d.room]));
    return this.settings.roomModes.flatMap((m): HomeRoomMode[] => {
      const light = Object.fromEntries(Object.entries(m.light).filter(([lamp]) => here.get(lamp) === m.room)), now = this.spells.get(m.room);
      return Object.keys(light).length ? [{ ...m, light, candle: m.candle.filter((lamp) => lamp in light), entity: `switch.tars_${m.id}`, ...(now?.mode === m.id ? { on: now.since } : {}) }] : [];
    });
  }
  /** `tars/home/mode`: the light of a mode, and afterwards the light of the day for whoever ended it */
  private roomMode(m: Data) {
    const mode = this.home.roomModes.find((x) => x.id === m.mode);
    if (!mode || (!m.on && !mode.on)) throw new Error("There is no such thing right now");
    const glow = this.home.light ?? { level: 60, kelvin: 2700 }, lamps = Object.keys(mode.light);
    if (m.on) this.spells.set(mode.room, { mode: mode.id, since: new Date().toISOString() }); else this.spells.delete(mode.room);
    this.take(lamps.map((id) => this.mainOf(id)));
    setTimeout(() => {
      for (const lamp of lamps) {
        const shine = shineOf(mode.light[lamp], glow);
        this.cue(this.mainOf(lamp), { lamp, at: 0, len: 0, ...(m.on ? shine : { on: true, level: glow.level, kelvin: glow.kelvin }) });
        if (m.on && mode.candle.includes(lamp)) this.lamp(this.mainOf(lamp), "turn_on", { effect: "candle" });
      }
      this.publish();
    }, LATENCY);
  }
  /** These lamps belong to whoever asks now. */
  private take(ids: string[]) {
    for (const [key, run] of this.runs) for (const id of ids) {
      if (!run.lamps.delete(id)) continue;
      run.coming.get(id)?.forEach(clearTimeout); run.coming.delete(id);
      run.stands = false;
      if (!run.lamps.size) { clearTimeout(run.end); this.runs.delete(key); }
    }
  }
  private perform(key: string, cues: Cue[], stands: boolean) {
    const lamps = cues.map((c) => ({ c, id: this.mainOf(c.lamp) })).filter((x) => this.draft[x.id]!.state !== "unavailable");
    this.take(lamps.map((x) => x.id));
    if (!lamps.length) return;
    const length = lengthOf(cues), run: Run = { lamps: new Set(lamps.map((x) => x.id)), coming: new Map(), stands };
    this.runs.set(key, run);
    for (const { c, id } of lamps) {
      const mine = run.coming.get(id) ?? new Set();
      const timer = setTimeout(() => {
        mine.delete(timer);
        if (!mine.size) run.coming.delete(id);
        this.cue(id, c);
        this.publish();
      }, LATENCY + c.at);
      run.coming.set(id, mine.add(timer));
    }
    if (length > LONG) {
      run.until = Date.now() + length;
      run.end = setTimeout(() => this.publish(), length + LATENCY);
    }
  }
  private cue(id: string, c: Cue) {
    if (this.draft[id]!.state === "unavailable") return;
    if (!this.bulbs.has(id)) return this.socket(id, c.on);
    this.lamp(id, c.on ? "turn_on" : "turn_off", c.on ? { brightness_pct: c.level, ...(c.rgb ? { hs_color: hsOf(c.rgb) } : c.kelvin ? { color_temp_kelvin: c.kelvin } : {}), effect: "off" } : {});
  }
  /** `tars/home/moment`: one moment, or the light of a room */
  private moment(m: Data) {
    if (m.moment !== undefined) {
      const one = this.moments().find((x) => x.id === m.moment);
      if (!one) throw new Error("There is no such thing right now");
      return this.perform(one.id, this.cues(one, true), true);
    }
    const room = this.home.rooms.find((r) => r.id === m.room), on = !!m.on;
    if (!room) throw new Error("Unknown room");
    const way = this.moments().find((x) => x.plays === "room" && x.room === room.id), cues = way ? this.cues(way, on) : [];
    if (way && cues.length) this.perform(way.id, cues, on);
    // without a moment all its lamps, and going off also those the moment does not know of
    if (cues.length && on) return;
    const rest = this.home.devices.filter((d) => d.light && d.room === room.id && !cues.some((c) => c.lamp === d.id)).map((d) => this.mainOf(d.id));
    const light = this.home.light;
    if (rest.length) void this.call("homeassistant", on ? "turn_on" : "turn_off", on && light ? { brightness_pct: light.level, color_temp_kelvin: light.kelvin } : {}, rest);
  }

  /** Everybody is out and TARS is watching already, for looking at it without waiting. */
  /** a proposal of an AI waits, or it has been answered */
  waits(on: boolean) { const offer = on ? "proposal" as const : null; if (this.home.offer !== offer) this.tell({ offer }); }
  away() {
    const mode = this.home.modes.away;
    if (mode) { this.tell({ modes: { ...this.home.modes, away: { ...mode, on: true } } }); this.write(mode.entity, "on", this.draft[mode.entity]!.attributes); }
    this.leave(true);
    if (this.home.guard) this.tell({ guard: { ...this.home.guard, state: "watching", since: new Date(Date.now() - 25 * 60_000).toISOString() } });
    this.publish();
  }
  /** What is listened to over the connection */
  readonly listen = <T,>(callback: (event: T) => void, message: { type: string; [key: string]: unknown }) => (message.type === "tars/extras" ? this.shelf.listen(callback as never) : this.eyes.listen(callback, message));

  // ------------------------------------------------------------------ what can be asked

  /** The questions of the interface over the signed-in connection */
  readonly ask = <T,>(message: { type: string; [key: string]: unknown }): Promise<T> => {
    const m = message as Data;
    if (m.type === "call_service") return this.call(m.domain, m.service, m.service_data ?? {}, [m.target?.entity_id ?? m.service_data?.entity_id ?? []].flat()).then(() => ({ context: {} }) as T);
    try { const answer = this.answer(message) as T; this.publish(); return Promise.resolve(answer); } catch (error) { return Promise.reject(error); }
  };
  /** Who is staying here, for those who may invite. */
  readonly hosts: Hosts;
  private answer(m: Data): unknown {
    if (typeof m.type === "string" && /^(tars\/camera|camera)\//.test(m.type)) return this.eyes.ask(m);
    if (typeof m.type === "string" && m.type.startsWith("tars/guests/")) return this.hosts.ask(m as { type: string });
    if (typeof m.type === "string" && m.type.startsWith("tars/extras/")) return this.shelf.ask(m);
    if (m.type === "tars/home/moment") { this.moment(m); return null; }
    if (typeof m.type === "string" && m.type.startsWith("tars/home/scenes/")) return this.scenes(m);
    if (m.type === "tars/home/mode") { this.roomMode(m); this.refresh(); return null; }
    if (m.type === "tars/home/tones") {
      const room = this.home.rooms.find((r) => r.id === m.room), tones = m.tones as Place[] | undefined;
      if (!room || !Array.isArray(tones) || tones.length > 8) throw new Error("Unknown room or no row of colours");
      this.tell({ rooms: this.home.rooms.map((r) => (r === room ? { ...r, tones } : r)) });
      return null;
    }
    if (m.type === "tars/home/timer") {
      const d = this.home.devices.find((x) => x.id === m.device), { [m.device as string]: _, ...rest } = this.home.timers;
      if (!d?.timer || (m.minutes !== null && !(m.minutes >= 1 && m.minutes <= 720))) throw new Error("There is no such thing right now");
      this.tell({ timers: m.minutes === null ? rest : { ...rest, [d.id]: new Date(Date.now() + m.minutes * 60_000).toISOString() } });
      return null;
    }
    if (m.type === "tars/start_page") { this.tell({ offer: null }); return { on: m.on, asked: true }; }
    if (m.type === "tars/home/day") {
      const now = new Date(), today = new Date(now.getTime() - 180 * 60_000);
      this.turn = m.to === "plan" ? undefined : { to: m.to as "night", day: today.toDateString(), minute: now.getHours() * 60 + now.getMinutes() + (now.getDate() === today.getDate() ? 0 : 1440) };
      this.clockwork();
      return null;
    }
    if (m.type === "tars/home/wake") {
      const w = this.home.wake, date = (m.date as string | undefined) ?? (w && w.days.find((d) => d.at !== null || d.usual !== null)?.date), day = w?.days.find((d) => d.date === date);
      if (!day) throw new Error("There is no such thing right now");
      const at = "skip" in m ? (m.skip ? null : "usual") : (m.at as number | null | "usual");
      if (at === "usual") { if ("skip" in m && day.usual === null) this.mornings[day.date] = this.last ?? 420; else delete this.mornings[day.date]; } else { if (day.at !== null) this.last = day.at; this.mornings[day.date] = at; }
      this.clockwork();
      return null;
    }
    if (m.type === "tars/home/evening") {
      const e = this.home.evening?.find((x) => x.is === m.is), lamps = m.lamps as string[], now = Date.now();
      if (!e || !lamps.every((id) => id in e.lamps)) throw new Error("There is no such thing right now");
      for (const id of lamps) {
        const key = `${e.is} ${e.from} ${id}`;
        if (m.to === "usual") delete this.evenings[key]; else this.evenings[key] = m.to as string | null;
        if (Date.parse(e.from) <= now) this.evenlit(id, m.to !== null);
      }
      this.clockwork();
      return null;
    }
    if (m.type === "tars/home/guard") {
      if (!this.home.guard) throw new Error("There is no such thing right now");
      this.tell({ guard: { ...this.home.guard, ...(m.do === "good" ? { state: "waiting", since: new Date().toISOString() } : {}), seen: [] } }); this.guardSays();
      // "All good" and "Empty the list" tick off everything the cameras reported, too
      if (this.eyes.now?.openCount) this.eyes.ask({ type: "tars/camera/done", on: true });
      return null;
    }
    if (m.type === "tars/home/dismiss") {
      // `message_id`, not `id`: that one numbers the messages of the connection itself
      if (typeof m.message_id !== "string") throw new Error("Which message?");
      this.tell({ messages: this.home.messages.filter((x) => x.id !== m.message_id) });
      return null;
    }
    if (m.type === "history/history_during_period" && Array.isArray(m.entity_ids)) {
      const start = m.start_time ? Date.parse(m.start_time) : this.born - 86400_000, end = m.end_time ? Date.parse(m.end_time) : Date.now();
      return Object.fromEntries((m.entity_ids as string[]).flatMap((id) => {
        const all = this.was(id, start, end), from = all.findLastIndex((p) => p.at <= start), points = all.slice(Math.max(0, from)).filter((p) => p.at <= end);
        if (!points.length) return [];
        const a = m.no_attributes ? {} : this.draft[id]?.attributes ?? {};
        return [[id, points.map((p, i) => ({ s: p.s, lu: Math.max(p.at, start) / 1000, ...(i === 0 || !m.minimal_response ? { a: m.no_attributes ? a : { ...a, ...p.a } } : {}) }))]];
      }));
    }
    if (m.type === "recorder/statistics_during_period" && Array.isArray(m.statistic_ids)) {
      const long = m.period === "day" ? 86400_000 : 3600_000, from = Date.parse(m.start_time);
      return Object.fromEntries((m.statistic_ids as string[]).map((id) => {
        const each = new Map<number, number[]>();
        for (const p of this.was(id, from, Date.now())) { const v = Number(p.s), at = Math.floor(p.at / long) * long; if (p.at >= from && Number.isFinite(v)) each.set(at, [...(each.get(at) ?? []), v]); }
        return [id, [...each].map(([start, v]) => ({ start, end: start + long, mean: v.reduce((a, b) => a + b, 0) / v.length, min: Math.min(...v), max: Math.max(...v) }))];
      }));
    }
    throw new Error(`Unknown command: ${m.type}`);
  }
  private was(id: string, from: number, to: number): { at: number; s: string; a?: Data }[] { return this.shelf.past(id, from, to)?.map((p) => ({ at: p.at, s: p.state })) ?? this.past(id); }

  /** The last eight days, every ten minutes, ending with what the sensor showed at the start. Invented, but the same every time. */
  private past(id: string): { at: number; s: string; a?: Data }[] {
    const climate = this.climates.get(id);
    // the thermostat tells what it measured the way the sensor of its room does
    if (climate) {
      const air = this.inv.devices.find((d) => d.kind === "air" && d.area === this.inv.devices.find((x) => this.mainOf(x.id) === id)!.area);
      return this.past(air ? `sensor.${air.id}_temperature` : "").map((p) => ({ at: p.at, s: climate.mode, a: { current_temperature: Number(p.s) } }));
    }
    if (id === "weather.home") {
      const { temperature, humidity } = HOMES[this.id].weather, warm = this.wander("weather temperature", "temperature", temperature, 3.2), damp = this.wander("weather humidity", "humidity", humidity, 9);
      return warm.map((p, i) => ({ at: p.at, s: "cloudy", a: { temperature: Number(p.s), humidity: Number(damp[i].s) } }));
    }
    const role = /^sensor\..+_(temperature|humidity|power)$/.exec(id)?.[1] as "temperature" | "humidity" | "power" | undefined;
    const d = role && this.inv.devices.find((x) => `sensor.${x.id}_${role}` === id);
    if (!d) return [];
    const raw = HOMES[this.id].devices.find((x: any) => x.id === d.id).state ?? {};
    return this.wander(id, role, Number(role === "power" ? raw.watts ?? 0 : raw[role]), role === "temperature" ? 0.7 : 3, d.id.startsWith("bathroom"));
  }
  /** Warmest in the afternoon, damp after a morning shower. */
  private wander(id: string, role: "temperature" | "humidity" | "power", now: number, swing: number, wet = false): { at: number; s: string }[] {
    const next = random(id), hour = (at: number) => { const t = new Date(at); return t.getHours() + t.getMinutes() / 60; }, around = (at: number) => Math.cos(((hour(at) - 16) / 24) * 2 * Math.PI);
    const wave = (at: number) => (role === "temperature" ? swing * (around(at) + 0.6 * Math.sin(at / 170_000_000)) : -swing * around(at) + (wet && hour(at) >= 7 ? 16 * Math.exp(-(hour(at) - 7) * 1.6) : 0)), count = 8 * 144;
    let drift = 0;
    return Array.from({ length: count + 1 }, (_, i) => {
      const at = this.born - (count - i) * 600_000, last = i === count;
      if (role === "power") {
        const night = hour(at) >= 1 && hour(at) < 6, jitter = next();
        return { at, s: String(last ? now : Math.round(now * (night ? 0.08 : 0.8 + 0.4 * jitter))) };
      }
      drift = drift * 0.9 + (next() - 0.5) * (role === "temperature" ? 0.15 : 1.5);
      const value = last ? now : now + wave(at) - wave(this.born) + drift * Math.min(1, (count - i) / 12);
      return { at, s: role === "temperature" ? value.toFixed(1) : String(Math.round(clamp(value, 0, 100))) };
    });
  }

  // ------------------------------------------------------------------ life and trouble

  /** Somebody walks through the hallway now and then, and a thermometer is never quite still. */
  play() {
    clearInterval(this.life);
    this.life = setInterval(() => {
      const motion = this.draft["binary_sensor.hallway_motion"], air = this.inv.devices.find((d) => d.kind === "air");
      this.ticks++;
      if (motion && motion.state !== "unavailable") { this.write(motion.entity_id, this.ticks % 6 === 2 ? "on" : "off", motion.attributes); if (this.ticks % 6 === 2) this.sight("hallway_motion"); }
      const g = this.home.guard;
      if (g?.state === "waiting" && Date.now() - Date.parse(g.since) > 2 * LIFE) this.tell({ guard: { ...g, state: "watching", since: new Date().toISOString() } });
      this.ends();
      if (air && this.ticks % 3 === 0) {
        const id = `sensor.${air.id}_temperature`, base = HOMES[this.id].devices.find((x: any) => x.id === air.id).state.temperature;
        this.write(id, (base + (this.draft[id]!.state === base.toFixed(1) ? 0.1 : 0)).toFixed(1), this.draft[id]!.attributes);
      }
      this.clockwork();
      this.publish();
    }, LIFE);
  }
  stop() {
    clearInterval(this.life); this.life = undefined;
    this.eyes.stop();
    for (const run of this.runs.values()) { run.coming.forEach((all) => all.forEach(clearTimeout)); clearTimeout(run.end); }
    this.runs.clear();
  }

  /** Everything that can go wrong at once, to look at the warnings */
  trouble() {
    const lamp = this.inv.devices.find((d) => d.kind === "light" && d.can === "color");
    if (lamp) for (const id of [this.mainOf(lamp.id), ...(this.bulbs.get(this.mainOf(lamp.id))!.parts ?? [])]) { this.bulbs.get(id)!.gone = true; this.shine(id); }
    const sensor = this.inv.devices.find((d) => d.kind === "motion");
    if (sensor) this.sensor(sensor, "battery", 9);
    const door = this.inv.devices.find((d) => d.id === "front_door") ?? this.inv.devices.find((d) => d.kind === "contact");
    if (door) this.write(this.mainOf(door.id), "on", this.draft[this.mainOf(door.id)]!.attributes);
    const message: HomeMessage = {
      id: "message_trouble", level: "urgent", title: door?.name ?? null, at: new Date().toISOString(),
      message: this.de("Has been open for ten minutes, and it is freezing outside.", "Seit zehn Minuten offen, und draußen friert es."),
    };
    this.tell({ messages: [message, ...this.home.messages.filter((x) => x.id !== message.id)] });
    this.publish();
  }
}
