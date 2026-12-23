import type { Inventory, Kind, Lang } from "../src/core/model";
import flat from "../../dev/homes/flat.yaml";
import house from "../../dev/homes/house.yaml";

export const HOMES = { flat, house } as Record<"flat" | "house", any>;
export type HomeId = keyof typeof HOMES;

/** What the bridge brings along in a home that had none in Home Assistant so far. */
const BRIDGE = {
  rooms: [["living_room", "Living room", "Wohnzimmer", "mdi:sofa"], ["kitchen", "Kitchen", "Küche", "mdi:pot-steam-outline"], ["bedroom", "Bedroom", "Schlafzimmer", "mdi:bed"]],
  lamps: [["hue_shelf", "living_room", "Shelf strip", "Regalstreifen", "gradient"], ["hue_side", "living_room", "Side lamp", "Beistelllampe", "color"], ["hue_pendant", "kitchen", "Pendant", "Pendellampe", "color"], ["hue_reading", "bedroom", "Reading lamp", "Leselampe", "color"]],
} as const;

/** The same homes the test Home Assistant uses, as TARS would find them there. */
export function inventory(id: HomeId | "empty", lang: Lang, bridge = false): Inventory {
  const inv = base(id === "empty" ? "flat" : id, lang), de = lang === "de";
  if (id === "empty") { inv.areas = []; inv.groups = []; inv.automations = []; inv.people = []; for (const d of inv.devices) delete d.area; }
  if (bridge && !inv.hue) {
    inv.hue = true;
    inv.devices.push(...BRIDGE.lamps.map(([key, , en, ger, can]) => ({ id: key, name: de ? ger : en, kind: "light" as Kind, can, hue: true })));
    inv.groups.push(...BRIDGE.rooms.map(([key, en, ger, icon]) => ({ id: `hue_${key}`, name: de ? ger : en, source: "hue_room" as const, area: key, icon, members: BRIDGE.lamps.filter((l) => l[1] === key).map((l) => l[0] as string) })));
  }
  return inv;
}
function base(id: HomeId, lang: Lang): Inventory {
  const h = HOMES[id], n = (x: any) => x.name[lang] as string;
  return {
    name: n(h),
    floors: (h.floors ?? []).map((f: any) => ({ id: f.id, name: n(f), level: f.level })),
    areas: h.areas.map((a: any) => ({ id: a.id, name: n(a), icon: a.icon, floor: a.floor })),
    devices: h.devices.map((d: any) => ({ id: d.id, name: n(d), kind: d.kind as Kind, area: d.area, can: d.can, hue: d.via === "hue", power: d.power })),
    groups: h.groups.map((g: any) => ({ id: g.id, name: n(g), source: g.source, area: g.area, members: g.members })),
    people: h.persons.map((p: any) => ({ id: p.id, name: p.name, phone: p.phone })),
    automations: (h.automations ?? []).map((a: any) => ({ id: a.id, name: n(a), lamp: a.light })),
    hue: !!h.hue_bridge,
    outside: { https: !!h.guest, proxy: false },
  };
}
