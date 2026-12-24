// Played guests for the design preview: what Home Assistant would answer to tars/guests/…, with phones that connect by
// themselves a few seconds after a code is shown. Nobody and nothing is real.
import type { Act, GuestPerson, Scene, Visit, Visits } from "../src/guest/types";
import type { Settings } from "../src/core/model";

const LEVEL: Record<Scene, number> = { bright: 100, cosy: 45, read: 75, night: 8 }, COLOUR: Record<Scene, string> = { bright: "#ffd9b0", cosy: "#ffb56b", read: "#ffcf9e", night: "#ff8a3c" };
const two = (n: number) => String(n).padStart(2, "0");
/** ISO with the offset, as Home Assistant writes it. */
const iso = (d: Date) => { const off = -d.getTimezoneOffset(), sign = off < 0 ? "-" : "+", a = Math.abs(off); return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}T${two(d.getHours())}:${two(d.getMinutes())}:${two(d.getSeconds())}${sign}${two(Math.floor(a / 60))}:${two(a % 60)}`; };
const secret = () => Array.from(crypto.getRandomValues(new Uint8Array(43)), (x) => "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_"[x & 63]).join("");
export const REFUSED = (code: string) => Object.assign(new Error(code), { code });

export class Hosts {
  private list: Visit[] = [];
  private known: { id: string; name: string }[];
  private people = 0;
  private timers: ReturnType<typeof setTimeout>[] = [];
  constructor(private readonly s: Settings, private readonly away: () => boolean, private readonly told: () => void) {
    this.known = [{ id: "kim", name: "Kim" }, { id: "alex", name: "Alex" }];
  }
  stop() { this.timers.forEach(clearTimeout); this.timers = []; }
  private room(id: string) { const { name, icon } = this.s.rooms.find((r) => r.id === id)!; return { id, name, icon }; }
  get rooms(): { room: string; until: string }[] { return this.list.map((v) => ({ room: v.room.id, until: v.until })); }
  get now(): Visits {
    const o = this.s.options.guests, here = new Set(this.list.flatMap((v) => v.people.map((p) => p.id)));
    return { visits: this.list.map((v) => ({ ...v, now: iso(new Date()) })), known: this.known.filter((p) => !here.has(p.id)), rooms: o.rooms.map((r) => this.room(r)), shared: o.shared.map((r) => this.room(r)), why: this.away() ? "away" : null, wifi: true };
  }
  private until(from: Date, days: number) { const d = new Date(from); d.setDate(d.getDate() + days); d.setHours(18, 0, 0, 0); return iso(d); }
  private set(id: string, change: (v: Visit) => Partial<Visit>) { this.list = this.list.map((v) => (v.id === id ? { ...v, ...change(v) } : v)); this.told(); }
  private get(id: unknown) { const v = this.list.find((x) => x.id === id); if (!v) throw REFUSED("visit"); return v; }
  /** Without waiting for the design to be clicked through: somebody is here already. */
  begin(room: string, names: string[]) { this.invite({ room, days: 3, names, known: [], shared: [] }); this.list = this.list.map((v) => ({ ...v, people: v.people.map((p, i) => ({ ...p, phones: i ? 0 : 1, step: i ? null : "done" })) })); }

  private invite(m: { room: string; days: number; names: string[]; known: string[]; shared: string[] }) {
    if (this.away()) throw REFUSED("away");
    if (this.list.some((v) => v.room.id === m.room)) throw REFUSED("room_taken");
    const now = new Date(), id = `visit${this.list.length + 1}`, person = (name: string): GuestPerson => ({ id: `person${++this.people}`, name, phones: 0, step: null });
    const at = (over: object) => ({ on: false, at: "08:00", once: false, by: "", ...over });
    const visit: Visit = {
      id, days: m.days, from: iso(now), until: this.until(now, m.days), now: iso(now), shared: m.shared, room: this.room(m.room),
      people: [...m.known.map((k) => ({ id: k, name: this.known.find((p) => p.id === k)!.name, phones: 1, step: "done" as const })), ...m.names.map(person)],
      light: { on: true, level: 45, scene: "cosy", colour: COLOUR.cosy }, off: at({ on: true, at: "01:00" }), wake: { ...at({ at: "08:30" }), kind: "bright", lead: 20, lasts: { bright: 60, begin: 45 }, again: null, skip: false },
      waking: false, waking_until: null, rising: false, rooms: m.shared.map((r) => ({ ...this.room(r), on: false })), helped: false, dead: false, ...(this.s.options.guests.open[m.room]?.length ? { rest: "off" as const } : {}),
    };
    this.list = [...this.list, visit]; this.told();
    return id;
  }
  /** Each of them scans, puts it on the home screen, joins the Wi-Fi. */
  private arrive(id: string) {
    this.stop();
    const step = (person: string, step: GuestPerson["step"]) => this.set(id, (v) => ({ people: v.people.map((p) => (p.id === person ? { ...p, step, phones: Math.max(1, p.phones) } : p)) }));
    this.get(id).people.filter((p) => !p.phones).forEach((p, i) => (["home", "wifi", "done"] as const).forEach((s, k) => this.timers.push(setTimeout(() => step(p.id, s), 5000 + i * 3500 + k * 5000))));
  }
  private act(id: string, a: Act) {
    this.set(id, (v) => a.what === "scene" ? { light: { on: true, scene: a.value, level: LEVEL[a.value], colour: COLOUR[a.value] } }
      : a.what === "light" ? { light: { ...v.light, on: a.value }, waking: false } : a.what === "level" ? { light: { ...v.light, on: true, level: a.value } }
      : a.what === "off" ? { off: { ...v.off, ...a.value } } : a.what === "wake" ? { wake: { ...v.wake, ...a.value, skip: false } }
      : a.what === "room" ? { rooms: v.rooms.map((r) => (r.id === a.value.id ? { ...r, on: a.value.on } : r)) } : a.what === "rest" ? { rest: a.value ? "on" : "off" } : a.what === "waking" ? { waking: false } : {});
  }
  /** An error has the reason as its code, as over the connection. */
  ask(m: { type: string; [key: string]: any }): unknown {
    switch (m.type.slice("tars/guests/".length)) {
      case "invite": return { visit: this.invite(m as never) };
      case "code": { if (this.away()) throw REFUSED("away"); this.get(m.visit); this.arrive(m.visit); return { url: `https://home.example.org/guest#c=${secret()}`, until: iso(new Date(Date.now() + 15 * 60_000)) }; }
      case "wifi": return { name: "Demo Guest", code: "WIFI:T:WPA;S:Demo Guest;P:only-an-example;;" };
      case "change": { const v = this.get(m.visit), days = m.days ?? v.days; if (Date.parse(this.until(new Date(v.from), days)) <= Date.now()) throw REFUSED("days"); this.set(v.id, () => ({ days, until: this.until(new Date(v.from), days), ...(m.shared ? { shared: m.shared, rooms: m.shared.map((r: string) => ({ ...this.room(r), on: false })) } : {}) })); return null; }
      case "drop": this.set(this.get(m.visit).id, (v) => ({ people: v.people.map((p) => (p.id === m.person ? { ...p, phones: 0, step: null } : p)) })); return null;
      case "end": { const v = this.get(m.visit); this.stop(); this.known = [...v.people.filter((p) => p.phones && !this.known.some((k) => k.id === p.id)).map(({ id, name }) => ({ id, name })), ...this.known]; this.list = this.list.filter((x) => x !== v); this.told(); return null; }
      case "forget": this.known = this.known.filter((p) => p.id !== m.person); this.told(); return null;
      case "help": this.set(this.get(m.visit).id, () => ({ helped: !!m.on })); return null;
      case "do": this.act(this.get(m.visit).id, m as never); return null;
      default: throw REFUSED("unknown_command");
    }
  }
}
