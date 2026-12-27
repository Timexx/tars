// How the air is, room by room and outside, and what would help right now. It only reads: nothing here switches anything.
// Whether opening a window makes a room drier can't be told from the percentages. Cold air holds little water, so 80 % on
// a winter day is far drier than 60 % in a warm bathroom. What counts is the water in the air.
import type { Home, HomeDevice, HomeRoom } from "./home";
import { roomDevices } from "./home";
import { there, type States } from "./live";

/** Where a value comes from: an entity, or "entity@attribute" as in history.ts. */
export interface Source { temperature?: string; humidity?: string }
export interface Air extends Source {
  /** as Home Assistant shows them */
  warm?: number;
  damp?: number;
  /** always in degrees Celsius, to reckon with */
  celsius?: number;
}
export interface RoomAir extends Air {
  room: HomeRoom;
  /** devices that measure here, the best first */
  by: HomeDevice[];
  /** doors and windows that are open */
  open: { d: HomeDevice; since: string }[];
  heaters: HomeDevice[];
}

export const GARDEN = "mdi:flower-outline";
/** Percent. Above or below, a word stands beside the room. */
export const DAMP = 65, DRY = 35;
const PARCHED = 30, SHOWER = 70, HOT = 26, COLD = 12, MINUTE = 60_000;

export function valueAt(states: States, key?: string): number | undefined {
  if (!key) return undefined;
  const [id, attribute] = key.split("@"), e = states[id];
  if (!there(e)) return undefined;
  const raw = attribute ? e.attributes[attribute] : e.state, n = typeof raw === "number" ? raw : Number.parseFloat(raw);
  return Number.isFinite(n) ? n : undefined;
}
function measure(home: Home, states: States, at: Source): Air {
  const warm = valueAt(states, at.temperature), damp = valueAt(states, at.humidity), [id, attribute] = at.temperature?.split("@") ?? [];
  const unit: string = states[id ?? ""]?.attributes[attribute ? "temperature_unit" : "unit_of_measurement"] ?? home.unit ?? "°C";
  return { ...at, warm, damp, celsius: warm === undefined ? undefined : unit.includes("F") ? (warm - 32) / 1.8 : warm };
}
/** Grams of water in a cubic metre of air (Magnus formula). */
export const water = (celsius: number, percent: number) => (216.7 * (percent / 100) * 6.112 * Math.exp((17.62 * celsius) / (243.12 + celsius))) / (273.15 + celsius);
const waterOf = (a?: Air) => (a?.celsius === undefined || a.damp === undefined ? undefined : water(a.celsius, a.damp));
/** The water in the air outside, from two values of one source: what measures in the garden if it knows both, else the
 *  weather report. A thermometer in the sun does not fit the humidity of a report, so the two are never put together. */
export function waterOutside(home: Home, states: States): number | undefined {
  const at = home.outside;
  return at ? (waterOf(measure(home, states, at)) ?? (at.report && waterOf(measure(home, states, at.report)))) : undefined;
}

export const outsideOf = (home: Home, states: States): Air | undefined => {
  const found = home.outside && measure(home, states, home.outside);
  return found && (found.warm !== undefined || found.damp !== undefined) ? found : undefined;
};

/** The air of a room, or nothing where nobody measures. */
export function airOf(home: Home, states: States, room: HomeRoom): RoomAir | undefined {
  const devices = roomDevices(home, room.id), heaters = devices.filter((d) => d.kind === "climate");
  // a climate sensor knows better than a motion sensor that is warm from itself
  const rank = (d: HomeDevice) => (d.kind === "air" ? 0 : d.kind === "climate" ? 2 : 1);
  const by = devices.filter((d) => d.entities.temperature || d.entities.humidity).sort((a, b) => rank(a) - rank(b));
  const from = (role: "temperature" | "humidity") => {
    const own = by.map((d) => d.entities[role]).filter((id): id is string => !!id);
    // a thermostat without a sensor of its own knows the room only as an attribute
    const read = heaters.map((d) => `${d.entities.main}@current_${role}`).find((key) => valueAt(states, key) !== undefined);
    return own.find((id) => valueAt(states, id) !== undefined) ?? read ?? own[0];
  };
  const at: Source = { temperature: from("temperature"), humidity: from("humidity") };
  if (!at.temperature && !at.humidity) return undefined;
  const open = devices.flatMap((d) => { const e = d.kind === "contact" ? states[d.entities.main] : undefined; return e?.state === "on" ? [{ d, since: e.last_changed }] : []; });
  return { ...measure(home, states, at), room, open, heaters, by: by.length ? by : heaters };
}

/** What would help right now.
 *  heat: heating with something open · cold: open for long and cold outside · damp: airing dries · wet: airing does not
 *  cool: airing cools · shut: warmer outside, so keep it closed · dry: very dry */
export type TipKind = "heat" | "cold" | "damp" | "wet" | "cool" | "shut" | "dry";
/** `sure`: for "damp", that it was reckoned that airing dries */
export interface Tip { is: TipKind; air: RoomAir; open?: { d: HomeDevice; since: string }; sure?: boolean }
const ORDER: TipKind[] = ["heat", "cold", "damp", "cool", "shut", "wet", "dry"];

function heats(states: States, d: HomeDevice): boolean {
  const e = states[d.entities.main];
  if (!there(e) || e.state === "off" || e.state === "cool" || e.state === "dry" || e.state === "fan_only") return false;
  const { hvac_action: does, temperature: goal, current_temperature: now } = e.attributes;
  return does ? does === "heating" : typeof goal === "number" && typeof now === "number" && now < goal;
}
const cools = (states: States, d: HomeDevice) => { const e = states[d.entities.main]; return there(e) && e.attributes.hvac_action !== "idle" && (e.state === "cool" || e.attributes.hvac_action === "cooling"); };

export function tipOf(home: Home, states: States, air: RoomAir, out: Air | undefined, now: number): Tip | undefined {
  // nobody airs a garden
  if (air.room.icon === GARDEN) return undefined;
  const open = [...air.open].sort((a, b) => Date.parse(a.since) - Date.parse(b.since))[0], minutes = open ? (now - Date.parse(open.since)) / MINUTE : 0, watched = home.band ? home.air[air.room.id] : undefined;
  // where TARS watches the air a whole day counts, but the shower a moment ago is worth a window as well
  const damp = watched ? watched.bad === "damp" || (air.damp ?? 0) >= SHOWER : Math.round(air.damp ?? 0) >= DAMP;
  const dry = watched ? watched.bad === "dry" : air.damp !== undefined && Math.round(air.damp) < PARCHED;
  const inside = waterOf(air), outside = waterOutside(home, states), helps = inside !== undefined && outside !== undefined ? inside - outside : undefined;
  if (open && minutes >= 5 && air.heaters.some((d) => heats(states, d))) return { is: "heat", air, open };
  if (open && minutes >= 30 && out?.celsius !== undefined && out.celsius < COLD) return { is: "cold", air, open };
  if (damp && !open) return helps === undefined || helps >= 1 ? { is: "damp", air, sure: helps !== undefined } : { is: "wet", air };
  if ((air.celsius ?? 0) >= HOT && out?.celsius !== undefined && !air.heaters.some((d) => cools(states, d))) {
    if (!open && out.celsius <= air.celsius! - 2) return { is: "cool", air };
    if (open && out.celsius >= air.celsius! + 1) return { is: "shut", air, open };
  }
  return dry ? { is: "dry", air } : undefined;
}
/** The most important first. */
export const tipsOf = (home: Home, states: States, rooms: RoomAir[], out: Air | undefined, now: number) =>
  rooms.flatMap((r) => tipOf(home, states, r, out, now) ?? []).sort((a, b) => ORDER.indexOf(a.is) - ORDER.indexOf(b.is));

/** The word beside a room. Where TARS watches the air it goes by the day, not by the shower a moment ago. */
export function wordOf(home: Home, air: RoomAir): "damp" | "dry" | undefined {
  if (air.room.icon === GARDEN) return undefined;
  const watched = home.band ? home.air[air.room.id] : undefined;
  if (watched) return watched.bad;
  return air.damp === undefined ? undefined : Math.round(air.damp) >= DAMP ? "damp" : Math.round(air.damp) < DRY ? "dry" : undefined;
}
/** Worth saying: no room that anything is known of is damp, dry, cold or hot, or as damp right now as after a shower,
 *  and the humidity of one at least is known. */
export const allGood = (home: Home, rooms: RoomAir[]) => {
  const inside = rooms.filter((r) => r.room.icon !== GARDEN);
  return inside.some((r) => r.damp !== undefined) && inside.every((r) => !wordOf(home, r) && (r.damp ?? 0) < SHOWER && (r.celsius === undefined || (r.celsius >= 17 && r.celsius < HOT)));
};
