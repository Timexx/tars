// Extras as they look, for the settings: the home and the extras of this person, but nothing in there can do anything.
import type { ExtraField, Extras, FoundExtra, Spot } from "../core/extras";
import type { Home } from "../core/home";
import type { States } from "../core/live";
import type { Connection } from "../core/sync";
import { dated } from "../core/clock";
import type { Lang } from "../core/model";
import { say } from "../core/texts";
import type { Ctx } from "../home/ctx";
import type { ExtraActions, Named } from "../setup/extras";
import { Engine } from "./engine";
import { kit } from "./kit";

/** Only questions, nothing that changes something. */
const ASKS = /^(history\/|recorder\/|logbook\/|weather\/|calendar|get_|config\/.*list)/;

export function extraActions(connection: () => Connection, states: () => States, user: () => Ctx["user"], language: () => Lang = () => "en", load?: ConstructorParameters<typeof Engine>[1]): ExtraActions {
  const ask = (type: string, more: object = {}) => connection().sendMessagePromise<FoundExtra[]>({ type: `tars/extras/${type}`, ...more });
  return {
    list: () => ask("list"),
    turn: (extra, on) => ask("turn", { extra, on }),
    set: (extra, key, value) => ask("set", { extra, key, value }),
    place: (extra, place: Spot, shown) => ask("place", { extra, place, shown }),
    sort: (place: Spot, order) => ask("sort", { place, order }),
    entities: (field) => entitiesFor(states(), field, language()),
    watch(changed) {
      const engine = new Engine(kit, load), stops: Promise<() => Promise<void>>[] = [];
      let home: Home | undefined, over = false;
      const told = () => { if (!over) changed(); };
      engine.addEventListener("change", told);
      stops.push(connection().subscribeMessage<Home>((h) => { home = h; told(); }, { type: "tars/home" }), connection().subscribeMessage<Extras>((e) => engine.hear(e), { type: "tars/extras" }));
      for (const s of stops) s.catch(() => {});
      return {
        ctx: () => home && ({ home, states: states(), t: say(home.language), lang: home.language, now: new Date(), go: () => {}, told: () => {}, show: () => {}, air: () => {}, settings: () => {}, extras: engine, user: user(), listen: () => Promise.resolve(() => Promise.resolve()),
          ask: (m: { type: string }) => (ASKS.test(m.type) ? connection().sendMessagePromise(m) : Promise.reject(new Error("Only shown here"))) } as unknown as Ctx),
        stop: () => { over = true; for (const s of stops) void s.then((end) => end()).catch(() => {}); },
      };
    },
  };
}

/** What fits to a field, by the names people gave. */
export function entitiesFor(states: States, field: ExtraField, lang: Lang = "en"): Named[] {
  const say = (state: string) => (/^\d{4}-\d\d-\d\dT/.test(state) ? dated(state, lang, { weekday: "short", hour: "2-digit", minute: "2-digit" }) : state);
  return Object.entries(states).flatMap(([id, e]): Named[] => {
    const [domain] = id.split("."), a = (e?.attributes ?? {}) as Record<string, unknown>;
    if (!e || (field.domain?.length && !field.domain.includes(domain)) || (field.device_class?.length && !field.device_class.includes(String(a.device_class ?? "")))) return [];
    return [{ id, name: String(a.friendly_name ?? id), now: `${say(e.state)}${a.unit_of_measurement ? `\u202f${String(a.unit_of_measurement)}` : ""}`.slice(0, 24) }];
  });
}
