// What the server and the pages about guests tell each other. The same in custom_components/tars/guests/, see docs/guests.md.
// The remote of the guests knows nothing else: no entities, no names of devices, no addresses.

export const SCENES = ["bright", "cosy", "read", "night"] as const;
export type Scene = (typeof SCENES)[number];
/** `bright`: it is bright at the time. `begin`: the first light comes at the time. */
export type Kind = "bright" | "begin";
/** "23:05", in the time of the home. Moments (`now`, `until`) are ISO with its offset, so that a phone in another zone shows the time of the home. */
export type Clock = string;

/** When something happens by itself. `by`: the name of the guest who set it. Empty for nobody yet, and for a host. */
export interface Timed { on: boolean; at: Clock; once: boolean; by: string }
export interface Wake extends Timed {
  kind: Kind;
  /** minutes from the first light to the brightest */
  lead: number;
  /** minutes from the first light until it goes off by itself */
  lasts: Record<Kind, number>;
  /** "10 more minutes": wakes once more at this time */
  again: Clock | null;
  /** they switched the waking light off today: not any more today */
  skip: boolean;
}
/** A room with everything that happens in it. The same for guests and for those who live here. */
export interface Stay {
  room: { id: string; name: string; icon: string };
  now: string;
  until: string;
  light: { on: boolean; level: number; scene: Scene | null; /** "#rrggbb", as the lamps look right now */ colour: string | null };
  off: Timed;
  wake: Wake;
  /** the light is waking somebody right now: the morning page */
  waking: boolean;
  /** when the waking light goes off by itself */
  waking_until: Clock | null;
  /** it is getting brighter, the time has not come yet */
  rising: boolean;
  /** other rooms whose light they may switch */
  rooms: { id: string; name: string; icon: string; on: boolean }[];
  /** somebody who lives here has this view open and helps */
  helped: boolean;
  /** only for a room without a door to others */
  rest?: "on" | "waits" | "off";
  /** true: lamps have no power, somebody used the switch on the wall */
  dead: boolean;
  /** only if the room has one. null: nobody knows */
  blind?: "up" | "down" | null;
}
/** What a connected phone gets. */
export interface Guest extends Stay {
  state: "active";
  /** the name of the guest whose phone this is */
  me: string;
  /** null: there is nothing to connect to. `connected`: null if nobody can tell */
  wifi: { name: string; password: string; connected: boolean | null; was: boolean } | null;
  /** it is on the home screen */
  home: boolean;
}
/** 403. `resting`: a phone that is known, but there is no visit at the moment. Only such a phone hears the name of its person. */
export type Outside = { state: "resting"; me: string } | { state: "unknown" };

/** guest/api/connect with only a code */
export interface Welcome { ok: true; title: string; text: string; question: string; go: string; people: { id: string; text: string }[] }

/** guest/api/move with {}: a ticket for the icon on the home screen */
export interface Ticket { ok: true; ticket: string }
/** Everything that is refused. `wait`: too many tries, or too fast */
export interface No { ok: false; wait?: true }

/** Everything that can be asked for, see actions.py. */
export type Act =
  | { what: "scene"; value: Scene }
  | { what: "light"; value: boolean }
  | { what: "level"; value: number }
  | { what: "off"; value: { on: boolean; at?: Clock; once?: boolean } }
  | { what: "wake"; value: { on: boolean; at?: Clock; once?: boolean; kind?: Kind } }
  | { what: "waking"; value: "up" | "later" | "stop" }
  | { what: "blind"; value: "up" | "down" }
  | { what: "rest"; value: boolean }
  | { what: "room"; value: { id: string; on: boolean } }
  | { what: "help"; value: true }
  | { what: "step"; value: "home" | "home_done" | "wifi" | "done" };

// ---------------------------------------------------------------------- for those who live here, only administrators

export interface GuestPerson { id: string; name: string; phones: number; step: "home" | "wifi" | "done" | null }
export interface Visit extends Stay { id: string; days: number; from: string; shared: string[]; people: GuestPerson[] }
/** tars/guests/subscribe */
export interface Visits {
  visits: Visit[];
  /** people who have been here before, the last ones first */
  known: { id: string; name: string }[];
  /** rooms in which guests can sleep, and those a visit may be given */
  rooms: { id: string; name: string; icon: string }[];
  shared: { id: string; name: string; icon: string }[];
  /** why nobody can be invited right now. null: it works */
  why: "away" | "address" | null;
  /** whether there is a code for the Wi-Fi */
  wifi: boolean;
}
