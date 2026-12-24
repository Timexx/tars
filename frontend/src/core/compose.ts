// The first proposal for a light moment, from what a room has. Everything in it can be changed afterwards.
import { nameOf, type Device, type Goal, type Inventory, type Moment, type Settings, type Step, type Phase } from "./model";
import { wayBack } from "./moment";
import type { Say } from "./texts";

export const TEMPLATES = ["arrive", "film", "dinner", "calm", "now"] as const;
export type Template = (typeof TEMPLATES)[number];
export const TEMPLATE_ICON: Record<Template, string> = { arrive: "arrive", film: "film", dinner: "dinner", calm: "winddown", now: "bulb" };
/** Where the light of a lamp comes from. */
export type Height = "low" | "mid" | "high";

/** Where lamps are, by what people call them: how far down in the room, in percent. The first that fits counts. */
const LEVELS: [RegExp, number][] = [
  [/under|unter|floor(?!.?lamp)|boden|fu(ß|ss)|sockel|plinth/i, 84], [/counter|worktop|arbeitsplatte|cabinet|schrank/i, 56], [/pend|h[äa]nge|hanging|chandelier|kronleuchter/i, 24],
  [/ceiling|decke|spot|downlight|einbau|strahler/i, 11], [/bedside|nachttisch/i, 62], [/sofa|\btv\b|bett|\bbed\b/i, 78], [/shelf|regal|mirror|spiegel/i, 36], [/desk|schreibtisch|table|tisch/i, 58], [/candle|kerze|lichterkette|string|strip|streifen|band\b|leiste/i, 78],
];
const LEFT = /\b(left|links)\b/i, RIGHT = /\b(right|rechts)\b/i;
/** The best guess from a name. Without an `x` it takes its place beside the others. */
export function guess(name: string, can?: string): { x?: number; y: number } {
  const y = LEVELS.find(([words]) => words.test(name))?.[1] ?? (can === "gradient" ? 78 : 46);
  return { y, ...(LEFT.test(name) ? { x: 20 } : RIGHT.test(name) ? { x: 80 } : {}) };
}
export const heightAt = (y: number): Height => (y < 32 ? "high" : y < 68 ? "mid" : "low");
/** Where the person has put it, otherwise the guess. */
export const heightIn = (s: Settings, d: Device): Height => heightAt(s.devices[d.id]?.at?.[1] ?? guess(nameOf(s, d), d.can).y);
export interface Spot { x: number; y: number }
/** All lamps of a picture, so that none covers another. */
export function spots(s: Settings, devices: Device[]): Map<string, Spot> {
  const found = new Map<string, Spot>(), free: { id: string; y: number }[] = [];
  for (const d of devices) {
    const own = s.devices[d.id]?.at, g = guess(nameOf(s, d), d.can);
    if (own) found.set(d.id, { x: own[0], y: own[1] }); else if (g.x !== undefined) found.set(d.id, { x: g.x, y: g.y }); else free.push({ id: d.id, y: g.y });
  }
  for (const row of Map.groupBy(free, (f) => f.y).values()) row.forEach((f, i) => {
    let x = ((i + 0.5) / row.length) * 100;
    // a lonely one stands a little beside the middle, and nobody stands on top of somebody else
    if (row.length === 1) x = f.y < 32 ? 50 : 36;
    for (let k = 0; k < 8 && [...found.values()].some((o) => Math.abs(o.x - x) < 9 && Math.abs(o.y - f.y) < 14); k++) x = 8 + ((x - 8 + 23) % 84);
    found.set(f.id, { x: Math.round(x), y: f.y });
  });
  return found;
}

const TABLE = /pend|h[äa]nge|table|tisch(?!lampe)|dining|ess(en|tisch|platz)/i;
const HEIGHTS: Height[] = ["low", "mid", "high"];

export const newId = (kind: string) => `${kind}_${Math.random().toString(36).slice(2, 10)}`;
/** What a lamp can really do of a goal. */
export function fitting(goal: Goal, can?: Device["can"]): Goal {
  if ("off" in goal) return goal;
  const { kelvin, rgb, ...rest } = goal as { day: number } & { kelvin?: number; rgb?: [number, number, number] };
  if (!can) return "bri" in rest && (rest as { bri: number }).bri < 15 ? { off: true } : { bri: 100 };
  if (can === "dim") return rest as Goal;
  if (can === "temp" && rgb) return { ...rest, kelvin: 2200 } as Goal;
  return goal;
}
const AMBER: [number, number, number] = [255, 140, 58];

interface Part { id: Height | string; name: string; devices: Device[] }
/** The lamps in groups that make sense one after the other: from below to above, or one by one where there is only one height. */
export function parts(devices: Device[], s: Settings, t: Say): Part[] {
  const name = (d: Device) => nameOf(s, d), by = HEIGHTS.map((h) => ({ id: h, name: t(`moment.track.${h}`), devices: devices.filter((d) => heightIn(s, d) === h) })).filter((p) => p.devices.length);
  if (by.length > 1 || devices.length < 2 || devices.length > 4) return by;
  return devices.map((d, i) => ({ id: `lamp${i + 1}`, name: name(d), devices: [d] }));
}

export function compose(kind: Template, inv: Inventory, s: Settings, room: string, t: Say, now: Record<string, Goal> = {}): Moment {
  const devices = inv.devices.filter((d) => s.devices[d.id]?.room === room && !s.devices[d.id]?.hidden && (d.kind === "light" || s.devices[d.id]?.lamp)), name = (d: Device) => nameOf(s, d);
  let list = parts(devices, s, t);
  const steps: Step[] = [], all: Record<string, Goal> = {}, night: Record<string, Goal> = {};
  const look = (p: Part, goal: Goal | ((d: Device) => Goal), into = all) => p.devices.forEach((d) => (into[d.id] = fitting(typeof goal === "function" ? goal(d) : goal, d.can)));
  const step = (p: Part, at: number, len: number, to: Step["to"] = "look") => steps.push({ id: `s${steps.length + 1}`, track: p.id, at, len, to });
  if (kind === "arrive") {
    const single = !HEIGHTS.includes(list[0]?.id as Height), below = list.find((p) => p.id === "low") ?? list.find((p) => p.id === "mid");
    list.forEach((p, i) => {
      step(p, single ? i * 250 : i * 400, 900 + i * 100);
      look(p, { day: p.id === "high" ? 70 : p.id === "mid" ? 90 : 100 });
      // at night the light from below is enough
      if (!single && list.length > 1 && p !== below) look(p, { off: true }, night);
    });
  } else if (kind === "film") {
    for (const p of list) {
      if (p.id === "high") { look(p, { off: true }); step(p, 0, 3000); } else if (p.id === "low") { look(p, (d) => (d.can === "color" || d.can === "gradient" ? { bri: 25, rgb: AMBER } : { bri: 15, kelvin: 2200 })); step(p, 1500, 4000); } else { look(p, { bri: 8, kelvin: 2200 }); step(p, 700, 4000); }
    }
  } else if (kind === "dinner") {
    const table = devices.filter((d) => TABLE.test(name(d))), rest = devices.filter((d) => !table.includes(d));
    list = table.length && rest.length ? [{ id: "table", name: t("moment.track.table"), devices: table }, { id: "rest", name: t("moment.track.rest"), devices: rest }] : list;
    list.forEach((p, i) => { look(p, p.id === "table" || (list[0].id !== "table" && i === 0) ? { bri: 60, kelvin: 2500 } : { bri: 20, kelvin: 2200 }); step(p, i * 800, 2500); });
  } else if (kind === "calm") {
    const min = 60_000;
    list.forEach((p, i) => {
      if (p.id === "high" && list.length > 1) { look(p, { off: true }); step(p, 0, 2 * min); return; }
      look(p, (d) => (d.can === "color" || d.can === "gradient" ? { bri: 12, rgb: AMBER } : { bri: 12, kelvin: 2200 })); step(p, 0, 15 * min); step(p, (i === 0 ? 18 : 15 + Math.min(i, 2)) * min, 2 * min, "off");
    });
  } else {
    list.forEach((p, i) => { look(p, (d) => now[d.id] ?? { day: 100 }); step(p, i * 300, 1500); });
  }
  const looks: Moment["looks"] = { all };
  if (Object.keys(night).length) looks["night" as Phase] = night;
  // the light of a room is there once, so its id tells which room
  return { id: kind === "arrive" ? `arrive_${room}` : newId("moment"), name: t(`moment.kind.${kind}`), icon: TEMPLATE_ICON[kind], room, plays: kind === "arrive" ? "room" : "button", tracks: list.map((p) => ({ id: p.id, name: p.name, lamps: p.devices.map((d) => d.id) })), on: steps, looks };
}

/** Where lamps are put: into a group, in front of one of its lamps or at its end, or into a new one in front of a group. */
export type Target = { track: string; lamp?: string } | { fresh: { id: string; name: string }; before?: string };
/** Moves lamps to another place, all of them together and in the order they had. A new group keeps the times of the one they
 * come from. If that is the whole group, the group itself moves. */
export function arrange(m: Moment, lamps: string[], to: Target) {
  const from = m.tracks.find((x) => x.lamps.includes(lamps[0])), known = m.tracks.flatMap((x) => x.lamps), moving = [...known.filter((l) => lamps.includes(l)), ...lamps.filter((l) => !known.includes(l))];
  if ("fresh" in to) {
    if (from && from.lamps.length === moving.length && from.lamps.every((l) => moving.includes(l))) { reorder(m, from.id, to.before); return; }
    const { id, name } = to.fresh, copy = (list: Step[], way: string, other: Step) => { const mine = from ? list.filter((s) => s.track === from.id) : []; list.push(...(mine.length ? mine : [other]).map((s, i) => ({ ...s, id: `${way}${i + 1}_${id}`, track: id }))); };
    copy(m.on, "s", { id: "", track: id, at: 0, len: 1500, to: "look" });
    if (m.off) copy(m.off, "o", { id: "", track: id, at: 0, len: 1500, to: "off" });
    const i = m.tracks.findIndex((x) => x.id === to.before);
    m.tracks.splice(i < 0 ? m.tracks.length : i, 0, { id, name, lamps: [] });
  }
  const target = m.tracks.find((x) => x.id === ("fresh" in to ? to.fresh.id : to.track));
  if (!target) return;
  // the lamp they go in front of may be one of them: then it is the next one that stays
  const mark = "track" in to && to.lamp ? target.lamps.slice(target.lamps.indexOf(to.lamp)).find((l) => !moving.includes(l)) : undefined;
  // a lamp that was not in it yet gets the light of those beside it
  for (const l of moving) m.looks.all[l] ??= structuredClone(m.looks.all[target.lamps[0] ?? ""]) ?? { day: 100 };
  for (const x of m.tracks) x.lamps = x.lamps.filter((l) => !moving.includes(l));
  const at = mark ? target.lamps.indexOf(mark) : target.lamps.length;
  target.lamps.splice(at, 0, ...moving);
  tidy(m);
}
/** Puts a group in front of another one, or at the end. */
export function reorder(m: Moment, track: string, before?: string) {
  const mine = m.tracks.find((x) => x.id === track);
  if (!mine || track === before) return;
  const rest = m.tracks.filter((x) => x !== mine), i = rest.findIndex((x) => x.id === before);
  rest.splice(i < 0 ? rest.length : i, 0, mine); m.tracks = rest;
}
/** What Home Assistant accepts in one moment, see settings.py. */
export const MOST = { tracks: 60, steps: 240 };
export const canSplit = (m: Moment, track: string) => { const n = (m.tracks.find((x) => x.id === track)?.lamps.length ?? 1) - 1, more = (list: Step[] = []) => list.length + n * list.filter((s) => s.track === track).length; return n > 0 && m.tracks.length + n <= MOST.tracks && more(m.on) <= MOST.steps && more(m.off) <= MOST.steps; };
/** Splits a group up: every lamp on its own, in the same order and with the same times. */
export function split(m: Moment, track: string, name: (lamp: string) => string) {
  if (!canSplit(m, track)) return;
  const i = m.tracks.findIndex((x) => x.id === track), after = m.tracks[i + 1]?.id, [first, ...rest] = m.tracks[i].lamps;
  for (const l of rest) arrange(m, [l], { fresh: { id: newId("group"), name: name(l) }, before: after });
  m.tracks[i].name = name(first);
}
/** Takes lamps out of the moment. Groups without a lamp go, and their steps with them. */
export function leave(m: Moment, lamps: string[]) {
  for (const x of m.tracks) x.lamps = x.lamps.filter((l) => !lamps.includes(l));
  for (const look of Object.values(m.looks)) for (const l of lamps) delete look[l];
  tidy(m);
}
export function tidy(m: Moment) {
  m.tracks = m.tracks.filter((x) => x.lamps.length);
  const there = new Set(m.tracks.map((x) => x.id));
  m.on = m.on.filter((s) => there.has(s.track));
  if (m.off) m.off = m.off.filter((s) => there.has(s.track));
}
/** The way off becomes one of its own, and begins with what TARS did by itself. */
export const ownWayOff = (m: Moment): Step[] => wayBack(m.on).map((s, i) => ({ ...s, id: `o${i + 1}` }));
