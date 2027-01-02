import type { Found, Inventory, Kind, Lang, Learned } from "../src/core/model";
import flat from "../../dev/homes/flat.yaml";
import house from "../../dev/homes/house.yaml";

export const HOMES = { flat, house } as Record<"flat" | "house", any>;
export type HomeId = keyof typeof HOMES;

/** What the bridge brings along in a home that had none in Home Assistant so far. */
const BRIDGE = {
  rooms: [["living_room", "Living room", "Wohnzimmer", "mdi:sofa"], ["kitchen", "Kitchen", "Küche", "mdi:pot-steam-outline"], ["bedroom", "Bedroom", "Schlafzimmer", "mdi:bed"]],
  lamps: [["hue_shelf", "living_room", "Shelf strip", "Regalstreifen", "gradient"], ["hue_side", "living_room", "Side lamp", "Beistelllampe", "color"], ["hue_pendant", "kitchen", "Pendant", "Pendellampe", "color"], ["hue_reading", "bedroom", "Reading lamp", "Leselampe", "color"]],
} as const;

/** What TARS would find in the automations of these homes. */
const FOUND: Record<HomeId, (de: boolean) => { found: Found[]; learned: Learned[] }> = {
  flat: (de) => {
    const light = de ? "Flurlicht bei Bewegung" : "Hallway light on motion";
    return {
      found: [
        { id: "hallway_light", name: light, verdict: "clash", from: "ha", icon: "motion", does: de ? "Bewegung macht Licht, 2 Min. danach geht es aus." : "Motion turns the light on, 2 min later it goes off.", lamps: ["hallway_ceiling"], match: { by: "motion" }, runs: 64 },
        { id: "bed_button", name: de ? "Taster am Bett" : "Button by the bed", verdict: "hand", from: "ha", icon: "button", does: "", lamps: ["bedroom_bedside"] },
      ],
      learned: [{ what: "after", minutes: 2, from: light }],
    };
  },
  house: (de) => {
    const wake = de ? "Aufstehlicht" : "Wake-up light", motion = de ? "Flur bei Bewegung" : "Hallway on motion", night = de ? "Gute Nacht" : "Good night", quiet = de ? "Handys leise" : "Phones quiet";
    return {
      found: [
        { id: "wake_up", name: wake, verdict: "clash", from: "ha", icon: "waking", does: de ? "An Arbeitstagen wird es am Bett bis 06:15 langsam hell." : "On workdays it slowly gets bright by the bed until 06:15.", lamps: ["bedside_left", "bedside_right"], match: { by: "wake" }, runs: 8 },
        { id: "hue_hallway", name: motion, verdict: "clash", from: "hue", icon: "motion", does: de ? "Bewegung macht Licht, 4 Min. danach geht es aus." : "Motion turns the light on, 4 min later it goes off.", lamps: ["hallway_ceiling"], match: { by: "motion" }, runs: 96 },
        { id: "good_night", name: night, verdict: "more", from: "ha", icon: "night", does: de ? "Um 22:45 geht das Licht im Wohnzimmer aus." : "At 22:45 the light in the living room goes off.", lamps: ["sofa_strip", "tv_strip", "reading_lamp", "arc_lamp"], also: de ? ["Rollo Garten schließen", "Meldung an Sam"] : ["Close the garden blind", "Message to Sam"], match: { by: "phase", phase: "night" }, runs: 10, returns: true },
        { id: "coming_home", name: de ? "Nach Hause kommen" : "Coming home", verdict: "clash", from: "ha", icon: "arrive", does: de ? "Kommt jemand im Dunkeln heim, geht die linke Pendellampe an." : "When somebody comes home in the dark, the left pendant goes on.", lamps: ["pendant_1"], runs: 7 },
        { id: "weather", name: de ? "Licht nach Wetter" : "Light by weather", verdict: "unsure", from: "ha", icon: "weather", does: de ? "Schaltet am Tag Lampen, je nach Wetter." : "Switches lamps during the day, depending on the weather.", lamps: ["living_spot_1"], runs: 5 },
        { id: "unknown_terrace", name: "", verdict: "other", from: "outside", icon: "help", does: de ? "Meist geht sie gegen 22:00 aus." : "It mostly goes off around 22:00.", lamps: ["terrace_wall"], runs: 9 },
        { id: "wall_button", name: de ? "Wandschalter Arbeitszimmer" : "Wall button in the study", verdict: "hand", from: "ha", icon: "button", does: "", lamps: ["desk_lamp"] },
        { id: "smoke", name: de ? "Bei Rauch alles hell" : "All lights on when there is smoke", verdict: "safety", from: "ha", icon: "smoke", does: "", lamps: [] },
        { id: "christmas", name: de ? "Weihnachtslicht" : "Christmas lights", verdict: "off", from: "ha", icon: "tree", does: "", lamps: ["terrace_string_lights"] },
      ],
      learned: [
        { what: "time", phase: "waking", at: 375, days: "work", from: wake }, { what: "wake", lamps: ["bedside_left", "bedside_right"], from: wake },
        { what: "time", phase: "night", at: 1365, days: "all", from: night }, { what: "after", minutes: 4, from: motion }, { what: "quiet", start: 1335, end: 390, from: quiet },
      ],
    };
  },
};

/** The same homes the test Home Assistant uses, as TARS would find them there. */
export function inventory(id: HomeId | "empty", lang: Lang, bridge = false): Inventory {
  const inv = base(id === "empty" ? "flat" : id, lang), de = lang === "de";
  if (id === "empty") { inv.areas = []; inv.groups = []; inv.found = []; inv.learned = []; inv.people = []; for (const d of inv.devices) delete d.area; }
  if (bridge && !inv.hue) {
    inv.hue = true;
    inv.devices.push(...BRIDGE.lamps.map(([key, , en, ger, can]) => ({ id: key, name: de ? ger : en, kind: "light" as Kind, can, hue: true })));
    inv.groups.push(...BRIDGE.rooms.map(([key, en, ger, icon]) => ({ id: `hue_${key}`, name: de ? ger : en, source: "hue_room" as const, area: key, icon, members: BRIDGE.lamps.filter((l) => l[1] === key).map((l) => l[0] as string) })));
  }
  return inv;
}
/** One entry of dev/homes/*.yaml as TARS would find it. A camera says how TARS gets its pictures, and `by` which recorder. */
export function device(d: any, name: string): Inventory["devices"][number] {
  const kind = d.kind as Kind, camera = kind === "camera" ? { camera: { how: d.how ?? "video", ...(d.by ? { by: d.by as string } : {}), saves: !!d.saves }, entities: { main: `camera.${d.id}` } }
    // some sensors measure the light as well, as far as these homes show it
    : d.state?.lux >= 30 ? { entities: { lux: `sensor.${d.id}_illuminance` } } : {};
  return { id: d.id, name, kind, area: d.area, can: d.can, hue: d.via === "hue", ...(d.via === "hue" && d.can === "color" ? { candle: true } : {}), power: d.power, ...camera };
}
/** the played day is one in winter, in minutes of the day */
export const SUN = { rise: 500, set: 992 };
function base(id: HomeId, lang: Lang): Inventory {
  const h = HOMES[id], n = (x: any) => x.name[lang] as string;
  return {
    name: n(h),
    floors: (h.floors ?? []).map((f: any) => ({ id: f.id, name: n(f), level: f.level })),
    areas: h.areas.map((a: any) => ({ id: a.id, name: n(a), icon: a.icon, floor: a.floor })),
    devices: h.devices.map((d: any) => device(d, n(d))),
    groups: h.groups.map((g: any) => ({ id: g.id, name: n(g), source: g.source, area: g.area, members: g.members })),
    people: h.persons.map((p: any) => ({ id: p.id, name: p.name, phone: p.phone, tracked: true })),
    ...FOUND[id](lang === "de"),
    hue: !!h.hue_bridge,
    outside: { https: !!h.guest, proxy: false },
    sun: SUN,
  };
}
