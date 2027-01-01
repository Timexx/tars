// The examples of docs/examples as if they lay in a folder of this home, and the server's side of them: what
// custom_components/tars/extras/shelf.py does, as far as these need it. Two more show what it looks like when something is
// wrong, and what it looks like when one is new.
import type { ExtraField, Extras, FoundExtra, Spot } from "../src/core/extras";
import { OURS, SPOTS } from "../src/core/extras";
import type { Lang } from "../src/core/model";
import type { States } from "../src/core/live";
import { icons, own } from "virtual:own-extras";
import { Engine } from "../src/extras/engine";
import { kit } from "../src/extras/kit";
import binsAbout from "../../docs/examples/bin_day/extra.yaml";
import plantAbout from "../../docs/examples/plant_watch/extra.yaml";
import myAbout from "../../docs/examples/my_extra/extra.yaml";

type Two = { en: string; de: string };
const WRONG = { name: { en: "Aquarium", de: "Aquarium" }, about: { en: "Shows how warm the water is", de: "Zeigt, wie warm das Wasser ist" }, icon: "mdi:fishbowl-outline", by: "Kim", version: "0.1.0", settings: {}, places: { overview: { size: "card" } } };
const EXAMPLES = { bin_day: binsAbout, plant_watch: plantAbout, aquarium: WRONG, my_extra: myAbout } as Record<string, any>;
const FILES = import.meta.glob<{ default?: unknown }>("../../docs/examples/*/main.js");
const WRONG_CODE = import.meta.glob<{ default?: unknown }>("./aquarium.js");
export const load = (address: string) => { const id = /^\/extras\/(\w+)/.exec(address)![1]; return id in own ? own[id].main() : id === "aquarium" ? WRONG_CODE["./aquarium.js"]() : FILES[`../../docs/examples/${id}/main.js`](); };

export class Shelf {
  private mine: Record<string, { on?: boolean; values: Record<string, unknown>; places: Partial<Record<Spot, boolean>>; memory: Record<string, unknown> }> = {
    bin_day: { on: true, values: { pickup: "sensor.next_pickup" }, places: {}, memory: {} },
    plant_watch: { on: true, values: { moisture: "sensor.plant_moisture" }, places: {}, memory: {} },
    aquarium: { on: true, values: {}, places: {}, memory: {} },
  };
  private sorted: Partial<Record<Spot, string[]>> = { overview: ["bin_day", OURS, "aquarium", "plant_watch"] };
  private heard = new Set<(now: Extras) => void>();
  private readonly about: Record<string, any> = EXAMPLES;
  constructor(private readonly lang: Lang, private readonly states: () => States, private readonly write: (id: string, state: string, attributes: object) => void, mine = false) {
    if (mine) {
      // only what somebody is building, above what TARS shows itself
      const ids = Object.keys(own);
      this.about = Object.fromEntries(ids.map((id) => [id, own[id].about]));
      this.mine = Object.fromEntries(ids.map((id) => [id, { on: true, values: { ...own[id].played.settings }, places: {}, memory: {} }]));
      this.sorted = Object.fromEntries(SPOTS.map((p) => [p, [...ids, OURS]]));
      for (const id of ids) for (const [entity, e] of Object.entries(own[id].played.states ?? {})) this.write(entity, e.state, e.attributes ?? {});
      return;
    }
    const day = new Date(Date.now() + 86_400_000); day.setHours(7, 0, 0, 0);
    this.write("sensor.next_pickup", day.toISOString(), { friendly_name: this.say({ en: "Next pickup", de: "Nächste Abholung" }), device_class: "timestamp" });
    this.write("sensor.plant_moisture", "24", { friendly_name: this.say({ en: "Soil of the palm", de: "Erde der Palme" }), device_class: "moisture", unit_of_measurement: "%" });
  }
  private say(text: Two | string) { return typeof text === "string" ? text : text[this.lang]; }
  /** What was, as the one who builds it plays it */
  past(entity: string, from: number, to: number) {
    // the palm of the example dries out a little every day
    if (entity === "sensor.plant_moisture" && !own.plant_watch) return Array.from({ length: 145 }, (_, i) => { const at = to - (144 - i) * ((to - from) / 144); return { at, state: (24 + ((to - at) / 3600_000) * 0.45 + Math.sin(i / 5) * 0.4).toFixed(1) }; });
    for (const id of Object.keys(this.about)) { const all = own[id]?.played.history?.(entity, from, to); if (all?.length) return all; }
    return undefined;
  }
  private one(id: string) { return (this.mine[id] ??= { values: {}, places: {}, memory: {} }); }
  private fields(id: string): ExtraField[] {
    return Object.entries(this.about[id].settings ?? {}).map(([key, f]: [string, any]) => ({ ...f, key, name: this.say(f.name), optional: !!f.optional, ...(f.domain ? { domain: [f.domain].flat() } : {}) }));
  }
  private values(id: string) { return { ...Object.fromEntries(this.fields(id).filter((f) => f.default !== undefined).map((f) => [f.key, f.default])), ...this.one(id).values }; }
  private missing(id: string) { const v = this.values(id); return this.fields(id).filter((f) => !f.optional && v[f.key] === undefined).map((f) => f.key); }
  private places(id: string) { return Object.fromEntries(SPOTS.filter((p) => p in this.about[id].places).map((p) => [p, this.one(id).places[p] ?? true])); }

  found(): FoundExtra[] {
    return Object.entries(this.about).map(([id, a]) => ({ id, name: this.say(a.name), about: this.say(a.about), icon: a.icon, by: a.by, version: a.version, new: this.one(id).on === undefined, on: !!this.one(id).on, fields: this.fields(id), values: this.values(id), missing: this.missing(id), places: this.places(id), dialog: "dialog" in a.places, gives: Object.keys(a.gives ?? {}) }));
  }
  now(): Extras {
    const on = Object.keys(this.about).filter((id) => this.one(id).on), six = new Date(); six.setHours(19, 0, 0, 0);
    if (six.getTime() < Date.now()) six.setDate(six.getDate() + 1);
    return {
      extras: on.map((id) => ({ id, name: this.say(this.about[id].name), icon: this.about[id].icon, places: Object.fromEntries(Object.entries(this.places(id)).filter(([, yes]) => yes).map(([p]) => [p, this.about[id].places[p]?.size ?? "card"])), settings: this.values(id), memory: this.one(id).memory, ...("dialog" in this.about[id].places ? { dialog: this.about[id].places.dialog?.wide ? ("wide" as const) : ("plain" as const) } : {}), ...(this.missing(id).length ? { missing: true } : { main: `/extras/${id}/main.js` }) })),
      order: Object.fromEntries(SPOTS.map((p) => { const row = this.sorted[p] ?? [OURS]; return [p, [...row, ...on.filter((id) => !row.includes(id))].filter((id) => id === OURS || on.includes(id))]; })),
      status: [],
      next: on.includes("bin_day") && !own.bin_day ? [{ text: this.say(this.about.bin_day.gives.next.text), at: six.toISOString() }] : [],
      warn: on.includes("plant_watch") && !own.plant_watch && Number(this.states()["sensor.plant_moisture"]?.state) < Number(this.values("plant_watch").dry) ? [{ text: this.say(this.about.plant_watch.gives.warn.text), extra: this.say(this.about.plant_watch.name) }] : [],
    };
  }
  listen(heard: (now: Extras) => void) { this.heard.add(heard); heard(this.now()); return Promise.resolve(() => { this.heard.delete(heard); return Promise.resolve(); }); }
  ask(m: any): unknown {
    const one = m.extra ? this.one(m.extra) : undefined;
    switch (m.type.slice(12)) {
      case "turn": one!.on = m.on; break;
      case "set": one!.values = { ...one!.values, [m.key]: m.value ?? undefined }; break;
      case "place": one!.places = { ...one!.places, [m.place]: m.shown }; break;
      case "sort": this.sorted[m.place as Spot] = m.order; break;
      case "remember": one!.memory = { ...one!.memory, [m.key]: m.value ?? undefined }; break;
    }
    for (const heard of this.heard) heard(this.now());
    return this.found();
  }
}
/** The icons of Home Assistant, which extras name as "mdi:…" */
async function signs() {
  const all = await icons?.();
  if (!all || customElements.get("ha-icon")) return;
  customElements.define("ha-icon", class extends HTMLElement {
    set icon(name: string) { const d = all[name.replace(/[:-]+(\w)/g, (_, c: string) => c.toUpperCase())] ?? all.mdiPuzzleOutline; this.innerHTML = `<svg viewBox="0 0 24 24" style="display:block;width:100%;height:100%;fill:currentColor"><path d="${d}"/></svg>`; }
  });
}
export function engineOf(shelf: Shelf) { const e = new Engine(kit, load); void shelf.listen((now) => e.hear(now)); void signs().then(() => e.tell()); return e; }
