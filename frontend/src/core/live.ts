// Reads the states of Home Assistant the way people see them: is it on, how bright, which colour, can it be reached?
import type { Home, HomeDevice, HomeRoom } from "./home";
import { roomDevices } from "./home";
import { cssOf, rgbOf, type Rgb, type Tone } from "./tone";

export interface Ent { entity_id: string; state: string; attributes: Record<string, any>; last_changed: string; last_updated: string }
export type States = Record<string, Ent | undefined>;

export const there = (e?: Ent): e is Ent => !!e && e.state !== "unavailable" && e.state !== "unknown";
export const numberOf = (e?: Ent): number | undefined => { const n = there(e) ? Number.parseFloat(e.state) : NaN; return Number.isFinite(n) ? n : undefined; };
export const domainOf = (id: string) => id.slice(0, id.indexOf("."));

export interface Lamp {
  on: boolean;
  reach: boolean;
  /** percent, 0 if off. A lamp that can only be on or off has 100. */
  level: number;
  tone?: Tone;
  /** as CSS, what one would see. Several for a strip with several colours. Empty if off. */
  colors: string[];
  dims: boolean;
  colored: boolean;
  /** warmest and coldest white in kelvin */
  whites?: [number, number];
  effects: string[];
}
const COLORS = ["hs", "xy", "rgb", "rgbw", "rgbww"], WARM: Rgb = [255, 190, 122];

function light(e?: Ent): Lamp {
  const a = e?.attributes ?? {}, modes: string[] = a.supported_color_modes ?? [], on = e?.state === "on", mode = a.color_mode as string | undefined;
  const tone: Tone | undefined = !on ? undefined : mode === "color_temp" && a.color_temp_kelvin ? { k: a.color_temp_kelvin } : mode && COLORS.includes(mode) && a.hs_color ? { h: a.hs_color[0], s: a.hs_color[1] } : undefined;
  return {
    on, reach: there(e), tone, level: !on ? 0 : a.brightness ? Math.max(1, Math.round(a.brightness / 2.55)) : 100,
    colors: on ? [cssOf(tone ? rgbOf(tone) : WARM)] : [],
    dims: modes.some((m) => m !== "onoff" && m !== "unknown"), colored: modes.some((m) => COLORS.includes(m)),
    whites: modes.includes("color_temp") ? [a.min_color_temp_kelvin ?? 2200, a.max_color_temp_kelvin ?? 6500] : undefined,
    effects: (a.effect_list ?? []).filter((x: string) => x.toLowerCase() !== "off"),
  };
}
export function lampNow(d: HomeDevice, states: States): Lamp {
  const lamp = light(states[d.entities.main]);
  if (lamp.on && d.segments?.length) {
    const parts = d.segments.map((id) => light(states[id])).filter((p) => p.on);
    // only what can be told apart is worth showing as several colours
    if (new Set(parts.flatMap((p) => p.colors)).size > 1) lamp.colors = parts.flatMap((p) => p.colors);
  }
  return lamp;
}

export interface RoomNow { lamps: { d: HomeDevice; now: Lamp }[]; on: number; reach: number; level: number; colors: string[]; dims: boolean; temperature?: number; humidity?: number }
export function roomNow(home: Home, states: States, room: HomeRoom): RoomNow {
  const devices = roomDevices(home, room.id), lamps = devices.filter((d) => d.light).map((d) => ({ d, now: lampNow(d, states) })), on = lamps.filter((l) => l.now.on);
  // a climate sensor knows better than a motion sensor that is warm from itself
  const measured = (role: "temperature" | "humidity") => [...devices].sort((a, b) => +(b.kind === "air") - +(a.kind === "air")).map((d) => numberOf(states[(d.entities[role] ?? "") as string])).find((n) => n !== undefined);
  const dimmed = on.filter((l) => l.now.dims);
  return {
    lamps, on: on.length, reach: lamps.filter((l) => l.now.reach).length, dims: lamps.some((l) => l.now.dims && l.now.reach), colors: on.flatMap((l) => l.now.colors),
    level: dimmed.length ? Math.round(dimmed.reduce((sum, l) => sum + l.now.level, 0) / dimmed.length) : on.length ? 100 : 0,
    temperature: measured("temperature"), humidity: measured("humidity"),
  };
}

/** Dims several lamps together: their average becomes `to`, and who was brighter than the others stays brighter. */
export function dimmed(levels: number[], to: number): number[] {
  const mean = levels.reduce((a, b) => a + b, 0) / (levels.length || 1), goal = Math.min(100, Math.max(1, to));
  return levels.map((l) => Math.min(100, Math.max(1, Math.round(!mean ? goal : goal >= mean ? l + (mean >= 100 ? 0 : ((100 - l) * (goal - mean)) / (100 - mean)) : (l * goal) / mean))));
}
/** The scene the room is in: the last one that was chosen, as long as nobody changed a lamp since. */
export function sceneNow(room: HomeRoom, lamps: HomeDevice[], states: States): string | undefined {
  const time = (s?: string) => (s ? Date.parse(s) : NaN), last = room.scenes.flatMap((s) => [s.id, ...(s.twins ?? [])].map((id) => ({ id: s.id, at: time(states[id]?.state) }))).filter((s) => s.at > 0).sort((a, b) => b.at - a.at)[0];
  // lamps answer one after the other, and slowly if they glide
  return last && lamps.some((d) => states[d.entities.main]?.state === "on") && lamps.every((d) => { const e = states[d.entities.main]; return !there(e) || time(e.last_updated) < last.at + 12_000; }) ? last.id : undefined;
}

/** Whether something is really going on with this device. */
export function busy(d: HomeDevice, states: States): boolean {
  const s = states[d.entities.main]?.state ?? "";
  if (d.kind === "climate") return there(states[d.entities.main]) && s !== "off";
  if (d.kind === "media") return s === "playing";
  if (d.kind === "cover") return s === "opening" || s === "closing";
  if (d.kind === "vacuum") return s === "cleaning" || s === "returning";
  return false;
}
/** What can't be reached. Something that is meant to be without power, such as a switched off socket, can't be told apart. */
export const lost = (home: Home, states: States) => home.devices.filter((d) => { const e = states[d.entities.main]; return !e || e.state === "unavailable"; });
export const LOW = 20;
export const weak = (home: Home, states: States) =>
  home.devices.flatMap((d) => { const left = numberOf(states[d.entities.battery ?? ""]); return left === undefined ? [] : [{ d, left }]; }).sort((a, b) => a.left - b.left);

/** The entities the page shows. Only a change of one of these is worth drawing again. */
export function watched(home: Home): string[] {
  return [...new Set([...home.devices.flatMap((d) => [...(Object.values(d.entities) as string[]), ...(d.segments ?? [])]), ...home.rooms.flatMap((r) => r.scenes.flatMap((s) => [s.id, ...(s.twins ?? [])])), ...Object.values(home.modes).map((m) => m.entity), ...[home.outside, home.outside?.report].flatMap((at) => [at?.temperature, at?.humidity]).flatMap((key) => key?.split("@")[0] ?? []), "zone.home"])];
}
