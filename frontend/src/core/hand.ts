// Everything people do by hand. A tap shows at once, without waiting for the lamp, and can be taken back.
import { domainOf, type Ent, type States } from "./live";
import type { Tone } from "./tone";

export type Call = (domain: string, service: string, data: Record<string, unknown>, entities: string[]) => Promise<unknown>;
/** How long a tap counts more than what Home Assistant says. Lamps need a moment, and report steps in between. */
const TRUST = 2600, PACE = 180;
interface Wish { state?: string; attributes?: Record<string, unknown>; until: number }
interface Slide { timer?: number; last: number; next?: () => void }
export interface LightWish { level?: number; tone?: Tone; effect?: string; white?: boolean }

const said = (w: LightWish): Record<string, unknown> => ({
  ...(w.level !== undefined ? { brightness_pct: w.level } : {}),
  ...(w.tone ? ("k" in w.tone ? { color_temp_kelvin: Math.round(w.tone.k) } : { hs_color: [w.tone.h, w.tone.s] }) : {}),
  ...(w.effect ? { effect: w.effect } : {}),
  ...(w.white ? { white: true } : {}),
});
const seen = (w: LightWish): Record<string, unknown> => ({
  ...(w.level !== undefined ? { brightness: Math.round(w.level * 2.55) } : {}),
  ...(w.tone ? ("k" in w.tone ? { color_mode: "color_temp", color_temp_kelvin: w.tone.k } : { color_mode: "hs", hs_color: [w.tone.h, w.tone.s] }) : {}),
});

const LOOK = ["brightness", "color_mode", "color_temp_kelvin", "hs_color"];
const shown = (a: Record<string, unknown>) => Object.fromEntries(LOOK.flatMap((k) => (a[k] === undefined || a[k] === null ? [] : [[k, a[k]]])));

export class Hand {
  private wishes = new Map<string, Wish>();
  private slides = new Map<string, Slide>();
  private base: States = {};
  /** how each lamp was when it was last on. Home Assistant forgets that while a lamp is off. */
  private lit = new Map<string, Record<string, unknown>>();
  private timer = 0;
  private told = 0;
  /** `changed` draws again, `failed` tells the person. */
  constructor(private readonly call: Call, private readonly changed: () => void, private readonly failed: () => void) {}

  /** The states with everything on top that was just done by hand. */
  over(states: States): States {
    if (this.base !== states) for (const id in states) if (id.startsWith("light.") && states[id]!.state === "on" && this.base[id] !== states[id]) this.lit.set(id, shown(states[id]!.attributes));
    this.base = states;
    const now = Date.now(), result = { ...states };
    for (const [id, w] of this.wishes) {
      const e = states[id];
      if (w.until <= now || !e || e.state === "unavailable") this.wishes.delete(id);
      else result[id] = { ...e, state: w.state ?? e.state, attributes: { ...e.attributes, ...w.attributes } };
    }
    return result;
  }
  private wish(ids: string[], state: string | undefined, attributes?: Record<string, unknown>) {
    // the parts of a strip show a new colour at once, too
    const colored = attributes && ("hs_color" in attributes || "color_temp_kelvin" in attributes);
    for (const id of colored ? ids.flatMap((id) => [id, ...((this.base[id]?.attributes.entity_id as string[] | undefined) ?? [])]) : ids) {
      const before = this.wishes.get(id) ?? (state === "on" && this.base[id]?.state === "off" ? { attributes: this.lit.get(id) } as Partial<Wish> : undefined);
      this.wishes.set(id, { state: state ?? before?.state, attributes: { ...before?.attributes, ...attributes }, until: Date.now() + TRUST });
    }
    clearTimeout(this.timer);
    this.timer = window.setTimeout(this.changed, TRUST + 20);
    this.changed();
  }
  /** Any action. `state` and `attributes` are what it will look like. */
  async do(service: string, ids: string[], data: Record<string, unknown> = {}, state?: string, attributes?: Record<string, unknown>): Promise<boolean> {
    const live = ids.filter((id) => this.base[id] && this.base[id]!.state !== "unavailable");
    if (!live.length) return false;
    if (state !== undefined || attributes) this.wish(live, state, attributes);
    const [domain, name] = service.split(".");
    try { await this.call(domain, name, data, live); return true; } catch {
      for (const id of live) this.wishes.delete(id);
      this.changed();
      // one tap may fail in several places: that is said once
      if (Date.now() - this.told > 1000) { this.told = Date.now(); this.failed(); }
      return false;
    }
  }
  /** Lamps and sockets, mixed. */
  async turn(ids: string[], on: boolean, wish: LightWish = {}): Promise<boolean> {
    const by = Map.groupBy(ids, domainOf);
    const done = await Promise.all([...by].map(([domain, group]) => this.do(`${domain}.turn_${on ? "on" : "off"}`, group, on && domain === "light" ? said(wish) : {}, on ? "on" : "off", on && domain === "light" ? seen(wish) : {})));
    return done.every(Boolean);
  }
  /** While a finger moves: shows at once, sends at most a few times a second, and always the last value. */
  slide(key: string, ids: string[], wish: LightWish, end = false) {
    this.wish(ids, "on", seen(wish));
    const send = () => { void this.turn(ids, true, wish); };
    const s = this.slides.get(key) ?? { last: 0 };
    this.slides.set(key, s);
    clearTimeout(s.timer); s.timer = undefined;
    const wait = PACE - (Date.now() - s.last);
    if (end || wait <= 0) { s.last = Date.now(); send(); if (end) this.slides.delete(key); } else s.timer = window.setTimeout(() => { s.last = Date.now(); s.timer = undefined; send(); }, wait);
  }

  /** The same for several lamps that each get a brightness of their own. */
  levels(key: string, to: Record<string, number>, end = false) {
    const same = Map.groupBy(Object.entries(to), ([, level]) => level);
    let i = 0;
    // fewer different values than a moment ago: what is left over must not be sent later
    for (const [k, s] of this.slides) if (k.startsWith(`${key}/`) && +k.slice(key.length + 1) >= same.size) { clearTimeout(s.timer); this.slides.delete(k); }
    for (const [level, group] of same) this.slide(`${key}/${i++}`, group.map(([id]) => id), { level }, end);
  }

  /** Remembers how these are right now. The answer brings them back. */
  before(ids: string[]): () => Promise<void> {
    const was = this.over(this.base), kept = ids.flatMap((id) => (was[id] ? [was[id] as Ent] : []));
    return async () => {
      // a strip that was white comes back as a whole, not part by part
      const white = new Set(kept.flatMap((e) => (e.attributes.color_mode === "color_temp" ? (e.attributes.entity_id ?? []) : [])));
      const off = kept.filter((e) => e.state === "off"), on = kept.filter((e) => e.state === "on" && !white.has(e.entity_id));
      // lamps that were the same go together, so they come back at the same moment
      const same = Map.groupBy(on, (e) => JSON.stringify(this.wishOf(e)));
      await Promise.all([off.length ? this.turn(off.map((e) => e.entity_id), false) : undefined, ...[...same].map(([wish, group]) => this.turn(group.map((e) => e.entity_id), true, JSON.parse(wish)))]);
    };
  }
  private wishOf(e: Ent): LightWish {
    const a = e.attributes;
    if (domainOf(e.entity_id) !== "light") return {};
    return {
      ...(a.color_mode === "white" ? { white: true } : {}),
      ...(a.brightness ? { level: Math.max(1, Math.round(a.brightness / 2.55)) } : {}),
      ...(a.color_mode === "color_temp" && a.color_temp_kelvin ? { tone: { k: a.color_temp_kelvin } } : a.hs_color && a.color_mode !== "color_temp" ? { tone: { h: a.hs_color[0], s: a.hs_color[1] } } : {}),
      ...(a.effect ? { effect: a.effect } : {}),
    };
  }
}
