import type { Cameras } from "../core/camera";
import type { Hand } from "../core/hand";
import type { Home } from "../core/home";
import type { States } from "../core/live";
import type { Lang } from "../core/model";
import type { Say } from "../core/texts";
import type { Visits } from "../guest/types";
import type { Engine } from "../extras/engine";
import type { Listen } from "../ui/live";
import type { Desk } from "./offer";

/** Everything a part of the page needs. A new one arrives whenever something changed, so parts only draw. */
export interface Ctx {
  home: Home;
  states: States;
  hand: Hand;
  t: Say;
  lang: Lang;
  now: Date;
  /** "" · "rooms" · "climate" · "tech" · "room/<id>". The new page opens out of `from`. */
  go(path: string, from?: Element): void;
  /** opens the sheet of a device */
  show(device: string): void;
  /** opens what is different today: when light wakes somebody, or the light of the evening */
  today(what: "wake" | "evening"): void;
  /** opens all scenes of a room, to sort them and to save the light of now */
  scenes(room: string): void;
  /** opens the air of a room, or of outside with "" */
  air(room: string): void;
  /** says what just happened, with a way back if there is one */
  told(text: string, back?: () => unknown): void;
  /** asks Home Assistant something over the signed-in connection */
  ask<T>(message: { type: string; [key: string]: unknown }): Promise<T>;
  /** who is staying here. Missing for people who may not invite, and while guest access is off. */
  visits?: Visits;
  /** opens a visit, or the page to invite somebody into a room */
  host?: (at: { visit?: string; room?: string }) => void;
  /** opens the settings. Missing for people who may not change them. */
  settings?: (page?: string) => void;
  /** what may be seen of the cameras. Missing until it is known, null where there are none or somebody may not see them */
  cameras?: Cameras | null;
  /** listens to what Home Assistant sends after a question, for the live picture */
  listen?: Listen;
  /** what people have built themselves. Missing where they are left out */
  extras?: Engine;
  /** a proposal of an AI that waits, with the settings it is about. Missing for people who may not decide, and until it is there. */
  desk?: Desk;
  /** opens all of it */
  offer?: () => void;
  /** it was accepted here: says so, with a way back */
  said?: () => void;
  /** who is looking */
  user?: { name: string; admin: boolean };
  /** opens the dialog with the live picture of this camera */
  look?: (camera: string) => void;
}
