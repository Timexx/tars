import { FEATURES, type Feature, type Settings } from "./model";
import type { Place } from "./store";

/** Features with something to ask. The others only need to be switched on. */
export const ASKS = ["motion", "evening", "follow", "wake", "timer", "climate", "simulation", "guard", "choreo", "guests", "camera"] as const satisfies readonly Feature[];
export type Ask = (typeof ASKS)[number];
export type PageId =
  | "language" | "why" | "way" | "ai" | "rooms" | "devices" | "hue" | "house" | "messages" | "features" | `ask:${Ask}` | "moments" | "modes" | "extras" | "cameras" | "others" | "overview" | "picture" | "front" | "help" | "done";

export const CHAPTERS = ["start", "home", "rules", "features", "finish"] as const;
export type Chapter = (typeof CHAPTERS)[number];

export function chapter(page: PageId): Chapter {
  if (page === "language" || page === "why" || page === "way" || page === "ai") return "start";
  if (page === "rooms" || page === "devices" || page === "hue") return "home";
  if (page === "house" || page === "messages") return "rules";
  if (page === "features" || page === "moments" || page === "modes" || page === "extras" || page === "cameras" || page.startsWith("ask:")) return "features";
  return "finish";
}

/** The pages this person will see, in order. Only what was chosen is asked. */
export function flow(s: Settings, place: Place, found = false, hue = true): PageId[] {
  const asks = FEATURES.filter((f): f is Ask => s.features[f] && (ASKS as readonly string[]).includes(f));
  return [
    // first why it is worth it, then how
    "language", "why", "way",
    ...(place.way === "ai" ? (["ai"] as const) : []),
    // Hue comes first and in every home: its lamps and rooms are then there when the rooms are sorted
    ...(hue ? (["hue"] as const) : []), "rooms", "devices",
    "house", "messages", "features",
    ...asks.map((f) => `ask:${f}` as const),
    // only now is it clear what TARS can do instead
    ...(found ? (["others"] as const) : []),
    "overview", "done",
  ];
}

/** Settings page: the same pages, grouped. */
export const SECTIONS: { id: string; icon: string; pages: PageId[] }[] = [
  { id: "rooms", icon: "home", pages: ["rooms"] },
  { id: "picture", icon: "picture", pages: ["picture"] },
  { id: "devices", icon: "bulb", pages: ["devices"] },
  { id: "house", icon: "clock", pages: ["house"] },
  { id: "moments", icon: "moment", pages: ["moments"] },
  { id: "modes", icon: "bath", pages: ["modes"] },
  { id: "cameras", icon: "camera", pages: ["cameras"] },
  { id: "messages", icon: "bell", pages: ["messages"] },
  { id: "features", icon: "grid", pages: ["features"] },
  { id: "extras", icon: "addon", pages: ["extras"] },
  { id: "others", icon: "swap", pages: ["others"] },
  { id: "hue", icon: "bridge", pages: ["hue"] },
  { id: "front", icon: "dashboard", pages: ["front"] },
  { id: "ai", icon: "ai", pages: ["ai"] },
  { id: "language", icon: "language", pages: ["language"] },
  { id: "help", icon: "help", pages: ["help"] },
];
