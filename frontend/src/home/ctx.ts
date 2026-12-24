import type { Hand } from "../core/hand";
import type { Home } from "../core/home";
import type { States } from "../core/live";
import type { Lang } from "../core/model";
import type { Say } from "../core/texts";
import type { Visits } from "../guest/types";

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
}
