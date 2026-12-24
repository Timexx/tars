// <tars-guest-room>: the remote of a room. Guests see it on their phone, and hosts see the very same inside TARS to help
// (`host`). It knows no keys and no addresses: it gets a `stay`, and says what somebody did with the event `act`.
import { LitElement, html, nothing, type PropertyValues, type TemplateResult } from "lit";
import { keyed } from "lit/directives/keyed.js";
import { repeat } from "lit/directives/repeat.js";
import { icon, roomIcon, type IconName } from "../ui/icons";
import { still } from "../ui/motion";
import "../ui/sheet";
import { roomy, style } from "../ui/style";
import { Own, type Part } from "./own";
import { Held, buzz, wifiCard, wifiStyles } from "./parts";
import { SCENE_LEVEL, pictureStyles, roomPicture, switchPicture, switchStyles } from "./picture";
import { roomStyles } from "./room-styles";
import { clockOf, course, from, greeting, lastDay, short, spoken, step, weekday } from "./time";
import { SCENES, type Act, type Clock, type Guest, type Kind, type Scene, type Stay } from "./types";
import { langOf, named, words, type Lang } from "./words";

/** Brightness and times are sent after a short pause, the last value counts. */
const PAUSE = 400;
const HELP_AGAIN = 120_000, TOAST = 6000;
const OFF_CHIPS = ["23:00", "00:00", "01:00"], WAKE_CHIPS = ["07:00", "08:00", "09:00", "10:00"];

type Open = "off" | "wake" | "help";
type Draft = { at: Clock; once: boolean; kind: Kind };

export class TarsGuestRoom extends LitElement {
  static properties = {
    stay: { attribute: false }, host: { type: Boolean, reflect: true }, offline: { type: Boolean }, lang: { reflect: true },
    _sheet: { state: true }, _draft: { state: true }, _remote: { state: true }, _back: { state: true }, _toast: { state: true }, _copied: { state: true },
  };
  stay?: Stay | Guest;
  host = false;
  offline = false;
  lang: Lang = langOf(globalThis.navigator?.language);
  private _sheet: Open | null = null;
  /** what the sheet shows while nothing is set yet. `fresh`: opened to set something new */
  private _draft: Draft & { fresh: boolean } = { at: "00:00", once: false, kind: "bright", fresh: false };
  /** "to the remote" on the morning page */
  private _remote = false;
  /** the light switch on the wall is on again, and nobody has said what to do with the light */
  private _back = false;
  private _toast = "";
  private toastIcon: IconName = "bell";
  private _copied = false;

  private readonly own = new Own();
  private readonly held = new Held();
  private readonly pending = new Map<Part, { timer: number; act: Act }>();
  private seen?: Stay | Guest;
  private asked = 0;
  private timers = new Map<"own" | "toast" | "help", number>();

  private get t() { return words(this.lang); }
  /** The report with what was just done on top. */
  private get now(): Stay | Guest { return this.own.over(this.stay!); }
  private get named() { return named(this.lang); }
  private get me() { return this.stay && "me" in this.stay ? this.stay.me : ""; }
  private get wifi() { return !this.host && this.stay && "wifi" in this.stay ? this.stay.wifi : null; }

  disconnectedCallback() {
    super.disconnectedCallback();
    this.flush();
    this.held.end();
    for (const timer of this.timers.values()) clearTimeout(timer);
  }

  willUpdate(changed: PropertyValues) {
    if (!changed.has("stay") || !this.stay) return;
    const before = this.seen, next = this.stay;
    this.seen = next;
    if (!next.waking) this._remote = false;
    if (next.dead) this._back = false;
    if (!before) return;
    // another room is another story
    if (before.room.id !== next.room.id) { this.own.clear(); this._back = false; this._sheet = null; return; }
    if (before.dead && !next.dead) this._back = true;
    if (next.waking && !before.waking) this._sheet = null;
    this.tell(before, next);
  }

  /** A time changed by somebody else in the same room is said out loud, with who it was. */
  private tell(before: Stay, next: Stay) {
    const other = (part: Part, a: { on: boolean; at: Clock; once: boolean; by: string; kind?: Kind }, b: typeof a) =>
      !this.own.holds(part) && !!b.by && b.by !== this.me && (a.on !== b.on || (b.on && (a.at !== b.at || a.once !== b.once || a.kind !== b.kind)));
    let text = "";
    if (other("off", before.off, next.off)) text = next.off.on ? this.t("toast.off", next.off.by, spoken(next.off.at, this.lang)) : this.t("toast.off.stays", next.off.by);
    if (other("wake", before.wake, next.wake)) text = next.wake.on ? this.t("toast.wake", next.wake.by, spoken(next.wake.at, this.lang)) : this.t("toast.wake.none", next.wake.by);
    if (!text) return;
    this.say(text, "bell");
  }
  private say(text: string, sign: IconName) {
    this._toast = text;
    this.toastIcon = sign;
    this.schedule("toast", TOAST, () => (this._toast = ""));
  }

  private schedule(name: "own" | "toast" | "help", ms: number, run: () => void) {
    clearTimeout(this.timers.get(name));
    this.timers.set(name, window.setTimeout(run, ms));
  }

  updated() {
    // when an own change lets go, what is reported shows again
    const next = this.own.next();
    if (next !== null) this.schedule("own", next + 20, () => this.requestUpdate());
  }

  // ------------------------------------------------------------------ what somebody does

  private send(act: Act) {
    this.dispatchEvent(new CustomEvent<Act>("act", { detail: act, bubbles: true, composed: true }));
  }
  /** After a pause, and only the last one. */
  private later(part: Part, act: Act) {
    clearTimeout(this.pending.get(part)?.timer);
    this.pending.set(part, { act, timer: window.setTimeout(() => this.release(part), PAUSE) });
  }
  private release(part: Part) {
    const one = this.pending.get(part);
    if (!one) return;
    this.drop(part);
    // the five seconds count from the moment it leaves
    this.own.renew(part);
    this.send(one.act);
  }
  private drop(part: Part) {
    clearTimeout(this.pending.get(part)?.timer);
    this.pending.delete(part);
  }
  private flush() { for (const part of [...this.pending.keys()]) this.release(part); }
  private switchLight(on = !this.now.light.on) {
    const light = this.now.light;
    this.drop("light");
    this.own.keep("light", { on, level: on ? light.level || 60 : light.level });
    this.send({ what: "light", value: on });
    this.requestUpdate();
  }
  private dim(direction: 1 | -1) {
    const light = this.now.light;
    if (!light.on) return;
    const level = Math.min(100, Math.max(5, Math.round((light.level + direction * 15) / 5) * 5));
    if (level === light.level) return;
    this.own.keep("light", { level });
    this.later("light", { what: "level", value: level });
    this.requestUpdate();
  }
  private scene(scene: Scene) {
    this.drop("light");
    this.own.keep("light", { on: true, scene, level: SCENE_LEVEL[scene], colour: null });
    this.send({ what: "scene", value: scene });
    this.requestUpdate();
  }
  private lightIn(id: string, on: boolean) {
    this.own.keep(`room:${id}`, { on });
    this.send({ what: "room", value: { id, on } });
    this.requestUpdate();
  }
  private blind(to: "up" | "down") {
    this.own.keep("blind", { blind: to });
    this.send({ what: "blind", value: to });
    this.requestUpdate();
  }
  private restNow() {
    this.own.keep("rest", { rest: "on" });
    this.send({ what: "rest", value: true });
    this.requestUpdate();
  }
  private setOff(on: boolean, at = this.now.off.at, once = this.now.off.once) {
    this.own.keep("off", on ? { on, at, once, by: this.me } : { on, by: this.me });
    this.later("off", { what: "off", value: on ? { on, at, once } : { on } });
    this.requestUpdate();
  }
  private setWake(on: boolean, d: Draft = this.now.wake) {
    const { at, once, kind } = d;
    this.own.keep("wake", { wake: on ? { on, at, once, kind, by: this.me, skip: false } : { on, by: this.me, again: null } });
    this.later("wake", { what: "wake", value: on ? { on, at, once, kind } : { on } });
    this.requestUpdate();
  }
  private waking(value: "up" | "later" | "stop") {
    const again = value === "later" ? from(this.stay!.now, 10) : null;
    this.drop("wake");
    this.own.keep("wake", { waking: false, wake: { again } });
    this.send({ what: "waking", value });
    if (value === "up" && !this.host) this.say(this.named("greet.up", this.me), "waking");
    this.requestUpdate();
  }
  private help() {
    this.asked = Date.now();
    this.send({ what: "help", value: true });
    this.schedule("help", HELP_AGAIN, () => this.requestUpdate());
    this.requestUpdate();
  }

  // ------------------------------------------------------------------ sheets

  private open(which: Open) {
    const s = this.now;
    if (which !== "help") {
      const set = which === "off" ? s.off : s.wake;
      this._draft = { at: set.at, once: set.once, kind: s.wake.kind, fresh: !set.on };
    }
    this._copied = false;
    // what is behind steps back from the middle of what is in sight
    const main = this.renderRoot.querySelector<HTMLElement>("main");
    if (main) main.style.transformOrigin = `50% ${Math.max(0, innerHeight / 2 - main.getBoundingClientRect().top)}px`;
    this._sheet = which;
  }
  private close() { this.flush(); this._sheet = null; }
  /** The button that closes the sheet, through `<tars-sheet>` so that it goes the way it came. */
  private shut() { (this.renderRoot.querySelector("tars-sheet") as HTMLElement & { shut(): void } | null)?.shut(); }

  /** A time changed in the sheet. While one is on, it counts at once. */
  private pickOff(change: Partial<Draft>, chosen = false) {
    const s = this.now, d = { ...this._draft, ...(s.off.on ? { at: s.off.at, once: s.off.once } : {}), ...change };
    const set = chosen || s.off.on || !d.fresh;
    this._draft = { ...d, fresh: set ? false : d.fresh };
    if (set) this.setOff(true, d.at, d.once);
  }
  private pickWake(change: Partial<Draft>, chosen = false) {
    const s = this.now, d = { ...this._draft, ...(s.wake.on ? { at: s.wake.at, once: s.wake.once, kind: s.wake.kind } : {}), ...change };
    const set = chosen || s.wake.on || !d.fresh;
    this._draft = { ...d, fresh: set ? false : d.fresh };
    if (set) this.setWake(true, d);
  }

  private round(name: IconName, label: string, act: () => void, off = false) {
    return html`<button class="round big" aria-label=${label} ?disabled=${off} @pointerdown=${(e: PointerEvent) => this.held.down(e, act)} @pointerup=${this.held.end} @pointercancel=${this.held.end} @pointerleave=${this.held.end}
      @contextmenu=${(e: Event) => e.preventDefault()} @click=${(e: Event) => { buzz(e.currentTarget!); this.held.click(act); }}>${icon(name, 26)}</button>`;
  }
  private chip(text: string, pressed: boolean, act: () => void) {
    return html`<button class="chip num" aria-pressed=${pressed} @click=${(e: Event) => { buzz(e.currentTarget!); act(); }}>${text}</button>`;
  }
  private segment<T>(label: string, choices: [T, string][], chosen: T | null | undefined, act: (value: T) => void) {
    return html`<div class="seg" role="radiogroup" aria-label=${label}>${choices.map(([value, text]) => html`<button role="radio" aria-checked=${chosen === value} @click=${(e: Event) => { buzz(e.currentTarget!); act(value); }}>${text}</button>`)}</div>`;
  }
  private stepper(clock: Clock, size: number, earlier: string, later: string, pick: (at: Clock) => void) {
    // read the newest value at every step, so that holding goes on from where it is
    const by = (direction: 1 | -1) => () => pick(step(this.clockShown(), size, direction));
    return html`<div class="stepper">${this.round("minus", earlier, by(-1))}<p class="time num" aria-live="polite">${short(clock)}</p>${this.round("plus", later, by(1))}</div>`;
  }
  private clockShown(): Clock {
    const s = this.now, set = this._sheet === "off" ? s.off : s.wake;
    return set.on ? set.at : this._draft.at;
  }

  private offSheet(s: Stay) {
    const t = this.t, on = s.off.on, at = on ? s.off.at : this._draft.at, once = on ? s.off.once : this._draft.once;
    return html`<div class="sheetbody">
      ${this.stepper(at, 15, t("off.earlier"), t("off.later"), (next) => this.pickOff({ at: next }))}
      <div class="chips mid">
        ${this.chip(t("off.in30"), false, () => this.pickOff({ at: from(this.stay!.now, 30) }, true))}
        ${OFF_CHIPS.map((c) => this.chip(short(c), on && at === c, () => this.pickOff({ at: c }, true)))}
        ${this.chip(t("off.leave"), !on && !this._draft.fresh, () => { this._draft = { ...this._draft, at, once, fresh: false }; this.setOff(false); })}
      </div>
      ${this.segment(t("wake.often"), [[true, t("day.once")], [false, t("day.evening")]], once, (next) => this.pickOff({ once: next }))}
      <button class="btn pri" @click=${() => { if (!on && this._draft.fresh) this.pickOff({}, true); this.shut(); }}>${t(!on && this._draft.fresh ? "off.set" : "sheet.done")}</button>
    </div>`;
  }
  private wakeSheet(s: Stay) {
    const t = this.t, on = s.wake.on, d = on ? s.wake : this._draft, at = d.at, c = course({ ...s.wake, at }, d.kind);
    const choice = (kind: Kind) => {
      const x = course({ ...s.wake, at }, kind);
      return html`<button class="r choice" role="radio" aria-checked=${d.kind === kind} @click=${(e: Event) => { buzz(e.currentTarget!); this.pickWake({ kind }); }}><span class="dot"></span><span class="t"><b>${t(kind === "bright" ? "wake.kind.bright" : "wake.kind.begin", short(at))}</b><small>${t(kind === "bright" ? "day.wake.bright" : "day.wake.begin", short(x.first), short(x.brightest))}</small></span></button>`;
    };
    return html`<div class="sheetbody">
      ${this.stepper(at, 5, t("wake.earlier"), t("wake.later"), (next) => this.pickWake({ at: next }))}
      <div class="chips mid">${WAKE_CHIPS.map((chip) => this.chip(short(chip), on && at === chip, () => this.pickWake({ at: chip }, true)))}</div>
      <div class="stack" role="radiogroup" aria-label=${t("wake.kind")}>${choice("bright")}${choice("begin")}</div>
      ${this.segment(t("wake.often"), [[true, t("day.once")], [false, t("day.daily")]], d.once, (next) => this.pickWake({ once: next }))}
      <p class="note">${t("wake.note", spoken(c.off, this.lang))}</p>
      <button class="btn pri" @click=${() => { if (!on && this._draft.fresh) this.pickWake({}, true); this.shut(); }}>${t(!on && this._draft.fresh ? "wake.set" : "sheet.done")}</button>
      ${on ? html`<button class="btn line" @click=${() => { this.setWake(false); this.shut(); }}>${t("wake.none")}</button>` : nothing}
    </div>`;
  }
  private helpSheet() {
    const t = this.t, sent = Date.now() - this.asked < HELP_AGAIN, wifi = this.wifi;
    const guest = this.stay && "home" in this.stay ? this.stay : null;
    return html`<div class="sheetbody">
      ${sent ? html`<div class="hint calm" role="status">${icon("check", 22)}<p><b>${t("help.sent")}</b><br>${t("help.sent.sub")}</p></div>`
        : html`<button class="btn pri" @click=${(e: Event) => { buzz(e.currentTarget!); this.help(); }}>${icon("hand", 20)}${t("help.ask")}</button>`}
      ${wifi?.password ? html`<section><h3 class="lab">${t("wifi.title")}</h3>${wifiCard(t, wifi, this._copied, () => (this._copied = true))}</section>` : nothing}
      ${guest && !guest.home ? html`<button class="btn" @click=${() => { this.shut(); this.dispatchEvent(new Event("home-screen", { bubbles: true, composed: true })); }}>${icon("plus", 20)}${t("help.home")}</button>` : nothing}
    </div>`;
  }
  private sheet(s: Stay) {
    const which = this._sheet;
    if (!which) return nothing;
    const t = this.t, title = which === "off" ? t("off.title") : which === "wake" ? t("wake.title") : this.named("help.title", this.me);
    return html`<tars-sheet .heading=${title} .label=${t("sheet.close")} @close=${this.close}>${which === "off" ? this.offSheet(s) : which === "wake" ? this.wakeSheet(s) : this.helpSheet()}</tars-sheet>`;
  }

  // ------------------------------------------------------------------ the page

  private lightCard(s: Stay) {
    const t = this.t, { on, level, scene, colour } = s.light;
    return html`<section class="light card" aria-label=${t("light.name")}>
      <button class="pic" tabindex="-1" aria-hidden="true" @click=${(e: Event) => { buzz(e.currentTarget!); this.switchLight(); }}>${roomPicture("main", { on, level, scene, colour })}</button>
      <div class="level">
        ${this.round("minus", t("light.dimmer"), () => this.dim(-1), !on)}
        <p class="num ${on ? "" : "isoff"}" role="status">${on ? html`<span aria-hidden="true">${level} %</span><span class="sr">${t("light.level", level)}</span>` : t("light.isoff")}</p>
        ${this.round("plus", t("light.brighter"), () => this.dim(1), !on)}
      </div>
      <button class="btn ${on ? "" : "pri"}" @click=${(e: Event) => { buzz(e.currentTarget!); this.switchLight(); }}>${icon("power", 20)}${t(on ? "light.off" : "light.on")}</button>
    </section>`;
  }
  private scenes(s: Stay) {
    const t = this.t;
    return html`<div class="scenes ${s.light.on ? "" : "dark"}" role="group" aria-label=${t("scene.name")}>${SCENES.map((name) => html`<button class="scene" aria-pressed=${s.light.on && s.light.scene === name} @click=${(e: Event) => { buzz(e.currentTarget!); this.scene(name); }}>
      <span class="small">${roomPicture(`s-${name}`, { on: true, level: SCENE_LEVEL[name], scene: name, colour: null }, "24 6 312 180")}</span><span class="name">${t(`scene.${name}`)}</span></button>`)}</div>`;
  }

  private day(s: Stay) {
    const t = this.t, lang = this.lang;
    const who = (by: string) => (by && by !== this.me ? t("day.by", by) : "");
    const row = (key: string, when: string | IconName, title: string, sub: (string | false)[], button?: [string, () => void]) => ({
      key,
      html: html`<li class="r row"><span class="when num">${/^\d/.test(when) ? when : icon(when as IconName, 24)}</span><span class="t"><b>${title}</b>${sub.filter(Boolean).map((line) => html`<small>${line}</small>`)}</span>
        ${button ? html`<button class="chip" aria-label="${button[0]}: ${title}" @click=${(e: Event) => { buzz(e.currentTarget!); button[1](); }}>${button[0]}</button>` : nothing}</li>`,
    });
    const rows: { key: string; html: TemplateResult }[] = [];
    rows.push(row("off", s.off.on ? short(s.off.at) : "night", t(s.off.on ? "day.off" : "day.stays"),
      s.off.on ? [t(s.off.once ? "day.once" : "day.evening"), who(s.off.by)] : [t("day.stays.sub"), who(s.off.by)],
      [t(s.off.on ? "day.change" : "day.set"), () => this.open("off")]));
    const w = s.wake, c = course(w, w.kind);
    rows.push(row("wake", w.on ? short(w.at) : "waking", t(w.on ? "day.wake" : "day.noalarm"),
      w.on ? [w.skip ? t("day.wake.skip") : t(w.kind === "bright" ? "day.wake.bright" : "day.wake.begin", spoken(c.first, lang), spoken(c.brightest, lang)), t(w.once ? "day.once" : "day.daily"), who(w.by)] : [t("day.noalarm.sub"), who(w.by)],
      [t(w.on ? "day.change" : "day.set"), () => this.open("wake")]));
    if (w.again) rows.push(row("again", short(w.again), t("day.again"), [t("day.again.sub")], [t("day.end"), () => this.waking("stop")]));
    const goes = s.waking_until ?? (w.on && !w.skip ? c.off : null);
    if (goes) rows.push(row("goes", short(goes), t("day.goes"), [t("day.goes.sub")]));
    if (s.rest === "on") rows.push(row("rest", "night", t("day.rest"), [t("day.rest.on")]));
    if (s.rest === "waits") rows.push(row("rest", "night", t("day.rest"), [t("day.rest.waits")], [t("day.rest.now"), () => this.restNow()]));
    return html`<section><h2 class="lab">${t("day.name")}</h2><ul class="stack">${repeat(rows, (r) => r.key, (r) => r.html)}</ul></section>`;
  }

  private rest(s: Stay) {
    const t = this.t;
    return html`${s.blind === undefined ? nothing : html`<section><h2 class="lab">${t("blind.name")}</h2>${this.segment(t("blind.name"), [["up", t("blind.up")], ["down", t("blind.down")]], s.blind, (to: "up" | "down") => this.blind(to))}</section>`}
      ${s.rooms.length ? html`<section><h2 class="lab">${t("rooms.name")}</h2><div class="stack">${s.rooms.map((r) => html`<button class="r ${r.on ? "on" : ""}" role="switch" aria-checked=${r.on} @click=${(e: Event) => { buzz(e.currentTarget!); this.lightIn(r.id, !r.on); }}>
        <span class="disc ${r.on ? "on" : ""}">${roomIcon(r.icon, 22)}</span><span class="t"><b>${r.name}</b></span><span class="sw"></span></button>`)}</div></section>` : nothing}
      <p class="note end">${t("note")}</p>`;
  }

  private dead() {
    const t = this.t;
    return html`<div class="card dead" role="alert">${switchPicture()}<p><b>${t("dead.title")}</b><span class="note">${t("dead.sub")}</span></p></div>`;
  }
  private backCard() {
    const t = this.t, say = (on: boolean) => { this._back = false; this.switchLight(on); };
    return html`<div class="card again" role="alert"><p><b>${t("back.title")}</b></p><div class="two"><button class="btn pri" @click=${() => say(true)}>${t("back.keep")}</button><button class="btn" @click=${() => say(false)}>${t("back.off")}</button></div></div>`;
  }

  private morning(s: Stay) {
    const t = this.t, until = s.waking_until ?? course(s.wake, s.wake.kind).off;
    return html`<main class="morning">
      <div class="sun" aria-hidden="true"></div>
      <div class="hello"><p class="time num">${short(clockOf(s.now))}</p><h1 class="h">${this.named("greet.morning", this.me)}</h1><p>${t("morning.off", spoken(until, this.lang))}</p></div>
      <div class="stack"><button class="btn up" @click=${(e: Event) => { buzz(e.currentTarget!); this.waking("up"); }}>${t("morning.up")}</button>
        <button class="btn more" @click=${(e: Event) => { buzz(e.currentTarget!); this.waking("later"); }}>${t("morning.later")}</button>
        <button class="quiet" @click=${() => (this._remote = true)}>${t("morning.remote")}</button></div>
    </main>`;
  }

  render() {
    if (!this.stay) return nothing;
    const s = this.now, t = this.t;
    if (s.waking && !this._remote) return html`${this.morning(s)}${this.notes()}`;
    const day = weekday(s.until, this.lang), last = lastDay(s), hello = named(this.lang)(`greet.${greeting(s.now, s.light.on)}`, this.me);
    const top = this.host ? (last ? t("top.last") : t("top.until", day)) : s.helped ? t("top.helped") : last ? t("top.room.last", s.room.name) : t("top.room", s.room.name, day);
    const open = this._sheet !== null;
    return html`<main class="${open ? "back" : ""} ${still() ? "" : "cascade"}" ?inert=${open}>
        <header><div class="line"><p class="note ${s.helped && !this.host ? "helped" : ""}">${top}</p>${this.host ? nothing : html`<button class="chip" @click=${() => this.open("help")}>${icon("help", 20)}${t("top.help")}</button>`}</div>${this.host ? nothing : keyed(hello, html`<h1 class="h greet">${hello}</h1>`)}</header>
        ${s.dead ? this.dead() : this._back ? this.backCard() : nothing}
        ${this.lightCard(s)}
        ${this.scenes(s)}
        ${this.day(s)}
        ${this.rest(s)}
      </main>${this.sheet(s)}${this.notes()}`;
  }
  /** At the top of the screen: what somebody else did, and that there is no connection. It covers no button for long. */
  private notes() {
    return html`<div class="notes" role="status">
      ${this.offline ? html`<p class="toast off">${icon("alert", 20)}${this.t("offline")}</p>` : nothing}
      ${this._toast ? html`<p class="toast">${icon(this.toastIcon, 20)}${this._toast}</p>` : nothing}
    </div>`;
  }

  static styles = [style, roomy, pictureStyles, switchStyles, wifiStyles, roomStyles];
}
if (!customElements.get("tars-guest-room")) customElements.define("tars-guest-room", TarsGuestRoom);
declare global { interface HTMLElementTagNameMap { "tars-guest-room": TarsGuestRoom } }
