// <tars-page>: the content of one page. The assistant and the settings use the same pages,
// they only put a different frame around them.
import { LitElement, css, html, nothing, type PropertyValues, type TemplateResult } from "lit";
import {
  OFFERED, LEVELS, CURVE, PHASES, adopt, canDecide, clock, cover, devicesIn, dropRoom, filming, homeless, isLamp, keep, leftOut, knownRooms, limits, missing, movePhase, nameOf, needsSecond, outcome, phaseAt, replay, rivals, suggest, takeOver,
  type DayPlan, type Device, type Found, type Inventory, type Lang, type Level, type Move, type Phase, type Room, type Settings,
} from "../core/model";
import { lightAt, type Mode } from "../core/curve";
import { PHASE_COLOR } from "../core/ribbon";
import "./ai";
import type { AiActions } from "./ai";
import "./help";
import "./look";
import type { Ask, PageId } from "../core/flow";
import { Follow } from "../core/follow";
import type { Space } from "../core/camera";
import type { Place, Store } from "../core/store";
import { listed, say, type Key, type Say } from "../core/texts";
import { compose } from "../core/compose";
import "../moments/list";
import "./room-modes";
import type { TryMode } from "./room-modes";
import "./extras";
import type { ExtraActions } from "./extras";
import { sensorChips } from "./cameras";
import { apartRows, apartSheet, apartStyle, wakeRows, wakeSheet, wakeWhen, type Desk } from "./apart";
import { box, boxStyle, line, lines, roomLine } from "./box";
import { same } from "../core/review";
import type { Live } from "../moments/editor";
import { keyed } from "lit/directives/keyed.js";
import { bridgeArt, artStyle, featureArt, frontArt, lookArt, nextDoorArt, plainArt, stripArt, syncArt, wayArt } from "../ui/art";
import "../ui/curve";
import { tone } from "../ui/curve";
import "../ui/day";
import "../ui/gather";
import type { Loose, Row } from "../ui/gather";
import type { TarsDay } from "../ui/day";
import "../ui/slide";
import { ROOM_ICONS, icon, roomIcon, type IconName } from "../ui/icons";
import { WORK, style } from "../ui/style";
import { haptic } from "../ui/motion";
import type { Pairing } from "../core/bridge";

/** What only the surroundings can do. The preview plays it, the integration does it. */
export interface Actions {
  blink(device: string): void;
  /** setting up with an AI. Missing where it can't be done. */
  ai?: AiActions;
  /** Waits for the button on the bridge. `left` hears how many seconds remain. */
  pairBridge(left: (seconds: number) => void): Pairing & { press?(): void };
  /** TARS takes its scenes off the bridge and forgets the key. */
  unpairBridge(): Promise<boolean>;
  /** how the pairing really stands. "lost": the bridge does not know TARS any more */
  bridge?(): Promise<{ paired: boolean; lost: boolean }>;
  /** what helps to find a mistake, without a name or an address. Missing where there is none */
  report?(): Promise<string>;
  /** whether a phone got it */
  testMessage(): Promise<boolean>;
  /** Starts TARS. "backup": the backup before it didn't work, nothing was started. */
  start?(): Promise<"ok" | "backup" | "failed">;
  /** Home Assistant opens with TARS, or as before. False: it didn't work. */
  front?(on: boolean): Promise<boolean>;
  /** A new yes to one that didn't work, or that somebody switched on again. */
  tryAgain?(found: string): Promise<boolean>;
  /** what works here already. Without it, everything does. */
  can?: { hue: boolean };
  /** plays a light moment with the real lamps. Missing until there are some. */
  live?: Live;
  /** the light of a room mode with the real lamps, and the way back. Missing until there are some. */
  mode?: TryMode;
  /** what people have built themselves. Missing where there is no Home Assistant to ask. */
  extras?: ExtraActions;
  /** what a light sensor says right now. Missing where there is none to ask */
  lux?(entity: string): number | undefined;
  /** the still picture of a camera, as Home Assistant hands it out. Missing where there is none */
  picture?(entity: string): string | undefined;
  /** the disk with the recordings, for administrators. Fails while there are no cameras. */
  space?(): Promise<Space>;
  /** how many recordings keeping them only this many months would delete */
  older?(months: number): Promise<number>;
  /** a test report with every chosen camera. Fails if TARS can't. */
  tryCameras?(): Promise<void>;
  leave(): void;
  /** a page of Home Assistant where something for TARS is set: its network, or the password of the Wi-Fi for guests */
  open?(where: "network" | "password"): void;
}

type Sheet = "" | "room" | "new" | "merge" | "move" | "device" | "group" | "sure" | "look" | "apart" | "waking";
/** An example of a day off, for people who have no times of their own for it yet. */
const later = (plan: DayPlan): DayPlan => ([["night", 60], ["winddown", 60], ["evening", 30], ["day", 90], ["active", 90], ["waking", 90], ["early", 60]] as [Phase, number][]).reduce((p, [phase, by]) => movePhase(p, { phase, to: p[phase] + by }), plan);
const ROOM_TYPES: [Key, string][] = [
  ["type.living", "mdi:sofa"], ["type.kitchen", "mdi:pot-steam-outline"], ["type.dining", "mdi:silverware-fork-knife"], ["type.bedroom", "mdi:bed"],
  ["type.child", "mdi:baby-face-outline"], ["type.study", "mdi:desk"], ["type.bath", "mdi:shower"], ["type.hall", "mdi:door"],
  ["type.stairs", "mdi:stairs"], ["type.laundry", "mdi:washing-machine"], ["type.garage", "mdi:garage-variant"], ["type.outside", "mdi:flower-outline"],
];
const mouse = () => matchMedia("(hover: hover) and (pointer: fine)").matches;

export class TarsPage extends LitElement {
  static properties = {
    store: { attribute: false }, page: { type: String }, act: { attribute: false }, inSettings: { type: Boolean }, moment: {},
    _sheet: { state: true }, _finer: { state: true }, _room: { state: true }, _sel: { state: true }, _toast: { state: true }, _looked: { state: true }, _free: { state: true },
    _pair: { state: true }, _left: { state: true }, _how: { state: true }, _held: { state: true }, _phone: { state: true }, _front: { state: true }, _lost: { state: true }, _again: { state: true }, _over: { state: true }, _drag: { state: true }, _demo: { state: true }, _typed: { state: true },
  };
  store!: Store;
  page: PageId = "language";
  act!: Actions;
  inSettings = false;
  /** the light moment that is being worked on */
  moment = "";

  private _sheet: Sheet = "";
  private _finer = new Set<string>();
  /** the automation that is being decided about */
  private _about = "";
  private _room = "";
  private _sel = new Set<string>();
  private _toast: { text: string; undo: boolean } | null = null;
  private _looked = false;
  private _free = false;
  private _pair: "" | "wait" = "";
  private _left = 30;
  /** how the last try to pair ended, if it did not work */
  private _how: "" | "late" | "failed" | "old" | "busy" = "";
  /** what the bridge says about the pairing, once it is known */
  private _held?: { paired: boolean; lost: boolean };
  private _phone = false;
  /** the answer about the start page, while Home Assistant is being changed. `_lost`: it did not work */
  private _front: "" | "yes" | "no" = "";
  private _lost = false;
  private _again = "";
  private _over = "";
  private _drag: { id: string; x: number; y: number } | null = null;
  private _typed = "";
  /** The first device shows how dragging works, until the person has done it once. */
  private _demo: { id: string; x: number; y: number; w: number; dx: number; dy: number } | null = null;
  private static canDrag = false;
  private _timers: Record<string, number> = {};
  private _pairing?: ReturnType<Actions["pairBridge"]>;
  /** the time that is being looked at or moved, and the one that is passing by while the day plays */
  private _look: Phase = "waking";
  private _pass?: Phase;
  /** the mode whose light is shown */
  private _mode: Mode = "normal";

  private get s() { return this.store.s; }
  private get inv(): Inventory { return this.store.inv; }
  private get t(): Say { return say(this.s.language); }

  private _changed = (e: Event) => {
    const label = (e as CustomEvent<string>).detail;
    if (label) this.say(label, true);
    this.requestUpdate();
  };
  protected follow = new Follow(this, () => this.store, this._changed);
  connectedCallback() {
    super.connectedCallback();
    this.addEventListener("keydown", this._keys);
  }
  disconnectedCallback() {
    super.disconnectedCallback();
    this.removeEventListener("keydown", this._keys);
    this.stopDemo();
    Object.values(this._timers).forEach(clearTimeout);
    this._pairing?.cancel();
  }
  private _keys = (e: KeyboardEvent) => {
    if (e.key !== "Escape") return;
    if (this._sheet) { e.stopPropagation(); this.close(); } else if (this._sel.size) { e.stopPropagation(); this._sel = new Set(); }
  };
  willUpdate(c: PropertyValues) {
    // what is marked can be gone from Home Assistant by now
    const there = [...this._sel].filter((id) => this.inv.devices.some((d) => d.id === id));
    if (there.length < this._sel.size) { this._sel = new Set(there); if (!there.length && ["move", "device", "group"].includes(this._sheet)) this.close(); }
    if (c.has("page")) {
      this._sheet = ""; this._finer = new Set(); this._sel = new Set(); this._phone = false; this._toast = null;
      if (this.page === "rooms" && !this.inSettings && !this._looked) this.later("look", () => (this._looked = true), 2200);
      this.stopDemo(); this.giveUp(); this._how = "";
      if (this.page === "hue") this.askBridge();
      if (this.page === "devices") this.later("demo", () => this.startDemo(), 900);
    }
  }
  private later(key: string, fn: () => void, ms: number) { clearTimeout(this._timers[key]); this._timers[key] = window.setTimeout(fn, ms); }
  private say(text: string, undo = false) { this._toast = { text, undo }; this.later("toast", () => (this._toast = null), undo ? 7000 : 4000); }
  private emit(name: string, detail?: unknown) { this.dispatchEvent(new CustomEvent(name, { detail, bubbles: true, composed: true })); }
  private go(place: Partial<Place>) { this.emit("go", place); }
  private open(sheet: Sheet, room = "") {
    // "More" in a sheet begins closed. What is open on the page below stays, for whoever comes back to it.
    this._sheet = sheet; this._finer = new Set([...this._finer].filter((key) => key !== "apart"));
    if (room) this._room = room;
    this.updateComplete.then(() => this.renderRoot.querySelector<HTMLElement>(".sheet")?.focus({ preventScroll: true }));
  }
  private close() { this._sheet = ""; this._typed = ""; }

  // ------------------------------------------------------------------ building blocks

  private head(title: string, lead?: string, more: unknown = nothing) { return html`<header><h1 class="h">${title}</h1>${lead ? html`<p class="lead">${lead}</p>` : nothing}${more}</header>`; }
  private toggle(o: { on: boolean; title: string; sub?: string; icon?: TemplateResult; disabled?: boolean; flip: () => void }) {
    return html`<button class="r ${o.on ? "on" : ""}" role="switch" aria-checked=${o.on} ?disabled=${o.disabled} @click=${o.flip}>
      ${o.icon ? html`<span class="disc">${o.icon}</span>` : nothing}<span class="t"><b>${o.title}</b>${o.sub ? html`<small>${o.sub}</small>` : nothing}</span><span class="sw"></span></button>`;
  }
  private segment<V extends string | number>(label: string, options: [V, string][], value: V, pick: (v: V) => void) {
    return html`<div class="seg" role="radiogroup" aria-label=${label}>${options.map(([v, text]) => html`<button role="radio" aria-checked=${v === value} @click=${() => pick(v)}>${text}</button>`)}</div>`;
  }
  /** Says where a suggestion comes from, as long as it is still the one that was taken over. */
  private taken(from?: string) { return from ? html`<p class="taken">${icon("check", 16)}<span>${this.t("learned.from", from)}</span></p>` : nothing; }
  private pick(name: string, on: boolean, flip: () => void, image?: TemplateResult) {
    return html`<button class="chip" aria-pressed=${on} @click=${flip}>${image ?? nothing}${name}</button>`;
  }
  private time(value: number, set: (v: number) => void, label: string, range?: [number, number]) {
    const step = 15;
    const parse = (e: Event) => {
      const el = e.target as HTMLInputElement, d = el.value.replace(/\D/g, ""), n = d.length <= 2 ? +d * 60 : +d.slice(0, -2) * 60 + +d.slice(-2);
      if (d && n < 1440 && +d.slice(-2) < 60) set(range && Math.abs(n + 1440 - value) < Math.abs(n - value) ? n + 1440 : n);
      el.value = clock(this.pending ?? value);
      this.requestUpdate();
    };
    return html`<span class="time"><button class="round" aria-label=${this.t("house.earlier", label)} ?disabled=${!!range && value <= range[0]} @click=${() => set(value - step)}>${icon("minus")}</button>
      <input class="num" inputmode="numeric" aria-label=${label} .value=${clock(value)} @change=${parse} @focus=${(e: Event) => (e.target as HTMLInputElement).select()}>
      <button class="round" aria-label=${this.t("house.later", label)} ?disabled=${!!range && value >= range[1]} @click=${() => set(value + step)}>${icon("plus")}</button></span>`;
  }
  private pending?: number;
  /** What the sheets for one room and for one lamp need of this page. */
  private get desk(): Desk {
    return { t: this.t, s: this.s, inv: this.inv, change: (what) => this.store.change(what), segment: (a, b, c, e) => this.segment(a, b, c, e), pick: (a, b, c, e) => this.pick(a, b, c, e), time: (a, b, c, e) => this.time(a, b, c, e), lux: this.act.lux };
  }
  private flip(list: string[], id: string) { const i = list.indexOf(id); if (i < 0) list.push(id); else list.splice(i, 1); }
  private roomName(id?: string) { return this.s.rooms.find((r) => r.id === id)?.name ?? ""; }
  private kind(d: Device) {
    return this.t(d.kind === "light" && d.can === "gradient" ? "kind.light.gradient" : d.kind === "plug" && isLamp(d, this.s) ? "kind.plug.lamp" : (`kind.${d.kind}` as Key));
  }
  private deviceIcon(d: Device, size = 20) { return icon(d.kind === "light" && d.can === "gradient" ? "strip" : d.kind === "plug" && isLamp(d, this.s) ? "bulb" : (d.kind as IconName), size); }

  // ------------------------------------------------------------------ start

  private language() {
    const pick = (l: Lang) => this.store.change((s) => (s.language = l));
    return html`${this.head(this.inSettings ? this.t("settings.language") : this.s.language === "de" ? "Hallo. Hello." : "Hello. Hallo.", this.t("language.lead"))}
      <div class="stack">${(["de", "en"] as const).map((l) => html`<button class="big" role="radio" aria-checked=${this.s.language === l} lang=${l} @click=${() => pick(l)}><b>${l === "de" ? "Deutsch" : "English"}</b><i>${icon("check")}</i></button>`)}</div>`;
  }
  /** Why it is worth it, shown with what this home already has. */
  private why() {
    const t = this.t, s = this.s, inv = this.inv, plan = s.house.plan.work, quiet = inv.learned.find((l) => l.what === "quiet");
    const by = (what: string) => inv.found.find((f) => canDecide(f) && f.match && (f.match.by === "phase" ? f.match.phase : f.match.by) === what);
    const parts: { row: Row; now?: Loose }[] = ([["wake", "waking", clock(plan.waking)], ["motion", "motion", t("ask.minutes", s.options.motion.minutes)], ["night", "night", clock(plan.night)]] as const).filter(([what]) => what !== "motion" || !missing("motion", inv)).map(([what, i, value]) => {
      const f = by(what);
      return { row: { icon: i, name: t(`why.row.${what}`), value }, now: f && { icon: f.icon as IconName, name: f.name, place: t(f.from === "hue" ? "why.from.hue" : "why.from.ha") } };
    });
    parts.push({ row: { icon: "bell", name: t("why.row.quiet"), value: clock(s.messages.quiet.from) }, now: quiet && { icon: "bell", name: quiet.from, place: t("why.from.ha") } });
    const sorted = [...parts.filter((p) => p.now), ...parts.filter((p) => !p.now)], there = inv.found.length > 0;
    const good = (i: IconName, k: "see" | "change" | "ready") => html`<div class="card good"><span class="disc on">${icon(i)}</span><span class="t"><b>${t(`why.${k}`)}</b><small>${t(`why.${k}.sub`)}</small></span></div>`;
    return html`${this.head(t("why.title"), t(there ? "why.lead" : "why.lead.new"))}
      <tars-gather .loose=${sorted.flatMap((p) => p.now ?? [])} .rows=${sorted.map((p) => p.row)} .words=${{ today: t("why.today"), with: t("why.with"), fresh: t("why.fresh") }}></tars-gather>
      ${this.curveCard(this._mode === "holiday" ? later(plan) : plan, s.house.skip.work, true)}
      <div class="goods">${good("dashboard", "see")}${good("edit", "change")}${good("check", "ready")}</div>
      ${there ? html`<p class="hint calm">${icon("guard")}<span>${t("why.stays")}</span></p>` : nothing}`;
  }
  /** When the sun sets today, if the light goes by it. */
  private sunset(skip: Phase[]) { return this.s.house.dusk && !skip.includes("evening") ? this.inv.sun?.set ?? undefined : undefined; }
  /** The light through the day, and what holiday, guests, a party or being away make of it. */
  private curveCard(plan: DayPlan, skip: Phase[], tabs = false) {
    const t = this.t, m = this._mode, name = (x: Mode) => (x === "normal" ? t("house.work") : t(`mode.${x}`)), show = (x: Mode) => { this._mode = x; this.requestUpdate(); };
    return html`<section class="card cv"><div class="cvh"><h2>${t("curve.title")}</h2><p>${tabs || m === "normal" ? nothing : html`<b>${name(m)}: </b>`}${t(`curve.${m}`)}</p></div>
      ${tabs ? html`<div class="chips" role="radiogroup" aria-label=${t("curve.title")}>${(["normal", "holiday", "guests", "party", "away"] as const).map((x) => html`<button class="chip" role="radio" aria-checked=${m === x} aria-pressed=${m === x} @click=${() => show(x)}>${name(x)}</button>`)}</div>` : nothing}
      <tars-curve .plan=${plan} .skip=${skip} .curve=${this.s.house.curve} .sunset=${this.sunset(skip)} .mode=${m} .label=${`${name(m)}: ${t(`curve.${m}`)}`}></tars-curve></section>`;
  }
  private way() {
    const card = (way: "self" | "ai", art: TemplateResult) => html`<button class="pic tap" @click=${() => this.go({ way, page: way === "ai" ? "ai" : "hue" })}><span class="im">${art}</span><span class="tx"><b>${this.t(`way.${way}`)}</b><small>${this.t(`way.${way}.sub`)}</small></span></button>`;
    return html`${this.head(this.t("way.title"), this.t("way.lead"))}<div class="pics two">${card("self", wayArt.self())}${card("ai", wayArt.ai())}</div>`;
  }
  private ai() { return html`<tars-ai .store=${this.store} .ai=${this.act.ai} .inSettings=${this.inSettings} @next=${() => { this.emit("next"); this.later("next", () => this.say(this.t("review.done"), true), 120); }}></tars-ai>`; }
  /** A proposal waits wherever the person is right now. */
  private proposed() {
    const p = this.store.proposal, t = this.t;
    return !p || !this.act.ai || this.moment || ["ai", "language", "done"].includes(this.page) ? nothing : html`<button class="r waits" @click=${() => this.go(this.inSettings ? { page: "ai" } : { page: "ai", way: "ai" })}><span class="disc on">${icon("ai")}</span><span class="t"><b>${t("review.waits")}</b><small>${p.say ? t("review.said", p.say) : t("review.waits.sub")}</small></span>${icon("chevron")}</button>`;
  }

  // ------------------------------------------------------------------ rooms

  private count(room: string) { const n = devicesIn(this.inv, this.s, room).length; return n === 0 ? this.t("rooms.count.0") : n === 1 ? this.t("rooms.count.1") : this.t("rooms.count", n); }
  private newId(name: string, s: Settings) {
    const base = name.toLowerCase().normalize("NFD").replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "") || "room";
    let id = base;
    for (let i = 2; s.rooms.some((r) => r.id === id); i++) id = `${base}_${i}`;
    return id;
  }
  private addRoom(name: string, image: string) {
    const clean = name.trim();
    if (!clean) return;
    this.store.change((s) => { s.rooms.push({ id: this.newId(clean, s), name: clean, icon: image, floor: /flower/.test(image) ? undefined : s.floors.at(-1)?.id, groups: [] }); }, this.t("rooms.added", clean));
  }
  private rooms() {
    const t = this.t, s = this.s;
    if (!this._looked && !this.inSettings) return html`<div class="look" role="status">${lookArt()}<h1 class="h">${t("rooms.looking")}</h1></div>`;
    const row = (r: Room) => html`<button class="r" @click=${() => this.open("room", r.id)}><span class="disc">${roomIcon(r.icon)}</span><span class="t"><b>${r.name}</b><small>${this.count(r.id)}</small></span>${icon("edit", 18)}</button>`;
    const groups = [...s.floors.map((f) => [f.name, s.rooms.filter((r) => r.floor === f.id)] as const), [s.floors.length ? t("rooms.floor.none") : "", s.rooms.filter((r) => !s.floors.some((f) => f.id === r.floor))] as const].filter(([, l]) => l.length);
    const types = ROOM_TYPES.filter(([k]) => !s.rooms.some((r) => r.name === t(k)));
    const chips = html`<div class="chips">${types.map(([k, i]) => html`<button class="chip" @click=${() => this.addRoom(t(k), i)}>${roomIcon(i, 18)}${t(k)}</button>`)}</div>`;
    const known = knownRooms(this.inv).length, from = [...(this.inv.areas.length ? ["Home Assistant"] : []), ...(this.inv.groups.some((g) => g.source === "hue_room") ? ["Hue"] : [])];
    return html`${this.head(t("rooms.title"), !known || !s.rooms.length ? t(known ? "rooms.pick" : "rooms.lead.none") : t("rooms.lead", known, listed(from, s.language)))}
      ${groups.map(([name, list]) => html`<section>${name ? html`<h2 class="lab">${name}</h2>` : nothing}<div class="grid">${list.map(row)}</div></section>`)}
      ${s.rooms.length ? nothing : chips}
      <div class="chips"><button class="chip" @click=${() => this.open("new")}>${icon("plus", 18)}${t("rooms.add")}</button>
        ${s.rooms.length ? html`<button class="chip" @click=${() => this.store.change((x) => { for (const r of x.rooms) dropRoom(x, r.id); }, t("rooms.cleared"))}>${t("rooms.fresh")}</button>`
          : known ? html`<button class="chip" @click=${() => { const f = suggest(this.inv, s.language); this.store.change((x) => { x.rooms = f.rooms; x.devices = f.devices; /* they left the options when they went */ const o = x.options, y = f.options; o.motion.rooms = y.motion.rooms; o.motion.dark = y.motion.dark; o.climate.rooms = y.climate.rooms; o.wake.room = y.wake.room; }, t("rooms.restored")); }}>${t("rooms.suggest")}</button>` : nothing}</div>
      <p class="note">${t("rooms.untouched")}</p>`;
  }
  private roomSheet() {
    const t = this.t, r = this.s.rooms.find((x) => x.id === this._room);
    if (!r) return nothing;
    const same = this.s.rooms.filter((x) => x.floor === r.floor), at = same.indexOf(r);
    const edit = (fn: (x: Room, s: Settings) => void, label = "") => this.store.change((s) => fn(s.rooms.find((x) => x.id === r.id)!, s), label);
    const step = (d: number) => this.store.change((s) => { const other = same[at + d], i = s.rooms.findIndex((x) => x.id === r.id), k = s.rooms.findIndex((x) => x.id === other.id); [s.rooms[i], s.rooms[k]] = [s.rooms[k], s.rooms[i]]; });
    const line = (i: IconName, text: string, go: () => void) => html`<button class="r" @click=${go}><span class="disc">${icon(i)}</span><span class="t"><b>${text}</b></span></button>`;
    return html`${this.sheetHead(t("rooms.edit"))}
      <div class="cols"><div class="col"><label><span class="lab">${t("rooms.name")}</span><input class="field" id="room-name" maxlength="30" .value=${r.name} @input=${(e: Event) => { const v = (e.target as HTMLInputElement).value; if (v.trim()) edit((x) => (x.name = v)); }}></label>
      <div><span class="lab">${t("rooms.icon")}</span>${this.icons(r.icon, (i) => edit((x) => (x.icon = i)))}</div></div><div class="col">
      ${this.s.floors.length ? html`<div><span class="lab">${t("rooms.floor")}</span><div class="chips">${this.s.floors.map((f) => this.pick(f.name, r.floor === f.id, () => edit((x) => (x.floor = f.id))))}</div></div>` : nothing}
      ${same.length > 1 ? html`<div class="half"><button class="btn" ?disabled=${at < 1} @click=${() => step(-1)}>${t("rooms.up")}</button><button class="btn" ?disabled=${at >= same.length - 1} @click=${() => step(1)}>${t("rooms.down")}</button></div>` : nothing}
      <div class="stack">${this.s.rooms.length > 1 ? line("merge", t("rooms.merge"), () => this.open("merge")) : nothing}
        ${line("group", t("rooms.split"), () => { this.store.change((s) => { const i = s.rooms.findIndex((x) => x.id === r.id), name = t("rooms.split.name", r.name); s.rooms.splice(i + 1, 0, { ...r, id: this.newId(name, s), name, groups: [] }); }, t("rooms.added", t("rooms.split.name", r.name))); this.close(); })}
        ${line("trash", t("rooms.delete"), () => { this.store.change((s) => dropRoom(s, r.id), t("rooms.deleted", r.name)); this.close(); })}</div></div></div>
      <button class="btn pri" @click=${this.close}>${t("nav.done")}</button>`;
  }
  private icons(value: string, set: (i: string) => void) {
    return html`<div class="icons" role="radiogroup">${Object.keys(ROOM_ICONS).map((i) => html`<button role="radio" class="round" aria-checked=${i === value} aria-label=${i.slice(4)} @click=${() => set(i)}>${roomIcon(i, 22)}</button>`)}</div>`;
  }
  private _newIcon = "mdi:home-outline";
  private newSheet() {
    const t = this.t, used = ROOM_TYPES.filter(([k]) => !this.s.rooms.some((r) => r.name === t(k)));
    const add = () => { this.addRoom(this._typed, this._newIcon); this._newIcon = "mdi:home-outline"; this.close(); };
    return html`${this.sheetHead(t("rooms.new"))}<div class="chips">${used.slice(0, 8).map(([k, i]) => html`<button class="chip" @click=${() => { this.addRoom(t(k), i); this.close(); }}>${roomIcon(i, 18)}${t(k)}</button>`)}</div>
      <label><span class="lab">${t("rooms.name")}</span><input class="field" id="new-room" maxlength="30" .value=${this._typed} @input=${(e: Event) => (this._typed = (e.target as HTMLInputElement).value)} @keydown=${(e: KeyboardEvent) => e.key === "Enter" && add()}></label>
      <div><span class="lab">${t("rooms.icon")}</span>${this.icons(this._newIcon, (i) => { this._newIcon = i; this.requestUpdate(); })}</div>
      <button class="btn pri" ?disabled=${!this._typed.trim()} @click=${add}>${t("rooms.add")}</button>`;
  }
  private mergeSheet() {
    const t = this.t, from = this._room, name = this.roomName(from);
    return html`${this.sheetHead(name)}<p class="note">${t("rooms.merge.pick")}</p><div class="stack">${this.s.rooms.filter((r) => r.id !== from).map((r) => html`<button class="r" @click=${() => {
      this.store.change((s) => dropRoom(s, from, r.id), t("rooms.merged", r.name));
      this.close(); }}><span class="disc">${roomIcon(r.icon)}</span><span class="t"><b>${r.name}</b><small>${this.count(r.id)}</small></span></button>`)}</div>`;
  }

  // ------------------------------------------------------------------ devices

  private select(id: string) { const n = new Set(this._sel); if (!n.delete(id)) n.add(id); this._sel = n; }
  private groupOf(id: string) { for (const r of this.s.rooms) for (const g of r.groups) if (g.devices.includes(id)) return g; return undefined; }
  private lamps(ids: string[]) { return ids.every((id) => isLamp(this.inv.devices.find((d) => d.id === id)!, this.s)); }
  /** Into a room, or right into one of its groups. Whoever goes to the room itself leaves the group. */
  private moveTo(room: string, group = "", ids = [...this._sel]) {
    const moving = ids.filter((id) => this.s.devices[id]?.room !== room || (this.groupOf(id)?.id ?? "") !== group);
    if (moving.length) {
      const one = this.inv.devices.find((d) => d.id === moving[0])!, name = this.s.rooms.flatMap((r) => r.groups).find((g) => g.id === group)?.name ?? this.roomName(room);
      this.store.change((s) => {
        for (const r of s.rooms) for (const g of r.groups) g.devices = [...g.devices.filter((x) => !moving.includes(x)), ...(g.id === group ? moving : [])];
        for (const id of moving) s.devices[id] = { ...s.devices[id], room };
        for (const r of s.rooms) r.groups = r.groups.filter((g) => g.devices.length);
      }, this.t("devices.moved", moving.length === 1 ? nameOf(this.s, one) : this.t("rooms.count", moving.length), name));
    }
    this._sel = new Set();
    this.close();
  }
  private startDemo() {
    if (TarsPage.canDrag || !mouse() || this._sheet || this._sel.size || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const first = this.renderRoot.querySelector<HTMLElement>(".dev"), rooms = [...this.renderRoot.querySelectorAll<HTMLElement>("[data-room]")].filter((r) => !r.contains(first));
    if (!first || !rooms.length) return;
    // the second room if it stands beside the first: a slanted way reads as dragging, straight down looks like falling
    const a = first.getBoundingClientRect(), b0 = rooms[0].getBoundingClientRect(), b1 = rooms[1]?.getBoundingClientRect(), beside = !!b1 && Math.abs(b1.top - b0.top) < 2;
    const room = rooms[beside ? 1 : 0], b = beside ? b1! : b0, floor = innerHeight - 150;
    if (a.top > floor || a.bottom < 0) return;
    const x = b.left + 14, y = Math.max(a.top + 40, Math.min(b.top + 52, floor));
    this._demo = { id: first.dataset.device!, x: a.left, y: a.top, w: a.width, dx: x - a.left, dy: y - a.top };
    this.later("over", () => { this._over = room.dataset.room!; this.later("over", () => (this._over = ""), 650); }, 1150);
    this.later("demo", this.stopDemo, 3200); // also ends when the browser draws no frames
    for (const type of ["pointerdown", "keydown", "wheel"]) addEventListener(type, this.stopDemo, { capture: true, passive: true });
  }
  private stopDemo = () => {
    for (const type of ["pointerdown", "keydown", "wheel"]) removeEventListener(type, this.stopDemo, { capture: true });
    clearTimeout(this._timers.demo); clearTimeout(this._timers.over);
    if (this._demo) { this._demo = null; this._over = ""; }
  };
  /** the part of the page that scrolls, it belongs to the frame around this page */
  private scroller() {
    for (let n: Node | null = this; n; n = n.parentNode ?? (n instanceof ShadowRoot ? n.host : null))
      if (n instanceof HTMLElement && /auto|scroll/.test(getComputedStyle(n).overflowY) && n.scrollHeight > n.clientHeight) return n;
    return undefined;
  }
  private grab(e: PointerEvent, id: string) {
    if (e.pointerType !== "mouse" || e.button) return;
    const x0 = e.clientX, y0 = e.clientY, EDGE = 110, FAST = 1100; // px from the edge, px per second
    let frame = 0, last = 0, box: HTMLElement | undefined, lamps = false;
    const target = (x: number, y: number) => {
      const el = this.shadowRoot!.elementFromPoint(x, y), room = el?.closest<HTMLElement>("[data-room]")?.dataset.room ?? "";
      // only lamps can be in a group, everything else goes to the room around it
      return { room, group: (room && lamps && el?.closest<HTMLElement>("[data-group]")?.dataset.group) || "" };
    };
    const aim = (x: number, y: number) => { const to = target(x, y); this._over = to.group || to.room; };
    // near the upper or lower edge the list moves on by itself, faster the closer the pointer gets
    const roll = (now: number) => {
      frame = requestAnimationFrame(roll);
      const time = Math.min(50, now - (last || now)); last = now;
      if (!box || !this._drag) return;
      const r = box.getBoundingClientRect(), y = this._drag.y, up = Math.min(1, (r.top + EDGE - y) / EDGE), down = Math.min(1, (y - r.bottom + EDGE) / EDGE), pull = down > 0 ? down : up > 0 ? -up : 0;
      if (!pull) return;
      const before = box.scrollTop;
      box.scrollTop += pull * Math.abs(pull) * FAST * (time / 1000) + Math.sign(pull) * .5;
      if (box.scrollTop !== before) aim(this._drag.x, y);
    };
    const move = (m: PointerEvent) => {
      if (!this._drag && Math.hypot(m.clientX - x0, m.clientY - y0) < 6) return;
      if (!this._drag) {
        if (!this._sel.has(id)) this._sel = new Set([id]);
        this._toast = null;
        lamps = this.lamps([...this._sel]); box = this.scroller(); frame = requestAnimationFrame(roll);
      }
      this._drag = { id, x: m.clientX, y: m.clientY };
      aim(m.clientX, m.clientY);
    };
    const end = (m: PointerEvent) => {
      removeEventListener("pointermove", move); removeEventListener("pointerup", end); removeEventListener("pointercancel", end);
      cancelAnimationFrame(frame);
      if (!this._drag) return;
      const to = m.type === "pointerup" ? target(m.clientX, m.clientY) : { room: "", group: "" };
      this._drag = null; this._over = "";
      // the click that belongs to this drag must not select anything; the next real one must work
      const swallow = (c: Event) => { c.stopPropagation(); c.preventDefault(); };
      addEventListener("click", swallow, { capture: true, once: true });
      setTimeout(() => removeEventListener("click", swallow, true), 0);
      if (to.room) { TarsPage.canDrag = true; this.moveTo(to.room, to.group); } else this._sel = new Set();
    };
    addEventListener("pointermove", move); addEventListener("pointerup", end); addEventListener("pointercancel", end);
  }
  private device(d: Device) {
    const on = this._sel.has(d.id), name = nameOf(this.s, d);
    return html`<button class="dev ${on ? "sel" : ""} ${(this._drag && on) || this._demo?.id === d.id ? "moving" : ""}" data-device=${d.id} aria-pressed=${on} title=${this.kind(d)} @pointerdown=${(e: PointerEvent) => this.grab(e, d.id)} @click=${() => this.select(d.id)}>${on ? icon("check", 16) : this.deviceIcon(d, 16)}<span>${name}</span></button>`;
  }
  private devices() {
    const t = this.t, s = this.s, rest = homeless(this.inv, s), hidden = this.inv.devices.filter((d) => s.devices[d.id]?.hidden), drag = mouse();
    const card = (r: Room) => {
      const all = devicesIn(this.inv, s, r.id), grouped = new Set(r.groups.flatMap((g) => g.devices));
      return html`<section class="card rm ${this._over === r.id ? "over" : ""}" data-room=${r.id}><h2>${roomIcon(r.icon, 18)}<span>${r.name}</span></h2>
        ${r.groups.map((g) => html`<div class="gr ${this._over === g.id ? "over" : ""}" data-group=${g.id}><div class="gh"><span>${g.name}</span><button class="mini" aria-label="${t("devices.ungroup")}: ${g.name}" title=${t("devices.ungroup")} @click=${() => this.store.change((x) => { const y = x.rooms.find((z) => z.id === r.id)!; y.groups = y.groups.filter((z) => z.id !== g.id); }, t("devices.ungrouped", g.name))}>${icon("close", 15)}</button></div>
          <div class="devs">${all.filter((d) => g.devices.includes(d.id)).map((d) => this.device(d))}</div></div>`)}
        <div class="devs">${all.filter((d) => !grouped.has(d.id)).map((d) => this.device(d))}${all.length ? nothing : html`<span class="note">${t(drag ? "devices.empty" : "devices.empty.touch")}</span>`}</div></section>`;
    };
    return html`${this.head(t("devices.title"), t(drag ? "devices.lead" : "devices.lead.touch"))}
      ${rest.length ? html`<section class="card rm home0"><h2>${icon("help", 18)}<span>${t("devices.homeless")}</span></h2><p class="note">${t("devices.homeless.sub")}</p><div class="devs">${rest.map((d) => this.device(d))}</div></section>` : nothing}
      <div class="board">${s.rooms.map(card)}</div>
      ${hidden.length ? html`<div class="chips">${hidden.map((d) => html`<button class="chip" @click=${() => this.store.change((x) => { delete x.devices[d.id].hidden; }, t("devices.shown", nameOf(s, d)))}>${icon("hide", 16)}${nameOf(s, d)}</button>`)}</div>` : nothing}`;
  }
  private bar() {
    if (this.page !== "devices" || !this._sel.size || this._drag) return nothing;
    const t = this.t, ids = [...this._sel], one = ids.length === 1 ? this.inv.devices.find((d) => d.id === ids[0]) : undefined;
    const rooms = new Set(ids.map((id) => this.s.devices[id]?.room)), lamps = ids.every((id) => { const d = this.inv.devices.find((x) => x.id === id)!; return isLamp(d, this.s); });
    const tool = (i: IconName, text: string, go: () => void) => html`<button class="tool" @click=${go}>${icon(i)}<span>${text}</span></button>`;
    return html`<div class="bar" role="toolbar"><div class="bt"><b>${one ? nameOf(this.s, one) : t("devices.selected", ids.length)}</b><button class="round" aria-label=${t("nav.cancel")} @click=${() => (this._sel = new Set())}>${icon("close")}</button></div>
      <button class="btn pri" @click=${() => this.open("move")}>${t("devices.move")}</button>
      <div class="tools">${lamps ? tool("blink", t("devices.blink"), () => { ids.forEach((id) => this.act.blink(id)); this.say(t("devices.blinking", one ? nameOf(this.s, one) : t("rooms.count", ids.length))); }) : nothing}
        ${lamps && ids.length > 1 && rooms.size === 1 && !rooms.has(undefined) ? tool("group", t("devices.group"), () => this.open("group")) : nothing}
        ${one ? tool("edit", t("nav.change"), () => this.open("device")) : nothing}
        ${tool("hide", t("devices.hide"), () => { const text = one ? nameOf(this.s, one) : t("rooms.count", ids.length); this.store.change((s) => { for (const id of ids) s.devices[id] = { ...s.devices[id], hidden: true }; }, t("devices.hidden", text)); this._sel = new Set(); })}</div></div>`;
  }
  private moveSheet() {
    const t = this.t, lamps = this.lamps([...this._sel]);
    const row = (image: TemplateResult, name: string, sub: string, go: () => void, inner = false) => html`<button class="r ${inner ? "in" : ""}" @click=${go}><span class="disc">${image}</span><span class="t"><b>${name}</b><small>${sub}</small></span></button>`;
    return html`${this.sheetHead(t("devices.move"))}<div class="stack">${this.s.rooms.map((r) => html`<div class="stack">${row(roomIcon(r.icon), r.name, this.count(r.id), () => this.moveTo(r.id))}
      ${lamps ? r.groups.map((g) => row(icon("group"), g.name, t("devices.ingroup", r.name), () => this.moveTo(r.id, g.id), true)) : nothing}</div>`)}</div>`;
  }
  private deviceSheet() {
    const t = this.t, d = this.inv.devices.find((x) => this._sel.has(x.id));
    if (!d) return nothing;
    return html`${this.sheetHead(nameOf(this.s, d), this.kind(d))}<label><span class="lab">${t("devices.name")}</span><input class="field" id="device-name" maxlength="40" .value=${nameOf(this.s, d)} @input=${(e: Event) => { const v = (e.target as HTMLInputElement).value.trim(); if (v) this.store.change((s) => { s.devices[d.id] = { ...s.devices[d.id], name: v }; }); }}></label>
      ${d.kind === "plug" ? this.toggle({ on: isLamp(d, this.s), title: t("devices.islamp"), sub: t("devices.islamp.sub"), icon: icon("bulb"), flip: () => this.store.change((s) => { s.devices[d.id] = { ...s.devices[d.id], lamp: !isLamp(d, s) }; }) }) : nothing}
      <button class="btn pri" @click=${() => { this.close(); this._sel = new Set(); }}>${t("nav.done")}</button>`;
  }
  private groupSheet() {
    const t = this.t, make = () => {
      const name = this._typed.trim(), ids = [...this._sel], room = this.s.devices[ids[0]]?.room;
      if (!name || !room) return;
      this.store.change((s) => { const r = s.rooms.find((x) => x.id === room)!; for (const g of r.groups) g.devices = g.devices.filter((x) => !ids.includes(x)); r.groups = [...r.groups.filter((g) => g.devices.length), { id: `g_${Date.now().toString(36)}`, name, devices: ids }]; }, t("devices.grouped", name));
      this._sel = new Set(); this.close();
    };
    return html`${this.sheetHead(t("devices.group"))}<label><span class="lab">${t("devices.group.name")}</span><input class="field" id="group-name" maxlength="30" .value=${this._typed} @input=${(e: Event) => (this._typed = (e.target as HTMLInputElement).value)} @keydown=${(e: KeyboardEvent) => e.key === "Enter" && make()}></label><button class="btn pri" ?disabled=${!this._typed.trim()} @click=${make}>${t("devices.group")}</button>`;
  }

  // ------------------------------------------------------------------ hue

  private askBridge() { void this.act.bridge?.().then((b) => (this._held = b), () => (this._held = undefined)); }
  private get paired() { return this.s.huePaired && this._held?.paired !== false && !this._held?.lost; }
  private pair() {
    this._pair = "wait"; this._left = 30; this._how = "";
    const p = (this._pairing = this.act.pairBridge((n) => { if (this._pairing === p) this._left = n; }));
    void p.done.then((how) => {
      if (this._pairing !== p) return;
      this._pairing = undefined; this._pair = "";
      if (how === "off") return;
      if (how !== "paired") { this._how = how; haptic(this, "failure"); return; }
      haptic(this, "success"); this._held = { paired: true, lost: false };
      // one press is enough: Home Assistant gets the lamps, TARS its own line to the bridge
      this.store.change((x) => { adopt(this.inv, x); x.huePaired = true; });
    });
  }
  private giveUp() { this._pair = ""; const p = this._pairing; this._pairing = undefined; p?.cancel(); }
  private async unpair() {
    if (!(await this.act.unpairBridge())) { this.say(this.t("hue.unpair.failed")); return; }
    this._held = undefined; this.store.change((x) => (x.huePaired = false));
  }
  /** the bridge, large. In the preview its button can be pressed. */
  private bridge(done: boolean) { return html`<button class="bridgebtn" aria-label=${this.t("hue.press")} ?disabled=${done} @click=${() => this._pairing?.press?.()}>${bridgeArt(done)}</button>`; }
  private waiting() { const t = this.t; return html`<h2>${t("hue.press")}</h2><p class="note">${t("hue.press.sub", this._left)}</p><button class="btn" @click=${() => this.giveUp()}>${t("nav.cancel")}</button>`; }
  private hue() {
    const t = this.t, s = this.s;
    if (!this.inv.hue) {
      const head = this.head(t("hue.ask.title"), t("hue.ask.lead"));
      if (this._pair) return html`${head}<section class="card shot">${this.bridge(false)}<div role="status">${this.waiting()}</div></section>`;
      const card = (k: "yes" | "no", art: TemplateResult, go: () => void) => html`<button class="pic tap" @click=${go}><span class="im">${art}</span><span class="tx"><b>${t(`hue.${k}`)}</b><small>${t(`hue.${k}.sub`)}</small></span></button>`;
      if (this.inSettings) return html`${head}<section class="card shot">${bridgeArt(false)}<div role="status"><p class="note">${t(this._how ? `hue.${this._how}` : "hue.yes.sub")}</p><button class="btn pri" @click=${() => this.pair()}>${t("hue.pair")}</button></div></section>`;
      return html`${head}${this._how ? html`<p class="note" role="status">${t(`hue.${this._how}`)}</p>` : nothing}<div class="pics two">${card("yes", bridgeArt(false), () => this.pair())}${card("no", plainArt(), () => this.go({ page: "rooms" }))}</div>`;
    }
    // a scene of the bridge is worth it for three lamps and more
    const hue = this.inv.devices.filter((d) => d.hue && d.kind === "light"), paired = this.paired, few = hue.length < 3, many = hue.filter((d) => d.can === "gradient").map((d) => nameOf(s, d));
    return html`${this.head(t("hue.title"), t("hue.lead", hue.length))}
      <div class="cols"><section class="card shot">${many.length ? stripArt() : nothing}<div><h2>${t("hue.colors")}</h2><p class="note">${many.length ? t(many.length > 1 ? "hue.colors.sub" : "hue.colors.one", listed(many, s.language)) : t("hue.colors.none")}</p></div></section>
      <section class="card shot">${this._pair || paired ? this.bridge(paired) : html`<div class="half tight"><figure>${syncArt(false)}<figcaption>${t("hue.without")}</figcaption></figure><figure>${syncArt(true)}<figcaption>${t("hue.with")}</figcaption></figure></div>`}
        <div role="status">${this._pair ? this.waiting() : paired
          ? html`<h2>${t("hue.paired")}</h2><p class="note">${t("hue.paired.sub")}</p><button class="btn small" @click=${() => void this.unpair()}>${t("hue.unpair")}</button>`
          : html`<h2>${t("hue.sync")}</h2><p class="note">${t(this._how ? `hue.${this._how}` : few ? "hue.few" : this._held?.lost ? "hue.lost" : "hue.sync.sub")}</p>${few || this._how === "old" ? nothing : html`<button class="btn" @click=${() => this.pair()}>${t(this._how || this._held?.lost ? "hue.again" : "hue.pair")}</button>`}`}</div></section></div>`;
  }

  // ------------------------------------------------------------------ the day

  /** What was moved while this page is open, so that neighbours find their way back */
  private _moves: Partial<Record<"work" | "free", { start: DayPlan; moves: Move[] }>> = {};
  private setPhase(p: Phase, to: number, key: "work" | "free" = this._free ? "free" : "work") {
    const now = this.s.house.plan[key], same = (x: DayPlan) => PHASES.every((k) => x[k] === now[k]);
    let m = this._moves[key];
    if (!m || !same(replay(m.start, m.moves))) m = { start: now, moves: [] }; // changed elsewhere in between
    m = { start: m.start, moves: [...m.moves.filter((x) => x.phase !== p), { phase: p, to }] };
    this._moves[key] = m;
    const next = replay(m.start, m.moves);
    this._look = p;
    this.pending = next[p];
    if (!same(next)) this.store.change((s) => {
      s.house.plan[key] = next;
      if (key === "free") s.house.freeOwn = true; else if (!s.house.freeOwn) s.house.plan.free = { ...next };
    }); else this.requestUpdate();
  }
  /** Workdays go back to the suggestion, days off to the times of the workday. */
  private resetPlan() {
    const free = this._free, fresh = suggest(this.inv, this.s.language).house;
    delete this._moves[free ? "free" : "work"];
    this.store.change(({ house: h }) => {
      if (free) h.freeOwn = false; else { h.plan.work = fresh.plan.work; h.skip.work = fresh.skip.work; h.curve = fresh.curve; }
      if (!h.freeOwn) { h.plan.free = { ...h.plan.work }; h.skip.free = free ? [...h.skip.work] : fresh.skip.free; }
    }, this.t(free ? "house.followdone" : "house.resetdone"));
  }
  /** Leaves one time of the day out, or takes it in again. At least two stay, otherwise there is no day. */
  private skipPhase(p: Phase, key: "work" | "free" = this._free ? "free" : "work") {
    const off = this.s.house.skip[key].includes(p);
    if (!off && this.s.house.skip[key].length >= PHASES.length - 2) return;
    this.store.change(({ house: h }) => {
      // a day off without times of its own goes along, but keeps what it leaves out on top
      for (const k of key === "work" && !h.freeOwn ? (["work", "free"] as const) : [key]) h.skip[k] = [...h.skip[k].filter((x) => x !== p), ...(off ? [] : [p])];
      if (key === "free") h.freeOwn = true;
    }, this.t(off ? "house.back" : "house.skipped", this.t(`phase.${p}`)));
  }
  /** How bright and how warm one time of the day is. In words, nobody has to know kelvin. */
  private glow(p: Phase, off: boolean) {
    const t = this.t, { level, kelvin } = this.s.house.curve[p], word = t(`warmth.${([2100, 2400, 2900, 3600, 4500].findIndex((k) => kelvin <= k) + 1 || 6) as 1 | 2 | 3 | 4 | 5 | 6}`), show = () => { this._look = p; this._pass = undefined; };
    const set = (key: "level" | "kelvin") => (e: CustomEvent<number>) => { show(); this.store.change((s) => (s.house.curve[p][key] = e.detail)); };
    return html`<div class="glow"><div><span class="lab"><span>${t("house.level")}</span><b class="num">${level} %</b></span><tars-slide .value=${level} .min=${5} .max=${100} .step=${5} .off=${off} .label=${t("house.level")} .text=${`${level} %`} .track=${`linear-gradient(90deg, #2b2520, ${tone(kelvin)})`} @slide=${set("level")}></tars-slide></div>
      <div><span class="lab"><span>${t("house.warmth")}</span><b>${word}</b></span><tars-slide .value=${kelvin} .min=${2000} .max=${5000} .step=${100} .off=${off} .label=${t("house.warmth")} .text=${word} .track=${`linear-gradient(90deg, ${[2000, 2500, 3000, 3500, 4200, 5000].map(tone).join(", ")})`} @slide=${set("kelvin")}></tars-slide></div></div>`;
  }
  private house() {
    const t = this.t, h = this.s.house, key = this._free ? "free" : "work", plan = h.plan[key], skip = h.skip[key];
    const first = suggest(this.inv, this.s.language).house.plan.work, moved = this._free ? h.freeOwn : skip.length > 0 || PHASES.some((p) => plan[p] !== first[p] || h.curve[p].level !== CURVE[p].level || h.curve[p].kelvin !== CURVE[p].kelvin);
    const times = this.inv.learned.filter((l) => l.what === "time"), only = h.skip.free.filter((p) => !h.skip.work.includes(p));
    const now = this._pass ?? this._look, out = skip.includes(now), name = (p: Phase) => t(`phase.${p}`), next = PHASES.filter((p) => !skip.includes(p)).find((p) => plan[p] > plan[now]) ?? PHASES.find((p) => !skip.includes(p))!, show = (p: Phase) => { this._look = p; this._pass = undefined; this.requestUpdate(); };
    // without a sensor anywhere the light stays on either way, so there is nothing to choose
    const sensed = this.inv.devices.some((d) => (d.kind === "motion" || d.kind === "presence") && !this.s.devices[d.id]?.hidden && this.s.rooms.some((r) => r.id === this.s.devices[d.id]?.room));
    const mode = (m: keyof typeof h.modes, i: IconName) => this.toggle({ on: h.modes[m], title: t(`mode.${m}`), sub: t(`mode.${m}.sub`), icon: icon(i), flip: () => { this._mode = h.modes[m] ? "normal" : m; this.store.change((s) => (s.house.modes[m] = !s.house.modes[m])); } });
    return html`<div class="top">${this.head(t("house.title"), t("house.lead"))}
      ${this.segment(t("house.title"), [["work", t("house.work")], ["free", t("house.free")]], this._free ? "free" : "work", (v) => (this._free = v === "free"))}</div>
      ${this._free && !h.freeOwn ? html`<p class="hint calm">${icon("check")}<span>${only.length ? t("house.same.but", listed(only.map((p) => t(`phase.${p}`)), this.s.language)) : t("house.same")}</span></p>` : nothing}
      <section class="card day"><tars-day .plan=${plan} .skip=${skip} .curve=${h.curve} .look=${this._look} .label=${t(`phase.${this._look}`)} @move=${(e: CustomEvent<number>) => this.setPhase(this._look, e.detail)} @pass=${(e: CustomEvent<Phase | undefined>) => { this._pass = e.detail; this.requestUpdate(); }}></tars-day>
        <div class="when"><div class="q" aria-live="polite">${out ? html`<h2>${t("house.without", name(now))}</h2><p>${t("house.goeson", name(phaseAt(plan, plan[now], skip)), clock(plan[next]), name(next))}</p>` : html`<h2>${t(`phase.${now}.ask`)}</h2><p>${t(`phase.${now}.sub`)}</p>${this.taken(times.find((l) => l.phase === now && l.at === plan[now])?.from)}`}</div>
          <div class="set">${out ? html`<button class="btn" @click=${() => { show(now); this.skipPhase(now); }}>${icon("plus")}${t("house.takein")}</button>` : html`${this.time(plan[now], (v) => { show(now); this.setPhase(now, v); }, name(now), limits(now))}<button class="leave" ?disabled=${skip.length >= PHASES.length - 2} @click=${() => { show(now); this.skipPhase(now); }}>${t("house.leaveout")}</button>`}</div></div>
        ${this.glow(now, out)}
        <div class="clocks" role="radiogroup" aria-label=${t("house.title")}>${PHASES.map((p) => html`<button role="radio" class=${skip.includes(p) ? "out" : ""} aria-checked=${now === p} aria-label="${name(p)}, ${skip.includes(p) ? t("house.off") : clock(plan[p])}" style="--c:${PHASE_COLOR[p]}" @click=${() => show(p)}>${icon(p === "night" ? "sleep" : p, 22)}<b>${name(p)}</b><span class="num">${skip.includes(p) ? t("house.off") : clock(plan[p])}</span></button>`)}</div>
        <div class="below"><button class="btn small" @click=${() => this.renderRoot.querySelector<TarsDay>("tars-day")!.play()}>${icon("play", 18)}${t("house.play")}</button>${moved ? html`<button class="btn small" @click=${() => this.resetPlan()}>${icon("undo", 18)}${t(this._free ? "house.follow" : "house.reset")}</button>` : html`<span class="note">${times.length ? t("house.learned", listed(times.map((l) => clock(l.at)), this.s.language)) : t("house.suggested")}</span>`}</div></section>
      ${this._free ? html`<section><h2 class="lab">${t("house.freedays")}</h2><div class="chips days">${[0, 1, 2, 3, 4, 5, 6].map((d) => this.pick(t(`day.${d}` as Key), h.freeDays.includes(d), () => this.store.change((s) => { s.house.freeDays = h.freeDays.includes(d) ? h.freeDays.filter((x) => x !== d) : [...h.freeDays, d].sort(); })))}</div><p class="note">${t("house.freedays.eve")}</p></section>` : nothing}
      <div class="cols"><section><h2 class="lab">${t("house.modes")}</h2><div class="stack">${mode("holiday", "home")}${mode("away", "guard")}${mode("guests", "person")}${mode("party", "flash")}</div></section>
      <div class="col">${this.curveCard(this._mode === "holiday" ? h.plan.free : plan, this._mode === "holiday" ? h.skip.free : skip)}</div></div>
      <div class="ask">${this.finer("house", t("more.house"), !!h.up, () => html`
        ${PHASES.every((p) => p !== "evening" || !skip.includes(p)) ? box({ title: t("house.dusk"), note: this.inv.sun?.set ? `${t("house.dusk.sub")} ${t("house.dusk.today", clock(this.inv.sun.set))}` : t("house.dusk.sub"), turn: { on: h.dusk, flip: () => this.store.change((s) => (s.house.dusk = !s.house.dusk)) } }) : nothing}
        ${this.up()}
        ${box({ title: t("house.hold") }, this.segment(t("house.hold"), [["hour", t("house.hold.hour")], ["night", t("house.hold.night")], ["morning", t("house.hold.morning")]], h.hold, (v) => this.store.change((s) => (s.house.hold = v))))}
        ${sensed ? box({ title: t("house.power"), note: t(`house.power.${h.power}.sub`) }, this.segment(t("house.power"), [["usual", t("house.power.usual")], ["stay", t("house.power.stay")]], h.power, (v) => this.store.change((s) => (s.house.power = v)))) : nothing}`)}</div>`;
  }

  // ------------------------------------------------------------------ messages

  private messages() {
    const t = this.t, m = this.s.messages, LI: Record<Level, IconName> = { danger: "alert", urgent: "clock", normal: "bell", quiet: "dashboard" };
    const wrap = (v: number) => ((v % 1440) + 1440) % 1440;
    return html`${this.head(t("messages.title"), t("messages.lead"))}
      <div class="cols"><ol class="levels">${LEVELS.map((l) => html`<li class=${l}><span class="disc">${icon(LI[l])}</span><span class="t"><b>${t(`level.${l}`)}</b><small>${t(`level.${l}.sub`)}</small></span></li>`)}</ol>
      <div class="col"><section><h2 class="lab">${t("messages.who")}</h2>${this.inv.people.length ? html`<div class="stack">${this.inv.people.map((p) => html`<div class="card who"><b>${p.name}</b>${p.phone ? nothing : html`<small>${t("messages.phoneless")}</small>`}<div class="chips">${LEVELS.filter((l) => l !== "quiet").map((l) => this.pick(t(`level.${l}`), !!m.people[p.id]?.includes(l), () => this.store.change((s) => { const list = (s.messages.people[p.id] ??= []); this.flip(list, l); })))}</div></div>`)}</div>` : html`<p class="hint calm">${icon("person")}<span>${t("messages.nophone")}</span></p>`}</section>
      <section class="card quiet"><div><span class="lab">${t("messages.quiet.from")}</span>${this.time(m.quiet.from, (v) => this.store.change((s) => (s.messages.quiet.from = wrap(v))), t("messages.quiet.from"))}</div><div><span class="lab">${t("messages.quiet.to")}</span>${this.time(m.quiet.to, (v) => this.store.change((s) => (s.messages.quiet.to = wrap(v))), t("messages.quiet.to"))}</div>${this.taken(this.inv.learned.find((l) => l.what === "quiet" && l.start === m.quiet.from && l.end === m.quiet.to)?.from)}</section>
      ${this.inv.people.some((p) => p.phone) ? html`<button class="btn" @click=${async () => { if (!(await this.act.testMessage())) { this.say(t("messages.test.nobody")); return; } if (this.act.can) { this.say(t("messages.test.sent")); return; } this._phone = true; this.later("phone", () => (this._phone = false), 6000); }}>${icon("bell")}${t("messages.test")}</button>` : nothing}</div></div>`;
  }

  // ------------------------------------------------------------------ features

  private switchFeature(f: (typeof OFFERED)[number]) {
    this.store.change((s) => {
      s.features[f] = !s.features[f];
      if (f === "guests" && s.features[f]) s.house.modes.guests = true;
      // nobody has chosen cameras yet: suggested for the rooms as they are by now, not as they were at the start
      const list = s.options.camera.cameras;
      if (f === "camera" && s.features[f] && (!list.length || same(list, suggest(this.inv, s.language).options.camera.cameras))) s.options.camera.cameras = filming(this.inv, s.devices, s.rooms);
    });
  }
  private features() {
    const t = this.t;
    return html`${this.head(t("features.title"), t(this.inSettings ? "features.lead.open" : "features.lead"))}<div class="many"><div class="pics">${OFFERED.map((f) => {
      const lack = missing(f, this.inv), on = this.s.features[f] && !lack;
      // later on people come here to change something: the card opens it, only the switch switches
      if (this.inSettings && !lack) return html`<div class="pic opens ${on ? "on" : ""}"><span class="im">${featureArt[f]()}</span><span class="tx"><b>${t(`feature.${f}`)}</b><small>${t(`feature.${f}.sub`)}</small></span><span class="go">${icon("chevron", 20)}</span>
        <button class="open" aria-label=${t(`feature.${f}`)} @click=${() => this.go({ page: f === "choreo" ? "moments" : f === "camera" ? "cameras" : `ask:${f as Ask}` })}></button><button class="swb" role="switch" aria-checked=${on} aria-label=${t(`feature.${f}`)} @click=${() => this.switchFeature(f)}><span class="sw"></span></button></div>`;
      return html`<button class="pic tap ${on ? "on" : ""}" role="switch" aria-checked=${on} ?disabled=${!!lack} @click=${() => this.switchFeature(f)}>
        <span class="im">${featureArt[f]()}</span><span class="tx"><b>${t(`feature.${f}`)}</b><small>${lack ? t(`missing.${lack}`) : t(`feature.${f}.sub`)}</small></span><span class="sw"></span></button>`; })}</div></div>
      ${this.inSettings ? nothing : html`<p class="note">${t("features.always")}</p>`}`;
  }
  /** The same switch as on the card, on the page behind it. */
  private power(f: (typeof OFFERED)[number]) {
    const on = this.s.features[f];
    return html`<div class="power">${this.toggle({ on, title: this.t(`feature.${f}`), sub: this.t(on ? "features.on" : "features.off"), icon: icon("power"), disabled: !!missing(f, this.inv), flip: () => this.switchFeature(f) })}</div>`;
  }
  /** What every page of a feature begins with. Its switch is there for people who come back later: in the setup they have just switched it on. */
  private hero(f: (typeof OFFERED)[number]) {
    const t = this.t, on = this.s.features[f];
    return html`<header class="card hero ${this.inSettings && !on ? "rests" : ""}"><div class="tx"><h1 class="h">${t(`feature.${f}`)}</h1><p class="lead">${t(`feature.${f}.sub`)}</p>
      ${this.inSettings ? html`<button class="r ${on ? "on" : ""}" role="switch" aria-checked=${on} aria-label=${t(`feature.${f}`)} ?disabled=${!!missing(f, this.inv)} @click=${() => this.switchFeature(f)}><span class="disc">${icon("power")}</span><span class="t"><b>${t(on ? "features.on" : "features.off")}</b></span><span class="sw"></span></button>` : nothing}</div>
      <div class="im" aria-hidden="true">${featureArt[f]()}</div></header>`;
  }
  /** What the lamps of the evening look like: the light of the day from its evening to its night, or always as bright as somebody wants it. */
  private shine() {
    const t = this.t, s = this.s, e = s.options.evening, own = e.level !== undefined, { work: plan } = s.house.plan, skip = s.house.skip.work, curve = s.house.curve;
    const from = plan.evening, to = e.until?.work ?? e.offAt?.work ?? (skip.includes("night") ? 1620 : plan.night), cosy = curve.evening, calm = skip.includes("winddown") ? cosy : curve.winddown, at = (m: number) => { const day = lightAt(plan, skip, curve, m, "normal") ?? cosy; return { level: own ? e.level! : Math.min(Math.max(day.level, calm.level), cosy.level), kelvin: Math.min(Math.max(day.kelvin, calm.kelvin), cosy.kelvin) }; };
    const colour = (m: number) => { const { level, kelvin } = at(m); return `color-mix(in srgb, ${tone(kelvin)} ${Math.round(16 + level * 0.84)}%, #1d1916)`; }, word = (kelvin: number) => t(`warmth.${([2100, 2400, 2900, 3600, 4500].findIndex((k) => kelvin <= k) + 1 || 6) as 1 | 2 | 3 | 4 | 5 | 6}`);
    const stops = (["evening", "winddown"] as const).filter((p) => !skip.includes(p) && plan[p] < to).map((p) => { const { level, kelvin } = own ? { ...curve[p], level: e.level! } : curve[p]; const dusk = p === "evening" && e.when === "dark"; return { at: plan[p], when: dusk ? t("ask.evening.first") : clock(plan[p]), name: dusk ? t("ask.evening.first.sub") : t(`phase.${p}`), says: t("ask.evening.level", level, word(kelvin)) }; });
    const x = (m: number) => `${(((m - from) / Math.max(1, to - from)) * 100).toFixed(1)}%`;
    return box({ title: t("ask.evening.light"), note: t(own ? "ask.evening.own.sub" : "ask.evening.day.sub") }, html`${this.segment(t("ask.evening.light"), [["day", t("ask.evening.day")], ["own", t("ask.evening.own")]], own ? "own" : "day", (v) => this.store.change((y) => { if (v === "own") y.options.evening.level = y.options.evening.level ?? 40; else delete y.options.evening.level; }))}
      <div class="band" aria-hidden="true" style="background:linear-gradient(90deg, ${Array.from({ length: 25 }, (_, i) => colour(from + ((to - from) * i) / 24.01)).join(", ")})">${stops.slice(1).map((p) => html`<i style="left:${x(p.at)}"></i>`)}</div>
      <ul class="times">${stops.map((p) => html`<li><b class="num">${p.when}</b><span>${p.name}</span><small class="num">${p.says}</small></li>`)}<li><b class="num">${clock(to)}</b><span>${e.until ? t("ask.evening.end.own.short") : t("phase.night")}</span><small>${t("ask.evening.goes")}</small></li></ul>
      ${own ? html`<tars-slide .value=${e.level} .min=${5} .max=${100} .step=${5} .label=${t("house.level")} .text=${`${e.level} %`} .track=${`linear-gradient(90deg, #2b2520, ${tone(2500)})`} @slide=${(y: CustomEvent<number>) => this.store.change((z) => (z.options.evening.level = y.detail))}></tars-slide>` : html`<button class="btn small" @click=${() => this.go({ page: "house" })}>${icon("clock", 18)}${t("ask.evening.plan")}</button>`}`);
  }
  /** When the lamps of the evening go off: with the night, or at a time of their own, which may be another one before a day off. */
  private ending(night?: string) {
    const t = this.t, s = this.s, { until, when } = s.options.evening, ends = (key: "work" | "free") => (s.house.skip[key].includes("night") ? 1620 : s.house.plan[key].night);
    // never before it begins, as far as that is known: sunset is another one every day
    const first = (key: "work" | "free") => (when === "evening" && !s.house.skip[key].includes("evening") ? Math.max(900, s.house.plan[key].evening + 15) : 900), late = (key: "work" | "free", x: number) => Math.min(1620, Math.max(first(key), x));
    const set = (key: "work" | "free") => (v: number) => this.store.change((x) => (x.options.evening.until![key] = late(key, v)));
    return box({ title: t("ask.evening.end"), note: t(until ? "ask.evening.end.own.sub" : s.options.evening.offAt ? "night.with.sub" : night ? "ask.evening.end.night.sub" : "ask.evening.off.none") }, html`${this.segment(t("ask.evening.end"), [["night", t("ask.evening.at", s.options.evening.offAt ? clock(s.options.evening.offAt.work) : night ?? clock(180))], ["own", t("ask.evening.end.own")]], until ? "own" : "night", (v) => this.store.change((x) => { const e = x.options.evening; if (v === "own") e.until ??= { work: late("work", ends("work")), free: late("free", ends("free")) }; else delete e.until; }))}
      ${until ? lines((["work", "free"] as const).map((key) => line(t(`ask.evening.end.${key}`), this.time(until[key], set(key), t(`ask.evening.end.${key}`), [first(key), 1620])))) : nothing}`);
  }
  /** When everything goes off at night: with the night, or at a time of its own. */
  private last(night?: string) {
    const t = this.t, s = this.s, { offAt } = s.options.evening, usual = (key: "work" | "free") => (s.house.skip[key].includes("night") ? 1620 : s.house.plan[key].night), within = (x: number) => Math.min(1620, Math.max(900, x));
    return html`<div class="lines"><div class="line"><span class="t"><b>${t("night.at")}</b><small>${t(offAt ? "night.own.sub" : night ? "ask.evening.off.sub" : "ask.evening.off.none")}</small></span><div class="more">${this.segment(t("night.at"), [["night", t("ask.evening.at", night ?? clock(180))], ["own", t("ask.evening.end.own")]], offAt ? "own" : "night", (v) => this.store.change((x) => { const e = x.options.evening; if (v === "own") e.offAt ??= { work: within(usual("work") + 60), free: within(usual("free") + 60) }; else delete e.offAt; }))}</div></div>
      ${offAt ? (["work", "free"] as const).map((key) => line(t(`ask.evening.end.${key}`), this.time(offAt[key], (v) => this.store.change((x) => (x.options.evening.offAt![key] = within(v))), t(`ask.evening.end.${key}`), [900, 1620]))) : nothing}</div>`;
  }
  /** What is right without anybody touching it, behind one line. `changed`: somebody has. */
  private finer(key: string, topics: string, changed: boolean, body: () => unknown) {
    const open = this._finer.has(key), t = this.t;
    return html`<button class="morebar" aria-expanded=${open} @click=${() => { const next = new Set(this._finer); if (open) next.delete(key); else next.add(key); this._finer = next; }}><span class="t"><b>${t(open ? "more.less" : "more.title")}</b><small>${topics[0].toUpperCase()}${topics.slice(1)}</small></span>${changed ? html`<i class="own" title=${t("more.changed")}></i><span class="sr">${t("more.changed")}</span>` : nothing}${icon("chevron", 18)}</button>${open ? body() : nothing}`;
  }
  /** Whoever stays in the bathroom early in the morning is up: where, and from when on. */
  private up() {
    const t = this.t, s = this.s, { up } = s.house, rooms = s.rooms.filter((r) => devicesIn(this.inv, s, r.id).some((d) => d.kind === "motion" || d.kind === "presence"));
    if (!rooms.length) return nothing;
    const bath = rooms.find((r) => /shower|bath/.test(r.icon)) ?? rooms[0];
    return box({ title: t("up.title"), note: t("up.sub"), turn: { on: !!up, flip: () => this.store.change((x) => { if (x.house.up) delete x.house.up; else x.house.up = { rooms: [bath.id], from: 300 }; }) } }, up ? lines(
      line(t("up.from"), this.time(up.from, (v) => this.store.change((x) => (x.house.up!.from = Math.min(720, Math.max(180, v)))), t("up.from"), [180, 720])),
      html`<div class="line"><span class="t"><b>${t("up.rooms")}</b></span><div class="more chips">${rooms.map((r) => this.pick(r.name, up.rooms.includes(r.id), () => this.store.change((x) => { this.flip(x.house.up!.rooms, r.id); if (!x.house.up!.rooms.length) delete x.house.up; }), roomIcon(r.icon, 18)))}</div></div>`) : nothing);
  }
  /** The same light before the day begins, for those who like it. */
  private morning() {
    const t = this.t, s = this.s, e = s.options.evening, m = e.morning, lamps = this.inv.devices.filter((d) => e.on.includes(d.id));
    const set = (to: (m: NonNullable<typeof e.morning>) => void) => this.store.change((x) => to(x.options.evening.morning!));
    const flip = () => this.store.change((x) => { const o = x.options.evening; if (o.morning) delete o.morning; else o.morning = { from: x.house.plan.work.waking - 30, until: "light", lamps: [...o.on] }; });
    return box({ title: t("ask.evening.morning"), note: t("ask.evening.morning.sub"), turn: { on: !!m, flip, disabled: !lamps.length } }, m ? lines(
      line(t("ask.evening.begins"), this.time(m.from, (v) => set((x) => (x.from = Math.min(600, Math.max(240, v)))), t("ask.evening.begins"), [240, 600])),
      html`<div class="line"><span class="t"><b>${t("ask.evening.ends")}</b></span>${m.until === "light" ? nothing : this.time(m.until, (v) => set((x) => (x.until = Math.min(720, Math.max(x.from + 15, v)))), t("ask.evening.ends.at"), [m.from + 15, 720])}
        <div class="more">${this.segment(t("ask.evening.ends"), [["light", t("ask.evening.ends.light")], ["time", t("ask.evening.ends.time")]], m.until === "light" ? "light" : "time", (v) => set((x) => (x.until = v === "light" ? "light" : Math.max(x.from + 60, 510))))}</div></div>`,
      html`<div class="line"><span class="t"><b>${t("ask.evening.which")}</b></span><div class="more chips">${lamps.map((d) => this.pick(nameOf(s, d), m.lamps.includes(d.id), () => set((x) => this.flip(x.lamps, d.id)), this.deviceIcon(d, 16)))}</div></div>`) : nothing);
  }
  private ask(f: Ask) {
    const t = this.t, s = this.s, o = s.options, hero = this.hero(f), question = { title: t(`ask.${f}.title`), note: t(`ask.${f}.lead`) };
    const withKind = (...k: string[]) => s.rooms.filter((r) => devicesIn(this.inv, s, r.id).some((d) => k.includes(d.kind)));
    const lampsOf = (room: string) => devicesIn(this.inv, s, room).filter((d) => isLamp(d, s)), lit = s.rooms.filter((r) => lampsOf(r.id).length);
    const chips = (list: Device[], chosen: string[], flip: (id: string) => void) => list.map((d) => this.pick(nameOf(s, d), chosen.includes(d.id), () => flip(d.id), this.deviceIcon(d, 16)));
    const some = (list: string[], ids: string[], on: boolean) => (on ? [...new Set([...list, ...ids])] : list.filter((id) => !ids.includes(id)));
    const after = this.inv.learned.filter((l) => l.what === "after"), woke = this.inv.learned.find((l) => l.what === "wake");
    if (f === "motion") {
      const chosen = s.rooms.filter((r) => o.motion.rooms.includes(r.id)), several = chosen.map((r) => ({ r, lamps: lampsOf(r.id) })).filter((x) => x.lamps.length > 1);
      const blind = chosen.filter((r) => !devicesIn(this.inv, s, r.id).some((d) => d.entities?.lux));
      return html`${hero}${box(question, this.optionRooms(o.motion.rooms, withKind("motion", "presence"), (x) => x.options.motion.rooms))}
        ${box({ title: t("ask.motion.time"), note: t("ask.motion.time.sub") }, html`${this.segment(t("ask.motion.time"), [...new Set([1, 3, 5, 10, ...after.map((l) => l.minutes)])].sort((a, b) => a - b).map((n) => [n, t("ask.minutes", n)] as [number, string]), o.motion.minutes, (v) => this.store.change((x) => (x.options.motion.minutes = v)))}${this.taken(after.find((l) => l.minutes === o.motion.minutes)?.from)}`)}
        ${this.inSettings && chosen.length ? box({ title: t("apart.title"), note: t("apart.note"), wide: true }, apartRows(this.desk, chosen, (room) => this.open("apart", room))) : nothing}
        ${this.inSettings ? nothing : several.length ? box({ title: t("ask.motion.lamps"), wide: true }, html`<div class="byroom">${several.map(({ r, lamps }) => roomLine(roomIcon(r.icon, 20), r.name, chips(lamps, lamps.map((d) => d.id).filter((id) => !o.motion.without.includes(id)), (id) => this.store.change((x) => this.flip(x.options.motion.without, id)))))}</div>`) : nothing}
        ${!this.inSettings && blind.length ? box({ title: t("ask.motion.dark"), note: t("ask.motion.dark.sub"), wide: true }, this.optionRooms(o.motion.dark, blind, (x) => x.options.motion.dark)) : nothing}`;
    }
    if (f === "evening") {
      const night = [s.house.skip.work, s.house.skip.free].every((x) => x.includes("night")) ? undefined : clock(s.house.plan.work.night), off = o.evening.off, dark = o.evening.when === "dark", sunset = this.inv.sun?.set;
      const rooms = lit.map((r) => ({ r, ids: lampsOf(r.id).map((d) => d.id).filter((id) => this.inSettings || !o.evening.until || !o.evening.on.includes(id)) })).filter((x) => x.ids.length);
      return html`${hero}${box({ ...question, wide: true }, this.byRoom((d) => isLamp(d, s), o.evening.on, (x, ids, on) => { const e = x.options.evening; e.on = some(e.on, ids, on); if (e.morning) e.morning.lamps = e.morning.lamps.filter((id) => e.on.includes(id)); if (on) e.off = some(e.off, ids, true); }))}
        ${box({ title: t("ask.evening.when"), note: !dark ? t("ask.evening.evening.sub") : sunset ? t("house.dusk.today", clock(sunset)) : t("ask.evening.dark.sub") }, this.segment(t("ask.evening.when"), [["dark", t("ask.evening.dark")], ["evening", t("ask.evening.at", clock(s.house.plan.work.evening))]], o.evening.when, (v) => this.store.change((x) => (x.options.evening.when = v))))}
        ${this.ending(night)}${this.inSettings ? nothing : html`${this.shine()}${this.morning()}`}
        ${rooms.length ? box(this.inSettings ? { title: t("night.title"), note: t("night.title.sub"), wide: true } : { title: t("ask.evening.off", night ?? clock(180)), note: t(!night ? "ask.evening.off.none" : o.evening.until ? "ask.evening.off.own" : "ask.evening.off.sub"), wide: true }, [html`<div class="chips">${rooms.map(({ r, ids }) => { const n = ids.filter((id) => off.includes(id)).length; return this.pick(n && n < ids.length ? t("ask.evening.part", r.name, n, ids.length) : r.name, n > 0, () => this.store.change((x) => (x.options.evening.off = some(off, ids, n < ids.length))), roomIcon(r.icon, 18)); })}</div>`, this.inSettings && off.length ? this.last(night) : nothing]) : nothing}
        ${this.inSettings ? this.finer("evening", t("more.evening"), o.evening.level !== undefined || !!o.evening.morning, () => html`${this.shine()}${this.morning()}`) : nothing}`;
    }
    if (f === "follow") return html`${hero}${box({ ...question, wide: true }, this.byRoom((d) => isLamp(d, s) && !!d.can, o.follow.lamps, (x, ids, on) => (x.options.follow.lamps = some(x.options.follow.lamps, ids, on))))}`;
    if (f === "wake") return html`${hero}${box(question, html`<div class="chips" role="radiogroup" aria-label=${question.title}>${lit.map((r) => this.pick(r.name, o.wake.room === r.id, () => this.store.change((x) => { x.options.wake.room = r.id; x.options.wake.lamps = lampsOf(r.id).map((d) => d.id); }), roomIcon(r.icon, 18)))}</div>`)}
      ${box({ title: t("ask.wake.at"), note: t("ask.wake.at.sub") }, lines((["work", "free"] as const).map((key) => { const on = !s.house.skip[key].includes("waking"), day = t(`house.${key}`); return line(day, html`<span class="ctl">${on ? this.time(s.house.plan[key].waking, (v) => this.setPhase("waking", v, key), day, limits("waking")) : nothing}<button class="swb" role="switch" aria-checked=${on} aria-label=${`${day}: ${t("ask.wake.on")}`} @click=${() => this.skipPhase("waking", key)}><span class="sw"></span></button></span>`, t(on ? "ask.wake.on" : "ask.wake.off")); })))}
      ${wakeWhen(this.desk, !o.wake.room)}
      ${o.wake.room ? box({ title: t("ask.wake.lamps") }, html`<div class="chips">${chips(lampsOf(o.wake.room), o.wake.lamps, (id) => this.store.change((x) => this.flip(x.options.wake.lamps, id)))}</div>${this.taken(woke && woke.lamps.length === o.wake.lamps.length && woke.lamps.every((id) => o.wake.lamps.includes(id)) ? woke.from : undefined)}`) : nothing}
      ${this.inSettings ? this.finer("wake", t("more.wake"), !!o.wake.each || o.wake.stays !== undefined, () => html`${this.inv.devices.filter((d) => o.wake.lamps.includes(d.id) && d.can).length > 1 ? box({ title: t("wake.order"), note: t("wake.order.sub"), wide: true }, wakeRows(this.desk, (lamp) => { this._about = lamp; this.open("waking"); })) : nothing}
      ${box({ title: t("wake.stays"), note: t("wake.stays.sub") }, this.segment(t("wake.stays"), [...new Set([30, 45, 60, 90, o.wake.stays ?? 60])].sort((a, b) => a - b).map((n) => [n, t("ask.minutes", n)] as [number, string]), o.wake.stays ?? 60, (v) => this.store.change((x) => { if (v === 60) delete x.options.wake.stays; else x.options.wake.stays = v; })))}
      ${box({ title: t("wake.home"), note: t(this.inv.people.length ? "wake.home.sub" : "wake.home.none"), turn: { on: !!o.wake.home, disabled: !this.inv.people.length, flip: () => this.store.change((x) => { if (x.options.wake.home) delete x.options.wake.home; else x.options.wake.home = true; }) } })}`) : nothing}`;
    if (f === "timer") return html`${hero}${box({ ...question, wide: true }, this.byRoom((d) => ["plug", "media"].includes(d.kind) && !isLamp(d, s), o.timer.devices, (x, ids, on) => (x.options.timer.devices = some(x.options.timer.devices, ids, on))))}`;
    if (f === "climate") {
      const set = (k: "from" | "to", d: number) => this.store.change((x) => { const c = x.options.climate; c[k] = Math.min(k === "from" ? c.to - 5 : 80, Math.max(k === "to" ? c.from + 5 : 20, c[k] + d)); });
      const step = (k: "from" | "to") => line(t(`ask.climate.${k}`), html`<span class="time"><button class="round" aria-label="−5" @click=${() => set(k, -5)}>${icon("minus")}</button><b class="num">${o.climate[k]} %</b><button class="round" aria-label="+5" @click=${() => set(k, 5)}>${icon("plus")}</button></span>`);
      return html`${hero}${box(question, this.optionRooms(o.climate.rooms, withKind("air", "climate"), (x) => x.options.climate.rooms))}${box({ title: t("ask.climate.band", o.climate.from, o.climate.to), note: t("ask.climate.band.sub") }, lines(step("from"), step("to")))}`;
    }
    if (f === "choreo") {
      const has = (room: string) => o.choreo.moments.some((m) => m.room === room && m.plays === "room"), rooms = s.rooms.filter((r) => lampsOf(r.id).length > 1);
      return html`${hero}${box({ ...question, wide: true }, html`<div class="chips">${rooms.map((r) => this.pick(r.name, has(r.id), () => this.store.change((x) => {
        const c = x.options.choreo;
        if (has(r.id)) c.moments = c.moments.filter((m) => m.room !== r.id || m.plays !== "room"); else c.moments.push(compose("arrive", this.inv, x, r.id, t));
      }), roomIcon(r.icon, 18)))}</div><p class="note">${t("ask.choreo.more")}</p>`)}`;
    }
    if (f === "simulation") return html`${hero}${box({ ...question, wide: true }, this.byRoom((d) => isLamp(d, s), o.simulation.lamps, (x, ids, on) => (x.options.simulation.lamps = some(x.options.simulation.lamps, ids, on))))}`;
    if (f === "camera") return html`${hero}${this.cameras()}`;
    if (f === "guard") {
      const robot = this.inv.devices.some((d) => d.kind === "vacuum");
      return html`${hero}${box({ ...question, wide: true }, html`${sensorChips(this.inv, s, (id) => this.store.change((x) => this.flip(x.options.guard.sensors, id)))}${this.inv.devices.some((d) => ["motion", "presence"].includes(d.kind) && o.guard.sensors.includes(d.id)) ? html`<p class="hint">${icon("alert")}<span>${t("ask.guard.pets")}</span></p>` : nothing}`)}
        ${box({ title: t("ask.guard.calm"), note: t("ask.guard.calm.sub"), wide: !robot }, this.segment(t("ask.guard.calm"), [5, 10, 20].map((n) => [n, t("ask.minutes", n)] as [number, string]), o.guard.calm, (v) => this.store.change((x) => (x.options.guard.calm = v))))}
        ${robot ? box({ title: t("ask.guard.robot"), note: t("ask.guard.robot.sub"), turn: { on: o.guard.robot, flip: () => this.store.change((x) => (x.options.guard.robot = !x.options.guard.robot)) } }) : nothing}`;
    }
    const net = this.inv.outside, check = (ok: boolean, key: Key) => html`<li class=${ok ? "ok" : "no"}>${icon(ok ? "check" : "close", 18)}${t(key)}</li>`, theirs = s.rooms.filter((r) => o.guests.rooms.includes(r.id));
    return html`${hero}${box(question, this.optionRooms(o.guests.rooms, lit, (x) => x.options.guests.rooms))}
      ${box({ title: t("ask.guests.shared"), note: t("ask.guests.shared.sub") }, this.optionRooms(o.guests.shared, lit.filter((r) => !o.guests.rooms.includes(r.id)), (x) => x.options.guests.shared))}
      ${/* a door is nothing a home could know, so it has to be asked */ theirs.length ? box({ title: t("ask.guests.door"), wide: true }, html`<div class="doors">${theirs.map((r) => {
        const to = o.guests.open[r.id], near = lit.filter((x) => x.id !== r.id && !o.guests.rooms.includes(x.id));
        return html`<div class="door"><div class="view">${nextDoorArt(!to ? "door" : to.length ? "rest" : "open")}</div><div class="in"><h3>${roomIcon(r.icon, 20)}${r.name}</h3>
          ${this.segment(`${r.name}: ${t("ask.guests.door")}`, [["yes", t("ask.guests.door.yes")], ["no", t("ask.guests.door.no")]], to ? "no" : "yes", (v) => this.store.change((x) => { if (v === "yes") delete x.options.guests.open[r.id]; else x.options.guests.open[r.id] ??= []; }))}
          ${to ? html`<div class="to"><h3 class="lab">${t("ask.guests.open")}</h3>${this.optionRooms(to, near, (x) => (x.options.guests.open[r.id] ??= []))}<p class="note">${t("ask.guests.open.sub")}</p></div>` : nothing}</div></div>`; })}</div>`) : nothing}
      ${box({ title: t("ask.guests.wifi"), note: t("ask.guests.wifi.sub") }, html`<input class="field" id="wifi" aria-label=${t("ask.guests.wifi")} maxlength="32" autocomplete="off" .value=${o.guests.wifi} @input=${(e: Event) => { const v = (e.target as HTMLInputElement).value; this.store.change((x) => (x.options.guests.wifi = v)); }}>${o.guests.wifi && this.act.open ? html`<button class="btn small" @click=${() => this.act.open!("password")}>${t("ask.guests.wifi.open")}</button>` : nothing}`)}
      ${box({ title: t("ask.guests.check"), note: t("ask.guests.check.sub") }, html`<ul class="sees">${check(net.https, "ask.guests.https")}${check(net.proxy, "ask.guests.proxy")}</ul>${net.https && net.proxy ? nothing : html`<p class="note">${net.https ? t("ask.guests.proxy.how") : `${t("ask.guests.https.how")} ${t("ask.guests.wait")}`}</p>${this.act.open ? html`<button class="btn small net" @click=${() => this.act.open!("network")}>${t("ask.guests.open.net")}</button>` : nothing}`}`)}`;
  }
  /** Lamps by room, one by one or all of a room at once. */
  private byRoom(fits: (d: Device) => boolean, chosen: string[], set: (s: Settings, ids: string[], on: boolean) => void) {
    const s = this.s, rooms = s.rooms.map((r) => ({ r, lamps: devicesIn(this.inv, s, r.id).filter(fits) })).filter((x) => x.lamps.length);
    return html`<div class="byroom">${rooms.map(({ r, lamps }) => {
      const ids = lamps.map((d) => d.id), all = ids.every((id) => chosen.includes(id)), word = this.t(all ? "ask.none" : "ask.all");
      return roomLine(roomIcon(r.icon, 20), r.name, lamps.map((d) => { const on = chosen.includes(d.id); return this.pick(nameOf(s, d), on, () => this.store.change((x) => set(x, [d.id], !on)), this.deviceIcon(d, 16)); }),
        ids.length > 1 ? html`<button class="all" aria-label=${`${r.name}: ${word}`} @click=${() => this.store.change((x) => set(x, ids, !all))}>${word}</button>` : nothing); })}</div>`;
  }
  private optionRooms(ids: string[], from: Room[], list: (s: Settings) => string[]) {
    return html`<div class="chips">${from.map((r) => this.pick(r.name, ids.includes(r.id), () => this.store.change((s) => this.flip(list(s), r.id)), roomIcon(r.icon, 18)))}</div>`;
  }

  // ------------------------------------------------------------------ what already switches

  /** "Hallway: ceiling light". The same name exists in many rooms. */
  private lampList(ids: string[]) {
    const rooms = new Map<string, string[]>();
    for (const id of ids) { const d = this.inv.devices.find((x) => x.id === id), room = this.roomName(this.s.devices[id]?.room); if (d) rooms.set(room, [...(rooms.get(room) ?? []), nameOf(this.s, d)]); }
    return [...rooms].map(([room, names]) => (room ? `${room}: ` : "") + listed(names, this.s.language)).join(" · ");
  }
  /** What TARS does instead, with the times the person has set. */
  private instead(f: Found) {
    const t = this.t, s = this.s, c = cover(this.inv, s, f), m = f.match, plan = s.house.plan.work;
    if (f.verdict === "unsure") return t("others.with.unsure");
    if (f.verdict === "other") return t("others.with.outside");
    if (!m || c === "none") return t("others.with.none");
    const phase = m.by === "phase" ? m.phase : "waking";
    if (c === "skipped") return t("others.with.skipped", t(`phase.${(m.by === "phase" && leftOut(s, m)) || phase}`));
    if (m.by === "motion") return t("others.with.motion", s.options.motion.minutes);
    if (m.by === "wake") return t("others.with.wake", clock(plan.waking));
    if (m.by === "curve") return t("others.with.curve");
    // while the evening light is off, the first one that is taken over decides when it comes on
    const dark = s.features.evening ? s.options.evening.when === "dark" : !!m.sun, off = t("others.with.off", clock(plan.night));
    return phase === "night" ? off : `${dark ? t("others.with.dark") : t("others.with.evening", clock(plan.evening))}${m.until ? `. ${off}` : ""}`;
  }
  private called(f: Found) { return f.verdict === "other" ? this.t("others.outside", listed(f.lamps.map((id) => { const d = this.inv.devices.find((x) => x.id === id); return d ? nameOf(this.s, d) : id; }), this.s.language)) : f.name; }
  private decide(f: Found, take: boolean, sure = false) {
    const t = this.t;
    if (take && !sure && needsSecond(this.inv, this.s, f)) { this._about = f.id; this.open(f.verdict === "unsure" ? "look" : "sure"); return; }
    this.close();
    const does = cover(this.inv, this.s, f) !== "none" && cover(this.inv, this.s, f) !== "skipped";
    this.store.change((s) => (take ? takeOver(this.inv, s, f, sure) : keep(this.inv, s, f)), f.verdict === "other" ? this.called(f) : t(!take ? "others.done.keep" : does ? "others.done.replace" : "others.done.off", f.name));
  }
  /** How far it really is. Only once TARS has started, before that everything is a plan. */
  private standing(f: Found, now: ReturnType<typeof outcome>): { text: string; tone: "replace" | "waiting" | "keep"; busy?: boolean; again?: Key } | undefined {
    const t = this.t, st = this.store.standing[f.id];
    if (!this.inSettings || f.verdict === "other") return undefined;
    if (st?.now === "switching") return { text: t("others.st.switching"), tone: "keep", busy: true };
    if (st?.now === "restoring") return { text: t("others.st.restoring"), tone: "keep", busy: true };
    if (now === "changed" || st?.now === "changed") return { text: t(st?.now === "changed" && now === "keep" ? "others.st.changed.keep" : "others.changed"), tone: "waiting" };
    if (st?.now === "gone") return { text: t("others.st.gone"), tone: "keep" };
    if (st?.now === "on_again") return { text: t("others.st.onagain"), tone: "waiting", again: ["yes", "off"].includes(cover(this.inv, this.s, f)) ? "others.st.again.tars" : "others.st.again.off" };
    if (now !== "replace") return st?.now === "replaced" && now === "waiting" ? { text: t("others.st.needed"), tone: "waiting" } : undefined;
    if (st?.now === "failed") {
      const why: Key = st.problem === "not_served" ? "others.st.notserved" : st.problem === "still_running" ? "others.st.running" : st.problem === "interrupted" ? "others.st.interrupted" : st.problem === "given_back" ? "others.st.givenback" : "others.st.failed";
      return { text: t(why), tone: "waiting", again: "others.st.again" };
    }
    return st?.now === "replaced" ? undefined : { text: t("others.st.soon"), tone: "keep", busy: true };
  }
  private async again(f: Found) {
    this._again = f.id;
    await this.act.tryAgain?.(f.id);
    this._again = "";
  }
  private foundCard(f: Found) {
    const t = this.t, s = this.s, now = outcome(this.inv, s, f), out = f.verdict === "other", ids = [...new Set([...f.lamps, ...(s.others[f.id]?.lamps ?? [])])], c = cover(this.inv, s, f);
    const st = this.standing(f, now);
    const state = st ? st.text : now === "waiting" ? t("others.waiting") : now === "changed" ? t("others.changed") : now === "keep" ? t(out ? "others.kept.outside" : ids.length ? "others.kept" : "others.kept.unknown") : t(out ? "others.replaced.outside" : this.inSettings ? "others.replaced.now" : "others.replaced");
    return html`<section class="card fd ${st?.tone ?? now}"><div class="fh"><span class="disc ${(st?.tone ?? now) === "replace" ? "on" : ""}">${icon(f.icon as IconName)}</span><span class="t"><h2>${this.called(f)}</h2><small>${t(`others.from.${f.from}`)}${f.runs === undefined ? "" : `, ${f.runs ? t("others.runs", f.runs) : t("others.runs.0")}`}</small></span></div>
      <dl><div><dt>${t("others.now")}</dt><dd>${f.does}${f.also ? html` ${t("others.also", listed(f.also, s.language))}.` : nothing}<small>${this.lampList(ids)}</small></dd></div><div><dt>${t("others.then")}</dt><dd class=${["none", "skipped"].includes(c) ? "no" : ""}>${this.instead(f)}${f.match && (c === "yes" || c === "off") ? html`<small class="plus">${t(`others.plus.${f.match.by}`)}</small>` : nothing}</dd></div></dl>
      <div class="fe">${f.verdict === "unsure" ? html`<button class="btn small" @click=${() => { this._about = f.id; this.open("look"); }}>${icon("bulb", 18)}${t("others.look")}</button>`
        : this.segment(this.called(f), [["keep", t(out ? "others.outside.keep" : "others.keep")], ["replace", t(out ? "others.outside.done" : c === "none" || c === "skipped" ? "others.switchoff" : "others.replace")]], now === "changed" ? "keep" : s.others[f.id]?.do ?? "keep", (v) => this.decide(f, v === "replace"))}
        ${st?.again ? html`<button class="btn small" ?disabled=${this._again === f.id} @click=${() => this.again(f)}>${this._again === f.id ? html`<i class="spin"></i>` : nothing}${t(st.again)}</button>` : nothing}
        <p class="state" role="status">${st?.busy ? html`<i class="spin"></i>` : icon({ replace: "check", waiting: "alert", changed: "alert", keep: "guard" }[st?.tone ?? now] as IconName, 16)}<span>${state}${now === "replace" && f.returns ? ` ${t("others.returns")}` : ""}${now === "replace" ? rivals(this.inv, s, f).map((x) => html` <b>${t("others.rival", this.lampList(x.lamps), this.called(x.by))}</b>`) : nothing}</span></p></div></section>`;
  }
  private others() {
    const t = this.t, mine = this.inv.found.filter(canDecide), rest = this.inv.found.filter((f) => !canDecide(f));
    return html`${this.head(t("others.title"), this.inv.found.length ? t("others.lead") : t(this.inv.blind ? "others.blind" : "others.none"))}
      ${mine.length ? html`<section><h2 class="lab">${t("others.clash")}</h2><div class="fds">${mine.map((f) => this.foundCard(f))}</div></section>` : nothing}
      ${rest.length ? html`<section><h2 class="lab">${t("others.stays")}</h2><div class="stack rest">${rest.map((f) => html`<div class="r"><span class="disc">${icon(f.icon as IconName)}</span><span class="t"><b>${f.name}</b><small>${t(`others.${f.verdict as "hand" | "safety" | "off"}.sub`)}</small></span></div>`)}</div></section>` : nothing}`;
  }
  /** The second question: names everything that would stop. */
  private sureSheet() {
    const t = this.t, f = this.inv.found.find((x) => x.id === this._about);
    if (!f) return nothing;
    const c = cover(this.inv, this.s, f), gone = [...(c === "none" || c === "skipped" ? [f.does] : []), ...(f.also ?? [])];
    return html`${this.sheetHead(t("others.sure.title", f.name))}<section><h3 class="lab">${t(c === "none" || c === "skipped" ? "others.sure.does" : "others.sure.stops")}</h3><ul class="gone">${gone.map((x) => html`<li>${icon("close", 18)}<span>${x}</span></li>`)}</ul></section>
      <button class="btn pri" @click=${() => this.decide(f, false)}>${t("others.keep")}</button><button class="btn" @click=${() => this.decide(f, true, true)}>${t("others.sure.yes")}</button>`;
  }
  /** TARS can't read it, the person can: which lamps does it switch? */
  private lookSheet() {
    const t = this.t, s = this.s, f = this.inv.found.find((x) => x.id === this._about);
    if (!f) return nothing;
    const named = s.others[f.id]?.lamps ?? [];
    return html`${this.sheetHead(t("others.look.title"), f.name)}
      <div class="pickroom">${s.rooms.map((r) => ({ r, lamps: devicesIn(this.inv, s, r.id).filter((d) => isLamp(d, s)) })).filter((x) => x.lamps.length).map(({ r, lamps }) => html`<section><h3 class="lab">${r.name}</h3><div class="chips">${lamps.map((d) => this.pick(nameOf(s, d), f.lamps.includes(d.id) || named.includes(d.id), () => { if (!f.lamps.includes(d.id)) this.store.change((x) => { const o = (x.others[f.id] ??= { do: "keep" }); this.flip((o.lamps ??= []), d.id); }); }, this.deviceIcon(d, 16)))}</div></section>`)}</div>
      ${f.also ? html`<section><h3 class="lab">${t("others.sure.stops")}</h3><ul class="gone">${f.also.map((x) => html`<li>${icon("close", 18)}<span>${x}</span></li>`)}</ul></section>` : nothing}
      <p class="hint">${icon("alert")}<span>${t("others.sure.unsure")}</span></p>
      <button class="btn pri" @click=${() => this.decide(f, false)}>${t("others.look.keep")}</button><button class="btn" @click=${() => this.decide(f, true, true)}>${t("others.sure.yes")}</button>`;
  }

  // ------------------------------------------------------------------ end

  private overview() {
    const t = this.t, s = this.s, placed = this.inv.devices.filter((d) => s.devices[d.id]?.room && !s.devices[d.id].hidden).length, rest = homeless(this.inv, s).length, on = OFFERED.filter((f) => s.features[f]);
    const people = this.inv.people.filter((p) => s.messages.people[p.id]?.length).map((p) => p.name);
    const line = (page: PageId, i: IconName, title: string, sub?: string) => html`<button class="r" @click=${() => this.go({ page })}><span class="disc">${icon(i)}</span><span class="t"><b>${title}</b>${sub ? html`<small>${sub}</small>` : nothing}</span><span class="pill">${t("nav.change")}</span></button>`;
    const plan = s.house.plan.work, off = this.inv.found.filter((f) => f.verdict !== "other" && outcome(this.inv, s, f) === "replace").map((f) => t("others.quoted", f.name));
    return html`${this.head(t("overview.title"), t("overview.lead"))}
      <div class="stack sum">${line("rooms", "home", t("overview.rooms", s.rooms.length, placed), rest ? t("overview.homeless", rest) : undefined)}
        ${line("house", "clock", s.house.skip.work.some((p) => p === "evening" || p === "night") ? t("overview.day.n", PHASES.length - s.house.skip.work.length) : t("overview.day", clock(plan.evening), clock(plan.night)))}
        ${line("messages", "bell", people.length ? t("overview.people", listed(people, s.language)) : t("overview.nobody"))}
        ${line("features", "grid", on.length ? t("overview.features", on.length) : t("overview.features.0"), on.length ? listed(on.map((f) => t(`feature.${f}`)), s.language) : undefined)}
        ${this.inv.found.length ? line("others", "swap", off.length > 1 ? t("overview.others.n", off.length) : t(off.length ? "overview.others.1" : "overview.others.0"), off.length ? t("overview.others.off", listed(off, s.language)) : undefined) : nothing}</div>
      ${this.toggle({ on: s.backup, title: t("overview.backup"), sub: t("overview.backup.sub"), icon: icon("undo"), flip: () => this.store.change((x) => (x.backup = !x.backup)) })}`;
  }
  /** The last page. First the question whether Home Assistant opens with TARS from now on, and what that looks like. */
  private finished() {
    const t = this.t, f = this.act.front && this.store.front, asks = f && !f.asked, on = !!f?.on || this._front === "yes";
    if (!f) return html`<div class="card shot only">${featureArt.choreo()}</div>${this.head(t("done.title"), t("done.lead"))}`;
    return html`<div class="card shot only">${frontArt(on, t)}</div>${keyed(asks, html`<div class="turn">${asks ? this.head(t("front.ask.title"), t("front.ask.lead")) : this.head(t("done.title"), t(on ? "front.done.on" : "front.done.off"))}</div>`)}
      ${asks ? html`<div class="answer"><button class="btn pri" ?disabled=${!!this._front} @click=${() => this.opens(true)}>${t("front.ask.yes")}</button><button class="btn" ?disabled=${!!this._front} @click=${() => this.opens(false)}>${t("front.ask.no")}</button>
        <p class="note" role="status">${this._lost ? t("front.failed") : t("front.ask.back")}</p></div>` : nothing}`;
  }
  private async opens(on: boolean) {
    this._lost = false; this._front = on ? "yes" : "no";
    // the picture shows it at once, whatever Home Assistant still has to do
    const ok = await this.act.front!(on);
    this._front = ""; this._lost = !ok;
    haptic(this, ok ? "success" : "failure");
  }
  /** The same later in the settings: two ways, and what each of them means. */
  private front() {
    const t = this.t, on = this._front ? this._front === "yes" : !!this.store.front?.on;
    const way = (yes: boolean, i: IconName) => html`<button class="r choice" role="radio" aria-checked=${on === yes} ?disabled=${!!this._front} @click=${() => on !== yes && this.opens(yes)}><span class="disc">${icon(i)}</span><span class="t"><b>${t(yes ? "front.tars" : "front.own")}${yes ? html`<i class="best">${t("front.best")}</i>` : nothing}</b><small>${t(yes ? "front.tars.sub" : "front.own.sub")}</small></span><i class="dot"></i></button>`;
    return html`${this.head(t("front.title"), t("front.lead"))}<div class="cols even"><div class="card shot only">${frontArt(on, t)}</div>
      <div class="stack"><div class="stack" role="radiogroup" aria-label=${t("front.title")}>${way(true, "home")}${way(false, "dashboard")}</div><p class="note" role="status">${this._lost ? t("front.failed") : t("front.note")}</p></div></div>`;
  }

  // ------------------------------------------------------------------ cameras

  private cameras() { return html`<tars-cameras .store=${this.store} .act=${this.act} @told=${(e: CustomEvent<string>) => this.say(e.detail)}></tars-cameras>`; }

  // ------------------------------------------------------------------ frame

  private sheetHead(title: string, sub = "") { return html`<div class="sh"><h2>${title}${sub ? html`<small>${sub}</small>` : nothing}</h2><button class="round" aria-label=${this.t("nav.close")} @click=${this.close}>${icon("close")}</button></div>`; }
  private content() {
    const p = this.page;
    if (p.startsWith("ask:")) return this.ask(p.slice(4) as Ask);
    return { language: () => this.language(), why: () => this.why(), way: () => this.way(), ai: () => this.ai(), rooms: () => this.rooms(), devices: () => this.devices(), hue: () => this.hue(), house: () => this.house(), messages: () => this.messages(), features: () => this.features(), moments: () => html`<tars-moments .store=${this.store} .live=${this.act.live} .open=${this.moment} @open=${(e: CustomEvent<string>) => this.emit("moment", e.detail)} @told=${(e: CustomEvent<string>) => this.say(e.detail)}></tars-moments>`, modes: () => html`<tars-room-modes .store=${this.store} .live=${this.act.live} .real=${this.act.mode} .open=${this.moment} @open=${(e: CustomEvent<string>) => this.emit("moment", e.detail)} @told=${(e: CustomEvent<string>) => this.say(e.detail)}></tars-room-modes>`, extras: () => (this.act.extras ? html`<tars-extras .s=${this.s} .act=${this.act.extras} .open=${this.moment} @open=${(e: CustomEvent<string>) => this.emit("moment", e.detail)}></tars-extras>` : nothing), cameras: () => html`${this.hero("camera")}${this.cameras()}`, others: () => this.others(), overview: () => this.overview(), picture: () => html`${this.head(this.t("look.title"), this.t("look.lead"))}<tars-look .store=${this.store}></tars-look>`, front: () => this.front(), help: () => html`<tars-help .store=${this.store} .report=${this.act.report}></tars-help>`, done: () => this.finished() }[p as Exclude<PageId, `ask:${Ask}`>]();
  }
  private apartSheet() {
    const room = this.s.rooms.find((r) => r.id === this._room);
    if (!room) return nothing;
    // what the sensor says is only true for a moment
    this.later("lux", () => { if (this._sheet === "apart") this.requestUpdate(); }, 4000);
    return apartSheet(this.desk, room, (a, b) => this.sheetHead(a, b), () => this.close(), (topics, changed, body) => this.finer("apart", listed(topics, this.s.language), changed, body));
  }
  private sheetBody() {
    return { room: () => this.roomSheet(), new: () => this.newSheet(), merge: () => this.mergeSheet(), move: () => this.moveSheet(), device: () => this.deviceSheet(), group: () => this.groupSheet(), sure: () => this.sureSheet(), look: () => this.lookSheet(), apart: () => this.apartSheet(), waking: () => wakeSheet(this.desk, this._about, (a, b) => this.sheetHead(a, b), () => this.close()), "": () => nothing }[this._sheet]();
  }
  render() {
    if (!this.store) return nothing;
    this.pending = undefined;
    const sheet = !!this._sheet, demo = this._demo && this.inv.devices.find((d) => d.id === this._demo!.id), drag = this._drag && this.inv.devices.find((d) => d.id === this._drag!.id);
    return html`<div class="wrap" ?inert=${sheet}><div class="pg ${this.page === "cameras" ? "ask camera" : this.page.replace(":", " ")}">${this.proposed()}${this.inSettings && !this.moment && this.page === "moments" && !this.s.features.choreo ? this.power("choreo") : nothing}${this.content()}</div></div>
      ${this.bar()}
      <div class="scrim ${sheet ? "on" : ""}" @click=${this.close}></div>
      <div class="sheet ${this._sheet} ${sheet ? "on" : ""}" role="dialog" aria-modal="true" tabindex="-1" ?inert=${!sheet}><div>${this.sheetBody()}</div></div>
      <div class="toast ${this._toast ? "on" : ""}" role="status"><span>${this._toast?.text}</span>${this._toast?.undo ? html`<button @click=${() => { this.store.undo(); this._toast = null; }}>${this.t("nav.undo")}</button>` : nothing}</div>
      <div class="push ${this._phone ? "on" : ""}" role="status">${this._phone ? html`<span class="disc on">${icon("home")}</span><span class="t"><b>${this.t("messages.test.title")}</b><small>${this.t("messages.test.text")}</small></span>` : nothing}</div>
      ${demo ? html`<div class="dev demo" aria-hidden="true" style="left:${this._demo!.x}px;top:${this._demo!.y}px;width:${this._demo!.w}px;--dx:${this._demo!.dx}px;--dy:${this._demo!.dy}px" @animationend=${(e: AnimationEvent) => e.animationName === "demo" && this.stopDemo()}>${this.deviceIcon(demo, 16)}<span>${nameOf(this.s, demo)}</span><i>${icon("cursor", 24)}</i></div>` : nothing}
      ${drag ? html`<div class="ghost" style="left:${this._drag!.x}px;top:${this._drag!.y}px">${this.deviceIcon(drag, 16)}<span>${this._sel.size > 1 ? this.t("rooms.count", this._sel.size) : nameOf(this.s, drag)}</span></div>` : nothing}`;
  }

  static styles = [style, artStyle, boxStyle, apartStyle, css`
    :host { display: block; }
    /* the editor for light moments fills the window instead of growing */
    .wrap { container-type: inline-size; } .cols, .col { display: grid; gap: 22px; align-content: start; }
    .pg { display: grid; gap: 22px; align-content: start; animation: rise .5s var(--out) backwards; }
    /* the editor for light moments fills the window instead of growing */
    @media ${WORK} { :host([fill]), :host([fill]) .wrap, :host([fill]) .pg { height: 100%; } :host([fill]) .pg { grid-template-rows: minmax(0, 1fr); align-content: stretch; } }
    header { display: grid; gap: 12px; max-width: 46em; } h2.lab { font-weight: 400; }
    .waits { background: linear-gradient(110deg, rgba(255, 183, 101, .24), rgba(255, 170, 90, .1)); box-shadow: var(--edge), 0 0 34px rgba(255, 178, 104, .12); } .waits .t small { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
    .big { display: flex; align-items: center; justify-content: space-between; min-height: 76px; padding: 0 24px; border-radius: 26px; background: var(--card); box-shadow: var(--edge); transition: background-color .3s, color .3s, transform .24s var(--spring); }
    .big b { font-size: 24px; font-weight: 450; letter-spacing: -.03em; } .big i { opacity: 0; } .big[aria-checked="true"] { background: var(--text); color: var(--ink); } .big[aria-checked="true"] i { opacity: 1; }
    .many { container-type: inline-size; } .pics { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 216px), 1fr)); gap: 12px; }
    /* whatever is left over in the last row shares its whole width */
    @container (min-width: 440px) { .many .pics { grid-template-columns: repeat(2, minmax(0, 1fr)); } .many .pic:last-child:nth-child(2n + 1) { grid-column: 1 / -1; } .many .pic:last-child:nth-child(2n + 1) .im { aspect-ratio: 320 / 92; } }
    @container (min-width: 690px) { .many .pics { grid-template-columns: repeat(6, minmax(0, 1fr)); } .many .pic, .many .pic:last-child:nth-child(n) { grid-column: span 2; } .many .pic:last-child:nth-child(n) .im { aspect-ratio: 160 / 92; } .many .pic:last-child:nth-child(3n + 2), .many .pic:nth-last-child(2):nth-child(3n + 1) { grid-column: span 3; } .many .pic:last-child:nth-child(3n + 2) .im, .many .pic:nth-last-child(2):nth-child(3n + 1) .im { aspect-ratio: 240 / 92; } .many .pic:last-child:nth-child(3n + 1) { grid-column: 1 / -1; } .many .pic:last-child:nth-child(3n + 1) .im { aspect-ratio: 480 / 92; } }
    @container (min-width: 960px) { .many .pics { grid-template-columns: repeat(12, minmax(0, 1fr)); } .many .pic, .many .pic:last-child:nth-child(n), .many .pic:nth-last-child(2):nth-child(n) { grid-column: span 3; } .many .pic .im, .many .pic:last-child:nth-child(n) .im, .many .pic:nth-last-child(2):nth-child(n) .im { aspect-ratio: 160 / 84; } .many .pic:is(:last-child:nth-child(4n + 3), :nth-last-child(2):nth-child(4n + 2), :nth-last-child(3):nth-child(4n + 1)) { grid-column: span 4; } .many .pic:is(:last-child:nth-child(4n + 3), :nth-last-child(2):nth-child(4n + 2), :nth-last-child(3):nth-child(4n + 1)) .im { aspect-ratio: 214 / 84; } }
    .pics.two { grid-template-columns: repeat(auto-fit, minmax(min(100%, 230px), 1fr)); }
    .pic { position: relative; display: grid; grid-template-rows: auto 1fr; border-radius: 24px; overflow: hidden; background: var(--card); box-shadow: var(--edge); transition: transform .24s var(--spring), background-color .3s, color .3s; }
    .pic .im { display: block; aspect-ratio: 160 / 92; overflow: hidden; } .pic .tx { padding: 13px 16px 16px; line-height: 1.32; } .pic b { display: block; font-weight: 500; font-size: 15.5px; margin-bottom: 3px; } .pic small { display: block; font-size: 13px; color: var(--dim); text-wrap: pretty; }
    .pic > .sw { position: absolute; right: 12px; top: 12px; background: rgba(20, 14, 10, .6); }
    .opens { transition: transform .5s var(--spring), background-color .3s; } .opens:has(> .open:active) { transform: scale(.975); transition-duration: .12s; } .pic > .open { position: absolute; z-index: 1; inset: 0; border-radius: inherit; } .pic > .open:focus-visible { outline-offset: -3px; }
    .pic > .swb { position: absolute; z-index: 2; right: 0; top: 0; width: 68px; height: 50px; display: grid; place-items: center; border-radius: 18px; } .pic > .swb .sw { background: rgba(20, 14, 10, .6); } .opens .tx { padding-right: 42px; } .go { position: absolute; right: 13px; bottom: 17px; color: var(--dim); transition: translate .4s var(--out); }
    .power { max-width: 460px; } .power .r { min-height: 62px; border-radius: 20px; background: var(--card); box-shadow: var(--edge); padding-right: 16px; }
    .pic:is([role="switch"], .opens):not(.on) .im { filter: saturate(.35) brightness(.72); } .pic .im { transition: filter .4s; }
    @media (hover: hover) and (pointer: fine) { .opens:hover { background: var(--row-hi); } .opens:hover .go { translate: 3px 0; } }
    .pic:disabled { cursor: default; opacity: .6; } .pic:disabled .sw { display: none; }
    .half { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; } .half.tight { gap: 2px; }
    .sees { display: grid; gap: 10px; } .sees li { display: flex; gap: 10px; align-items: flex-start; line-height: 1.35; } .sees li svg { margin-top: 1px; } .sees .ok svg { color: var(--green); } .sees .no svg { color: var(--red); }
    .code { font: 14px/1.5 ui-monospace, "SF Mono", Menlo, monospace; padding: 14px 18px; resize: vertical; user-select: text; -webkit-user-select: text; }
    .spin { width: 18px; height: 18px; border-radius: 50%; border: 2.5px solid currentColor; border-right-color: transparent; animation: spin .8s linear infinite; } @keyframes spin { to { transform: rotate(1turn); } }
    .look { display: grid; gap: 26px; } .look .art { border-radius: 26px; aspect-ratio: 160 / 96; height: auto; }
    .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 232px), 1fr)); gap: 8px; } .grid > .r > svg { color: var(--dim); }
    .icons { display: grid; grid-template-columns: repeat(auto-fill, minmax(48px, 1fr)); gap: 8px; } .icons .round { width: 44px; height: 44px; } .icons [aria-checked="true"] { background: var(--text); color: var(--ink); }
    .board { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 280px), 1fr)); gap: 12px; }
    .rm { display: grid; gap: 12px; align-content: start; transition: box-shadow .2s, background-color .2s; } .rm h2 { display: flex; align-items: center; gap: 10px; font-size: 15.5px; font-weight: 500; } .rm h2 svg { color: var(--warm); }
    .rm.over { box-shadow: inset 0 0 0 2px var(--warm); background: #3a332b; } .gr.over { box-shadow: inset 0 0 0 2px var(--warm); background: #4a3a29; } .gr { transition: box-shadow .2s, background-color .2s; } .home0 { background: var(--amber-bg); } .home0 h2 svg { color: var(--amber); }
    .devs { display: flex; flex-wrap: wrap; gap: 6px; } .gr { border-radius: 16px; padding: 6px 8px 8px; background: rgba(0, 0, 0, .17); } .gh { display: flex; align-items: center; justify-content: space-between; font-size: 12.5px; color: var(--dim); padding: 0 0 4px 6px; }
    .mini { --reach: -10px -6px -2px; width: 32px; height: 32px; border-radius: 50%; display: grid; place-items: center; } /* the lamps below are close */
    .dev { display: inline-flex; align-items: center; gap: 8px; min-height: 40px; padding: 6px 14px 6px 12px; border-radius: 15px; background: var(--row-hi); font-size: 13.5px; line-height: 1.2; transition: background-color .2s, color .2s, opacity .2s; user-select: none; -webkit-user-select: none; }
    .dev svg { opacity: .8; } .dev.sel { background: var(--text); color: var(--ink); } .dev.sel svg { opacity: 1; } .dev.moving { opacity: .35; }
    .ghost { position: fixed; z-index: 30; pointer-events: none; transform: translate(-24px, -50%) rotate(-2deg); display: flex; align-items: center; gap: 8px; padding: 12px 16px; border-radius: 16px; background: var(--text); color: var(--ink); font-size: 13.5px; box-shadow: 0 18px 40px rgba(0, 0, 0, .5); }
    .demo { position: fixed; z-index: 8; pointer-events: none; white-space: nowrap; will-change: transform; animation: demo 2.7s both; } .demo i { position: absolute; right: 4px; bottom: -15px; color: #fff; filter: drop-shadow(0 0 1px #000) drop-shadow(0 2px 5px rgba(0, 0, 0, .7)); animation: demo-hand 2.7s both; } .demo i svg { opacity: 1; }
    @keyframes demo {
      0%, 8% { transform: none; background-color: var(--row-hi); color: var(--text); box-shadow: 0 0 0 rgba(0, 0, 0, 0); animation-timing-function: var(--out); }
      18% { transform: translateY(-5px) rotate(-2deg) scale(1.05); background-color: var(--text); color: var(--ink); box-shadow: 0 18px 40px rgba(0, 0, 0, .5); animation-timing-function: cubic-bezier(.5, 0, .2, 1); }
      50%, 64% { transform: translate(var(--dx), var(--dy)) rotate(-2deg) scale(1.05); background-color: var(--text); color: var(--ink); box-shadow: 0 18px 40px rgba(0, 0, 0, .5); animation-timing-function: cubic-bezier(.5, 0, .2, 1); }
      92%, 100% { transform: none; background-color: var(--row-hi); color: var(--text); box-shadow: 0 0 0 rgba(0, 0, 0, 0); }
    }
    @keyframes demo-hand { 0% { opacity: 0; transform: translate(26px, 22px); } 9% { opacity: 1; transform: none; } 13%, 64% { opacity: 1; transform: scale(.9); } 74%, 100% { opacity: 0; transform: translate(10px, 10px); } }
    .bar { position: fixed; z-index: 9; left: 50%; bottom: calc(14px + env(safe-area-inset-bottom)); transform: translateX(-50%); width: min(520px, calc(100vw - 20px)); border-radius: 30px; background: #4a4741; box-shadow: 0 20px 60px rgba(0, 0, 0, .6), var(--edge); padding: 14px; display: grid; gap: 10px; animation: up .4s var(--out); } @keyframes up { from { transform: translate(-50%, 40px); opacity: 0; } }
    .bt { display: flex; align-items: center; justify-content: space-between; padding-left: 8px; } .bt b { font-weight: 500; font-size: 15.5px; } .bt .round { background: rgba(255, 255, 255, .12); } .tools { display: grid; grid-auto-flow: column; grid-auto-columns: minmax(0, 1fr); gap: 6px; }
    .tool { display: grid; justify-items: center; gap: 4px; font-size: 12.5px; line-height: 1.2; padding: 8px 4px; border-radius: 16px; text-align: center; } .tool:hover { background: rgba(255, 255, 255, .08); }
    .shot { padding: 0; overflow: hidden; } .shot > .art { display: block; height: auto; aspect-ratio: 320 / 96; } .shot > div:last-child:not(.half) { padding: 16px 18px 18px; display: grid; gap: 8px; } .shot h2 { font-size: 17px; font-weight: 500; letter-spacing: -.015em; line-height: 1.25; } .shot .btn { margin-top: 6px; } .shot.only > .art { aspect-ratio: 160 / 62; }
    figure { margin: 0; position: relative; } figure .art { display: block; height: auto; } figcaption { position: absolute; left: 12px; bottom: 8px; font-size: 12.5px; color: #ffe6c7; }
    .bridgebtn { display: block; width: 100%; } .bridgebtn .art { display: block; height: auto; }
    .top { display: flex; flex-wrap: wrap; align-items: end; gap: 18px 32px; } .top header { flex: 1 1 340px; max-width: none; } .top .seg { flex: 1 1 300px; }
    .day { padding: 0; overflow: hidden; } .when { display: flex; flex-wrap: wrap; align-items: center; gap: 14px 24px; padding: 20px 20px 4px; } .q { flex: 1 1 260px; min-height: 86px; display: grid; gap: 6px; align-content: center; } .q h2 { font-size: 21px; font-weight: 450; letter-spacing: -.025em; line-height: 1.18; text-wrap: balance; } .q p { color: var(--dim); line-height: 1.4; text-wrap: pretty; } .set { display: grid; justify-items: center; gap: 4px; } .leave { --reach: -2px 0 -6px; min-height: 36px; padding: 0 14px; border-radius: 18px; font-size: 13.5px; color: var(--dim); } .leave:hover:not(:disabled) { color: var(--text); background: var(--row-hi); } .leave:disabled { opacity: .4; } .when .time { margin-left: -4px; } .when .time input { font-size: 31px; width: 112px; letter-spacing: -.04em; } .when .time .round { width: 52px; height: 52px; }
    .clocks { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 4px; padding: 12px 12px 0; } .clocks button { display: grid; justify-items: center; gap: 5px; padding: 11px 2px 9px; border-radius: 16px; font-size: clamp(11.5px, 3.7cqw, 14px); line-height: 1.2; color: var(--dim); position: relative; transition: background-color .3s, color .3s; } .clocks button::before { content: ""; position: absolute; left: 22%; right: 22%; bottom: 3px; height: 3px; border-radius: 2px; background: var(--c); opacity: .75; } .clocks b { font-weight: 450; display: none; } .clocks .out > * { opacity: .45; } .clocks .out::before { opacity: 0 !important; } .clocks [aria-checked="true"] { background: var(--row-hi); color: var(--text); } .clocks [aria-checked="true"]::before { opacity: 1; }
    /* seven beside each other on a narrow phone: they meet in the middle of the gap */ .clocks button::after { content: ""; position: absolute; inset: 0 max(-2px, min(0px, calc((100% - 44px) / 2))); }
    .below { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 14px; padding: 14px 20px 20px; }
    .time { display: flex; align-items: center; gap: 4px; flex: none; } .time input, .time b { width: 62px; text-align: center; font: inherit; font-size: 18px; font-weight: 450; letter-spacing: -.02em; color: inherit; background: none; border: 0; border-radius: 10px; padding: 6px 0; } .time .round { background: var(--row-hi); }
    /* a time is typed on 44 px as well, and looks as before */
    .time input { padding-block: 8.5px; margin-block: -2.5px; } .when .time input, .quiet .time input { padding-block: 6px; margin-block: 0; }
    .days .chip { flex: 1 1 44px; justify-content: center; padding: 0 6px; }
    .levels { display: grid; gap: 2px; border-radius: 22px; overflow: hidden; box-shadow: var(--edge); } .levels li { display: flex; gap: 14px; align-items: center; padding: 13px 16px; background: var(--card); } .levels .t { line-height: 1.35; } .levels b { font-weight: 500; } .levels small { display: block; font-size: 13px; color: var(--dim); text-wrap: pretty; }
    .danger .disc { background: #ff6b54; color: #2a0b05; } .urgent .disc { background: #ffb547; color: #2c1a02; } .normal .disc { background: var(--warm-bg); color: var(--warm); } .levels .danger { background: #43271f; } .levels .urgent { background: #3f3220; }
    .box > .band { margin-top: -2px; } .band { position: relative; height: 62px; border-radius: 18px; overflow: hidden; transition: background .4s; } .band i { position: absolute; top: 0; bottom: 0; width: 1px; background: rgba(20, 14, 10, .35); }
    .times { display: grid; grid-auto-flow: column; grid-auto-columns: minmax(0, 1fr); gap: 10px; } .times li { display: grid; align-content: start; line-height: 1.35; } .times b { font-size: 17px; font-weight: 450; letter-spacing: -.02em; } .times span { font-size: 13.5px; } .times small { font-size: 12.5px; color: var(--dim); }

    .who { display: grid; gap: 10px; } .who b { font-weight: 500; font-size: 15.5px; } .who small { margin-top: -6px; color: var(--dim); font-size: 13px; line-height: 1.4; } .quiet { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 16px; } .quiet .lab { margin-bottom: 6px; } .quiet .time input, .quiet .time b { font-size: 24px; width: 88px; }
    label .note { display: block; margin-top: 8px; }
    .taken { display: flex; align-items: center; gap: 7px; margin-top: 8px; font-size: 13.5px; line-height: 1.3; color: var(--warm); } .taken svg { flex: none; } .q .taken { margin-top: 0; color: var(--warm); font-size: 13.5px; } .quiet .taken { grid-column: 1 / -1; }
    .goods { display: grid; gap: 10px; } .good { display: flex; gap: 14px; align-items: center; padding: 14px 16px; } .good .t { line-height: 1.35; } .good b { display: block; font-weight: 500; font-size: 15.5px; } .good small { font-size: 13.5px; color: var(--dim); text-wrap: pretty; }
    .cv { padding: 18px 18px 12px; display: grid; gap: 14px; } .cvh { display: grid; gap: 4px; } .cvh h2 { font-size: 18px; font-weight: 500; letter-spacing: -.02em; line-height: 1.2; } .cvh p { color: var(--dim); line-height: 1.4; text-wrap: pretty; min-height: 2.8em; } .cvh b { font-weight: 500; color: var(--text); } .cv tars-curve { margin: 4px 14px 0; }
    .glow { display: grid; gap: 14px; padding: 14px 20px 6px; } .glow .lab { display: flex; justify-content: space-between; gap: 10px; } .glow .lab b { font-weight: 500; color: var(--text); } .days + .note { margin-top: 10px; }
    .fds { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 340px), 1fr)); gap: 12px; } .fd { display: flex; flex-direction: column; gap: 16px; padding: 18px; } .fh { display: flex; gap: 14px; align-items: center; } .fh h2 { font-size: 17px; font-weight: 500; letter-spacing: -.015em; line-height: 1.22; } .fh small { font-size: 12.5px; color: var(--dim); }
    .fd dl { display: grid; gap: 12px; margin: 0; } .fd dl > div { display: grid; align-items: baseline; grid-template-columns: 76px minmax(0, 1fr); gap: 10px; line-height: 1.4; } .fd dt { color: var(--dim); font-size: 13.5px; } .fd dd { margin: 0; text-wrap: pretty; } .fd dd small { display: block; margin-top: 3px; font-size: 12.5px; color: var(--dim); } .fd dd.no { color: var(--dim); } .fd dd .plus { color: var(--warm); } .fe { margin-top: auto; display: grid; gap: 10px; } .fe .btn { width: 100%; min-height: 52px; } .state { display: flex; gap: 8px; min-height: 40px; font-size: 12.5px; line-height: 1.4; color: var(--dim); } .state b { font-weight: 500; color: var(--text); } .state svg { flex: none; margin-top: 1px; } .replace .state svg { color: var(--green); } .waiting .state svg, .changed .state svg { color: var(--amber); } .state .spin { flex: none; width: 16px; height: 16px; margin-top: 2px; }
    .gone { display: grid; gap: 10px; } .gone li { display: flex; gap: 10px; line-height: 1.4; } .gone svg { flex: none; margin-top: 1px; color: var(--red); } section > .note { margin: -4px 0 12px; } .rh { display: flex; align-items: center; justify-content: space-between; min-height: 40px; } .rh h3 { display: flex; align-items: center; gap: 10px; font-weight: 500; } .rh svg { color: var(--dim); } .rh .all { min-height: 40px; padding: 0 10px; margin-right: -10px; border-radius: 22px; color: var(--dim); font-size: 13.5px; } .rh .all:hover { color: var(--text); } .pickroom { display: grid; gap: 16px; max-height: 38dvh; overflow-y: auto; overscroll-behavior: contain; margin: 0 -4px; padding: 0 4px; }
    .scrim { position: fixed; inset: 0; z-index: 10; background: rgba(0, 0, 0, .55); opacity: 0; pointer-events: none; transition: opacity .42s var(--out); } .scrim.on { opacity: 1; pointer-events: auto; }
    .sheet { position: fixed; z-index: 11; left: 10px; right: 10px; bottom: calc(10px + env(safe-area-inset-bottom)); max-width: 520px; margin: 0 auto; max-height: calc(100dvh - 40px); overflow-y: auto; overscroll-behavior: contain; background: var(--sheet); border-radius: 32px; box-shadow: 0 -20px 60px rgba(0, 0, 0, .5), var(--edge); padding: 20px 20px 24px; transform: translateY(calc(100% + 60px)); visibility: hidden; transition: transform .5s var(--out), visibility 0s .5s; } .sheet.on { transform: none; visibility: visible; transition: transform .5s var(--out), visibility 0s; }
    .sheet > div { display: grid; gap: 18px; } .sh { display: flex; align-items: center; gap: 12px; } .sh h2 { flex: 1; font-size: 24px; font-weight: 450; letter-spacing: -.03em; line-height: 1.12; } .sh small { display: block; font-size: 13.5px; letter-spacing: 0; color: var(--dim); font-weight: 400; margin-top: 4px; }
    .toast { position: fixed; z-index: 12; left: 14px; right: 14px; bottom: calc(100px + env(safe-area-inset-bottom)); max-width: 460px; margin: 0 auto; min-height: 52px; border-radius: 28px; background: #4a4741; box-shadow: 0 12px 40px rgba(0, 0, 0, .5), var(--edge); display: flex; align-items: center; gap: 10px; padding: 6px 8px 6px 20px; font-size: 13.5px; line-height: 1.3; opacity: 0; transform: translateY(20px); visibility: hidden; transition: transform .4s var(--out), opacity .3s, visibility 0s .4s; } .toast.on { opacity: 1; transform: none; visibility: visible; transition: transform .4s var(--out), opacity .3s; } .toast span { flex: 1; } .toast button { min-height: 40px; padding: 0 16px; border-radius: 22px; font-weight: 500; background: rgba(242, 239, 233, .14); }
    .push { position: fixed; z-index: 13; top: calc(12px + env(safe-area-inset-top)); left: 12px; right: 12px; max-width: 400px; margin: 0 auto; border-radius: 24px; padding: 12px 16px 12px 12px; display: flex; align-items: center; gap: 12px; background: rgba(238, 232, 222, .97); color: #1f1a14; box-shadow: 0 18px 50px rgba(0, 0, 0, .5); transform: translateY(calc(-100% - 30px)); transition: transform .6s var(--spring); } .push.on { transform: none; } .push b { display: block; font-weight: 600; font-size: 13.5px; line-height: 1.3; } .push small { font-size: 13.5px; } .push .disc { background: #6d3f1e; color: #ffd9a8; border-radius: 11px; }
    .choice { min-height: 78px; padding: 14px 18px 14px 14px; } .choice[aria-checked="true"] { box-shadow: inset 0 0 0 2px var(--text); } .choice .t small { font-size: 13.5px; margin-top: 2px; } .choice .t b { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 10px; } .choice .best { padding: 3px 9px; border-radius: 10px; background: var(--warm-bg); color: var(--warm); font: 500 13px/1.3 "Geist Variable", sans-serif; vertical-align: 1px; }
    .choice .dot { width: 24px; height: 24px; border-radius: 50%; flex: none; box-shadow: inset 0 0 0 2px rgba(242, 239, 233, .4); transition: box-shadow .5s var(--spring); } .choice[aria-checked="true"] > .dot { box-shadow: inset 0 0 0 7px var(--text); }
    .card.shot.only > .art.a-front { aspect-ratio: 320 / 184; }
    .turn { display: grid; gap: 12px; animation: turn .6s var(--out); } @keyframes turn { from { opacity: 0; transform: translateY(14px); } } .answer { display: grid; gap: 10px; width: 100%; } .answer .note { text-align: center; margin: 6px auto 0; }
    .sheet .cols, .sheet .col { gap: 18px; } .sheet .r.in { margin-left: 28px; width: auto; }
    @media (min-width: 800px) {
      .sheet { inset: 0; margin: auto; max-width: calc(100vw - 48px); width: 520px; height: fit-content; max-height: calc(100dvh - 48px); padding: 28px; transform: translateY(40px); opacity: 0; transition: transform .42s var(--out), opacity .3s, visibility 0s .42s; } .sheet.on { opacity: 1; transition: transform .42s var(--out), opacity .3s, visibility 0s; }
      .sheet.room { width: 840px; } .sheet.room .cols { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 28px; } .sheet.room > div > .btn, .sheet.device > div > .btn { justify-self: end; width: auto; min-width: 200px; }
      .sheet.move, .sheet.merge { width: 720px; } .sheet.move > div > .stack, .sheet.merge > div > .stack { grid-template-columns: repeat(2, minmax(0, 1fr)); align-items: start; }
    }
    @container (min-width: 620px) { .goods { grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; } .good { flex-direction: column; align-items: flex-start; gap: 10px; padding: 16px 18px 18px; } }
    @container (min-width: 1000px) { .good { flex-direction: row; gap: 14px; } }
    @container (min-width: 660px) { .top .seg { flex: 0 1 300px; } }
    @container (min-width: 560px) { .glow { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 24px; } .cvh p { min-height: 0; } .clocks b { display: block; } .clocks button { font-size: 13px; } }
    @container (min-width: 760px) {
      .cols { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 28px; }
      .language .stack { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; } .language .big { min-height: 150px; padding: 0 32px; } .language .big b { font-size: 31px; }
      .way .pics { gap: 18px; } .way .tx { padding: 20px 24px 24px; } .way .pic b { font-size: 20px; letter-spacing: -.02em; } .way .pic small { font-size: 14.5px; }
      .when { padding: 26px 32px 6px; } .q h2 { font-size: 25px; } .q p { font-size: 15.5px; } .glow { padding: 16px 32px 8px; } .clocks { padding: 14px 24px 0; gap: 8px; } .clocks button { padding: 13px 4px 12px; font-size: 13.5px; } .below { padding: 18px 32px 26px; }
      .fds:has(> :only-child) dl { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 28px; }
      .sum, .rest:not(:has(> :only-child)) { grid-template-columns: repeat(2, minmax(0, 1fr)); } .levels li { padding: 18px 20px; }
      .look { justify-items: center; text-align: center; } .look .art { max-width: 620px; }
      .pg.front .cols.even { align-items: center; }
      .done .shot:has(.a-front) { width: min(540px, 100%); } .answer { grid-template-columns: repeat(2, minmax(0, 1fr)); width: min(540px, 100%); } .answer .note { grid-column: 1 / -1; }
      .done { justify-items: center; text-align: center; gap: 30px; } .done .shot { width: min(720px, 100%); } .done .lead { margin: 0 auto; }
      /* a question with its picture beside it */

      /* cameras need the width: the picture of the question stands beside its words only */

      .ai .half { gap: 14px; } .ai > .stack:last-child { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    }
    @media (max-width: 420px) { .half:not(.tight) { grid-template-columns: 1fr; } .sheet .half { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
  `];
}
if (!customElements.get("tars-page")) customElements.define("tars-page", TarsPage);
