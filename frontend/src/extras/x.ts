// `x`: what an extra is given each time it is drawn, and everything it can do. These names are a promise, see
// docs/extras.md. Every right is checked by Home Assistant: an extra can never do more than the person who looks.
import { hm } from "../core/clock";
import type { Outline } from "../core/extras";
import { lampsOf, type Home, type ModeName } from "../core/home";
import type { Ctx } from "../home/ctx";
import type { Engine } from "./engine";
import { notes } from "./notes";

/** The home as docs/extras.md describes it. The same as custom_components/tars/extras/outline.py. */
export function outline(home: Home): Outline {
  const on = new Map(home.roomModes.filter((m) => m.on).map((m) => [m.room, m.id]));
  return {
    name: home.name, language: home.language, phase: home.day?.phase ?? null, light: home.light,
    modes: Object.fromEntries(Object.entries(home.modes).map(([mode, m]) => [mode, m!.on])), floors: home.floors,
    rooms: home.rooms.map((r) => ({ id: r.id, name: r.name, icon: r.icon, ...(r.floor ? { floor: r.floor } : {}), lamps: lampsOf(home, r.id).map((d) => d.id), groups: r.groups.map((g) => ({ name: g.name, devices: g.devices })), held: !!r.hold || r.kept !== undefined, until: r.hold ?? null, mode: on.get(r.id) ?? null })),
    devices: home.devices.filter((d) => d.kind !== "camera").map((d) => ({ id: d.id, name: d.name, kind: d.kind, ...(d.room ? { room: d.room } : {}), ...(d.can ? { can: d.can } : {}), light: d.light, entity: d.entities.main, entities: d.entities as Record<string, string> })),
    moments: home.moments.map(({ id, name, icon, room }) => ({ id, name, icon, room })),
    roomModes: home.roomModes.map((m) => ({ id: m.id, name: m.name, icon: m.icon, room: m.room, on: !!m.on, entity: m.entity ?? null })),
    why: home.why as Outline["why"],
  };
}

interface Light { on?: boolean; level?: number; kelvin?: number; rgb?: [number, number, number]; seconds?: number }
type Stop = () => void;
/** What the element around it knows right now. */
export interface Around { ctx: Ctx; engine: Engine; id: string; wide: boolean; room?: string; path?: string; leave(stop: Stop): void }

export function makeX(at: () => Around) {
  const ctx = () => at().ctx, one = () => at().engine.one(at().id);
  /** What was refused can be read later in the settings, and is still told to the extra. */
  const ask = <T,>(message: { type: string; [key: string]: unknown }, doing = message.type) => ctx().ask<T>(message).catch((error: unknown) => { notes.error(at().id, error, doing); throw error; });
  /** What could not be done is also said. */
  const service = (domain: string, name: string, data: object, more: object = {}) => ask({ type: "call_service", domain, service: name, service_data: data, ...more }, `${domain}.${name}`).catch((error: unknown) => { ctx().told(ctx().t("home.failed")); throw error; });
  const way = (path: string) => path.split("/").filter(Boolean).map(encodeURIComponent).join("/"), back = (path: string) => { try { return decodeURIComponent(path); } catch { return path; } };
  const list = <T,>(v: T | T[]) => (Array.isArray(v) ? v : [v]);
  let seen: { home?: Home; is?: Outline } = {};
  /** listening ends by itself when the extra is gone */
  const listen = (message: { type: string; [key: string]: unknown }, heard: (event: unknown) => void): Stop => {
    let over = false, stop: Stop | undefined;
    const end = () => { over = true; stop?.(); stop = undefined; };
    at().leave(end);
    void Promise.resolve(ctx().listen?.(heard, message)).then((s) => { const off = () => void Promise.resolve(s?.()).catch(() => {}); if (over) off(); else stop = off; }, (error) => notes.error(at().id, error, message.type));
    return end;
  };
  return Object.freeze({
    // ---------------------------------------------------------------- what it can know
    get id() { return at().id; },
    get language() { return ctx().lang; },
    get now() { return ctx().now; },
    /** there is room for more beside each other */
    get wide() { return at().wide; },
    get room() { return at().room ?? null; },
    /** what was asked for when its window was opened: "friday" after open("friday"), and at /tars/extra/<id>/friday */
    get path() { return back(at().path ?? ""); },
    get home(): Outline { const home = ctx().home; if (seen.home !== home) seen = { home, is: outline(home) }; return seen.is!; },
    get settings() { return one()?.settings ?? {}; },
    get user() { const u = ctx().user; return { name: u?.name ?? "", admin: !!u?.admin }; },
    get states() { return at().engine.watch(ctx().states); },
    /** the state of an entity, "" while there is none */
    state(entity: unknown): string { return typeof entity === "string" ? (at().engine.watch(ctx().states)[entity]?.state ?? "") : ""; },
    /** "19:00" in the time of the home */
    time(when: unknown): string { const d = when instanceof Date ? when : new Date(typeof when === "number" ? when : String(when ?? "")); return Number.isNaN(d.getTime()) ? "" : hm(d.toISOString(), ctx().lang); },
    /** what was, for so many hours back: for each entity a list of {at, state}. With `every` ("hour", "day") the mean of each,
     *  with {low, high}: for weeks and months, which Home Assistant only keeps like this, and only of what is measured. */
    async history(entities: string | string[], hours = 24, { every }: { every?: "hour" | "day" } = {}): Promise<Record<string, { at: number; state: string; low?: number; high?: number }[]>> {
      const ids = list(entities);
      if (every) {
        const sums = await ask<Record<string, { start: number; mean?: number | null; min?: number | null; max?: number | null }[]>>({ type: "recorder/statistics_during_period", start_time: new Date(Date.now() - hours * 3_600_000).toISOString(), statistic_ids: ids, period: every, types: ["mean", "min", "max"] });
        return Object.fromEntries(ids.map((id) => [id, (sums[id] ?? []).flatMap((p) => (typeof p.mean === "number" ? [{ at: p.start, state: String(p.mean), low: p.min ?? p.mean, high: p.max ?? p.mean }] : []))]));
      }
      const found = await ask<Record<string, { s: string; lu: number }[]>>({ type: "history/history_during_period", start_time: new Date(Date.now() - hours * 3_600_000).toISOString(), entity_ids: ids, minimal_response: true, no_attributes: true });
      return Object.fromEntries(ids.map((id) => [id, (found[id] ?? []).map((x) => ({ at: x.lu * 1000, state: x.s }))]));
    },
    // ---------------------------------------------------------------- what it can do
    light: (lamps: string | string[], wish: Light = {}) => service("tars", "light", { lamps: list(lamps), ...wish }),
    hold: (room: string | string[], how: { until?: string; while?: string } = {}) => service("tars", "hold", { room: list(room), ...how }),
    release: (room: string | string[]) => service("tars", "release", { room: list(room) }),
    play: (moment: string) => service("tars", "play", { moment }),
    /** a mode of the house or of a room, by its name or its id */
    mode(name: string, on = true): Promise<unknown> {
      const home = ctx().home, house = home.modes[name as ModeName], room = home.roomModes.find((m) => m.id === name) ?? home.roomModes.find((m) => m.name.toLowerCase() === name.toLowerCase());
      if (house) return service("switch", on ? "turn_on" : "turn_off", {}, { target: { entity_id: [house.entity] } });
      return room ? ask({ type: "tars/home/mode", mode: room.id, on }) : Promise.reject(new Error(`There is no mode called ${name}`));
    },
    notify: (message: { level?: string; message: string; [key: string]: unknown }) => service("tars", "notify", { level: "normal", ...message }),
    /** any action of Home Assistant: call("light.turn_on", { entity_id: … }) */
    call(action: string, data: object = {}) { const [domain, name] = action.split("."); return service(domain, name ?? "", data); },
    ask: (message: { type: string; [key: string]: unknown }) => ask(message),
    /** an event of Home Assistant. Only administrators may hear all of them */
    listen: (event: string, heard: (event: unknown) => void) => listen({ type: "subscribe_events", event_type: event }, heard),
    subscribe: (message: { type: string; [key: string]: unknown }, heard: (event: unknown) => void) => listen(message, heard),
    memory: Object.freeze({
      get: (key: string): unknown => one()?.memory[key],
      set: (key: string, value: unknown) => ask({ type: "tars/extras/remember", extra: at().id, key, value: value ?? null }),
    }),
    open: (path?: string) => ctx().go(`extra/${at().id}${typeof path === "string" && path ? `/${way(path)}` : ""}`),
    close: () => ctx().go("extra"),
    go: (path: string) => ctx().go(path.replace(/^\/?(tars\/?)?/, "")),
    told: (text: string, undo?: () => unknown) => ctx().told(text, undo),
    draw: () => at().engine.draw(at().id),
    /** a line for whoever repairs it. It is in the settings, beside the mistakes */
    log: (...what: unknown[]) => notes.log(at().id, what),
  });
}
export type X = ReturnType<typeof makeX>;
