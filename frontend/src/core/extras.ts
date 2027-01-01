// What people have built themselves, as the server tells it: custom_components/tars/extras/shelf.py. A test there holds
// both sides against each other. How to build one: docs/extras.md.
import type { Can, Kind, Lang, Phase } from "./model";

/** Where people choose the order themselves. "*" in it stands for what TARS shows there. */
export const SPOTS = ["overview", "room", "climate", "tech"] as const;
export type Spot = (typeof SPOTS)[number];
export type Size = "card" | "wide";
export const OURS = "*";

/** One that is switched on, for the person who looks */
export interface ExtraShown {
  id: string;
  name: string;
  icon: string;
  places: Partial<Record<Spot, Size>>;
  /** only in these rooms. Missing: in all of them */
  rooms?: string[];
  /** it has a dialog, with a second half beside it or without */
  dialog?: "plain" | "wide";
  settings: Record<string, unknown>;
  memory: Record<string, unknown>;
  /** the address of main.js, only for this sign-in */
  main?: string;
  /** something it needs is not set yet. Only administrators hear of it */
  missing?: boolean;
}
export interface Extras {
  extras: ExtraShown[];
  order: Record<string, string[]>;
  /** sentences of their own */
  status: { text: string; urgent?: boolean }[];
  /** what is coming up */
  next: { text: string; at: string }[];
  /** notes for the page about the technology */
  warn: { text: string; extra: string }[];
}

export interface ExtraField {
  key: string;
  type: "entity" | "room" | "lamps" | "time" | "number" | "text" | "toggle" | "choice";
  name: string;
  about?: string;
  optional: boolean;
  default?: unknown;
  domain?: string[];
  device_class?: string[];
  many?: boolean;
  min?: number;
  max?: number;
  step?: number;
  unit?: string;
  options?: { value: string | number; name: string }[];
}
/** All of them, for the settings */
export interface FoundExtra {
  id: string;
  name: string;
  about: string;
  icon: string;
  by: string;
  version: string;
  /** nobody has decided about it yet */
  new: boolean;
  on: boolean;
  problem?: "unreadable" | "newer" | "nothing";
  /** for whoever builds it: where the mistake is */
  detail?: string;
  picture?: string;
  fields?: ExtraField[];
  values?: Record<string, unknown>;
  missing?: string[];
  places?: Partial<Record<Spot, boolean>>;
  dialog?: boolean;
  gives?: string[];
  reads?: string[];
  does?: string[];
}

/** The home as an extra gets it, and as the action `tars.home` answers: custom_components/tars/extras/outline.py. What is
 *  in here stays as it is, there can only be more. */
export interface Outline {
  name: string;
  language: Lang;
  phase: Phase | null;
  light: { level: number; kelvin: number } | null;
  modes: Record<string, boolean>;
  floors: { id: string; name: string }[];
  rooms: OutlineRoom[];
  devices: OutlineDevice[];
  moments: { id: string; name: string; icon: string; room: string }[];
  roomModes: { id: string; name: string; icon: string; room: string; on: boolean; entity: string | null }[];
  why: Record<string, { reason: string; on: boolean; at: string }>;
}
export interface OutlineRoom {
  id: string;
  name: string;
  icon: string;
  floor?: string;
  /** the ids of its lamps */
  lamps: string[];
  groups: { name: string; devices: string[] }[];
  /** TARS leaves it alone: somebody has set it by hand, or something holds it */
  held: boolean;
  /** until when, if that is known */
  until: string | null;
  /** the room mode that is on */
  mode: string | null;
}
export interface OutlineDevice {
  id: string;
  name: string;
  kind: Kind;
  room?: string;
  can?: Can;
  light: boolean;
  /** what Home Assistant calls it, and what else belongs to it */
  entity: string;
  entities: Record<string, string>;
}
