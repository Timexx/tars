// What TARS tells everybody who is signed in: rooms, devices and what is going on. No settings, no people, nothing about
// other automations. The twin is custom_components/tars/home.py. What the devices are doing comes from `hass.states`.
import type { Can, Kind, Lang, Level, Phase } from "./model";
import type { Place } from "./tone";

export interface HomeDevice {
  id: string;
  name: string;
  kind: Kind;
  /** missing: has no room yet */
  room?: string;
  /** a lamp, or a socket with a lamp in it */
  light: boolean;
  can?: Can;
  entities: { main: string; power?: string; battery?: string; temperature?: string; humidity?: string; lux?: string; occupancy?: string };
  /** the lights of a strip with several colours, in order */
  segments?: string[];
}
export interface HomeScene {
  /** the entity */
  id: string;
  name: string;
  /** the part of the room it belongs to, such as a Hue zone. Missing: the whole room */
  part?: string;
}
export interface HomeRoom {
  id: string;
  name: string;
  icon: string;
  floor?: string;
  groups: { id: string; name: string; devices: string[] }[];
  scenes: HomeScene[];
  /** TARS switches something here by itself */
  automatic: boolean;
  /** by hand until then */
  hold?: string;
  /** the colours used last here, at most eight, each in its place */
  tones: Place[];
}
export interface HomeMessage { id: string; level: Level; title: string | null; message: string; at: string }
export type ModeName = "holiday" | "away" | "guests" | "party";
export interface Home {
  name: string;
  language: Lang;
  /** the setup is finished */
  started: boolean;
  /** may open the settings */
  admin: boolean;
  floors: { id: string; name: string }[];
  rooms: HomeRoom[];
  devices: HomeDevice[];
  /** only the modes this home uses. `entity` is the switch behind it. */
  modes: Partial<Record<ModeName, { entity: string; on: boolean }>>;
  day: { phase: Phase; off: boolean; next: { phase: Phase; at: string }[] } | null;
  /** how the light should be right now. Nothing while everybody is away. */
  light: { level: number; kelvin: number } | null;
  /** why a lamp is on or off, only as long as nobody touched it since */
  why: Record<string, { reason: string; on: boolean; at: string }>;
  messages: HomeMessage[];
}

export const roomDevices = (home: Home, room: string) => home.devices.filter((d) => d.room === room);
export const lampsOf = (home: Home, room: string) => home.devices.filter((d) => d.light && d.room === room);
export const deviceOf = (home: Home, id: string) => home.devices.find((d) => d.id === id);
/** What comes first right now: a danger, then something urgent. The large statement says it. */
export const hotOf = (home: Home) => home.messages.find((m) => m.level === "danger") ?? home.messages.find((m) => m.level === "urgent");
export const roomNamed = (home: Home, id?: string) => home.rooms.find((r) => r.id === id)?.name ?? "";
