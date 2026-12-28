// <tars-cameras>: which cameras film, what starts them, when, who may see it and how long it is kept, see docs/cameras.md.
// The question of the setup and the place of its own in the settings show the same.
import { LitElement, css, html, nothing, type TemplateResult } from "lit";
import { missing, nameOf, type Device, type Inventory, type Settings } from "../core/model";
import { Follow } from "../core/follow";
import type { Store } from "../core/store";
import { say, type Say } from "../core/texts";
import { icon, roomIcon, type IconName } from "../ui/icons";
import { bloom, haptic, motion } from "../ui/motion";
import { style } from "../ui/style";
import type { Actions } from "./page";

/** how often a still picture is fetched anew while it can be seen */
const PICTURE_EVERY = 10_000;
/** as many as the settings take */
const MOST = 50;
const MONTHS = [0, 1, 3, 6, 12] as const;
type Months = (typeof MONTHS)[number];

/** What can start a recording, and the watch over the house: one list, asked in both places. */
export function sensorChips(inv: Inventory, s: Settings, flip: (id: string) => void) {
  const rooms = new Map(s.rooms.map((r) => [r.id, r.name]));
  return html`<div class="chips">${inv.devices.filter((d) => ["motion", "presence", "contact"].includes(d.kind) && s.devices[d.id]?.room).map((d) => html`<button class="chip" aria-pressed=${s.options.guard.sensors.includes(d.id)} @click=${() => flip(d.id)}>${icon(d.kind as IconName, 16)}${d.kind === "contact" ? nameOf(s, d) : rooms.get(s.devices[d.id].room!)}</button>`)}</div>`;
}

export class TarsCameras extends LitElement {
  static properties = { store: { attribute: false }, act: { attribute: false }, _tick: { state: true }, _older: { state: true }, _tried: { state: true } };
  store!: Store;
  act!: Actions;
  /** counts up so that the pictures are fetched anew */
  private _tick = 0;
  /** a shorter time was chosen that would delete something: asked first */
  private _older?: { months: Months; count: number };
  private _tried: "" | "busy" | "done" | "failed" = "";
  private asked = 0;
  /** pictures that did not come, by their address */
  private broken = new Set<string>();
  private seen = true;
  private watcher?: IntersectionObserver;
  private timer?: ReturnType<typeof setInterval>;
  protected follow = new Follow(this, () => this.store, () => this.requestUpdate());

  connectedCallback() {
    super.connectedCallback();
    this.timer = setInterval(() => { if (this.seen && document.visibilityState === "visible") this._tick++; }, PICTURE_EVERY);
    if (typeof IntersectionObserver === "function") (this.watcher = new IntersectionObserver((entries) => (this.seen = entries.some((e) => e.isIntersecting)))).observe(this);
  }
  disconnectedCallback() { super.disconnectedCallback(); clearInterval(this.timer); this.watcher?.disconnect(); }

  private get s() { return this.store.s; }
  private get t(): Say { return say(this.s.language); }
  private get o() { return this.s.options.camera; }
  private cameras() { return this.store.inv.devices.filter((d) => d.kind === "camera" && !this.s.devices[d.id]?.hidden); }
  private told(text: string) { this.dispatchEvent(new CustomEvent("told", { detail: text })); }

  /** rooms where a chosen sensor is */
  private sensed() {
    const rooms = new Set(this.store.inv.devices.filter((d) => this.s.options.guard.sensors.includes(d.id)).map((d) => this.s.devices[d.id]?.room));
    return this.s.rooms.filter((r) => rooms.has(r.id));
  }
  /** the room a camera looks out for, when it is to film only in certain ones */
  private first(d: Device) {
    const sensed = this.sensed(), own = this.s.devices[d.id]?.room;
    return (sensed.find((r) => r.id === own) ?? sensed[0])?.id;
  }
  private film(d: Device, on: boolean, from: Element) {
    this.store.change((s) => {
      const list = s.options.camera.cameras;
      if (!on) s.options.camera.cameras = list.filter((c) => c.id !== d.id);
      else if (list.length < MOST) {
        // several cameras each look out for their own room, as far as a sensor is there
        const own = this.sensed().find((r) => r.id === s.devices[d.id]?.room)?.id;
        list.push({ id: d.id, rooms: list.length && own ? [own] : [] });
      }
    });
    if (on) bloom(from.querySelector(".sw"));
    haptic(this, "light");
  }
  private where(id: string, rooms: string[]) {
    this.store.change((s) => { const camera = s.options.camera.cameras.find((c) => c.id === id); if (camera) camera.rooms = rooms; });
  }

  private how(d: Device) {
    const c = d.camera, t = this.t;
    if (!c || c.how === "photos") return t("cameras.how.photos");
    if (c.saves) return t("cameras.how.saves");
    return c.how === "recorder" && c.by ? t("cameras.how.recorder", c.by) : t("cameras.how.video");
  }
  private picture(d: Device, name: string) {
    const entity = d.entities?.main, url = entity ? this.act.picture?.(entity) : undefined;
    // only an address of Home Assistant can be told that it is time for a new one
    const src = url?.startsWith("/") || url?.startsWith("http") ? `${url}${url.includes("?") ? "&" : "?"}t=${this._tick}` : url;
    const there = !!src && !this.broken.has(src);
    return html`<div class="view">${there ? html`<img src=${src!} alt=${this.t("cameras.picture", name)} @error=${() => { this.broken.add(src!); this.requestUpdate(); }}>` : html`<span class="blank">${icon("camera", 40)}<span class="sr">${this.t("cameras.picture", name)}</span></span>`}</div>`;
  }
  private card(d: Device) {
    const t = this.t, s = this.s, name = nameOf(s, d), chosen = this.o.cameras.find((c) => c.id === d.id), on = !!chosen;
    const room = s.rooms.find((r) => r.id === s.devices[d.id]?.room);
    return html`<article class="card cam" data-id=${d.id}>${this.picture(d, name)}
      <button class="r ${on ? "on" : ""}" role="switch" aria-checked=${on} ?disabled=${!on && this.o.cameras.length >= MOST} @click=${(e: Event) => this.film(d, !on, e.currentTarget as Element)}>
        <span class="t"><b>${name}</b><small>${room?.name ?? t("cameras.noroom")}</small><small>${this.how(d)}</small></span><span class="sw"></span></button>
      ${chosen ? this.moves(d, chosen.rooms) : nothing}</article>`;
  }
  private moves(d: Device, rooms: string[]) {
    const t = this.t, sensed = this.sensed(), first = this.first(d), certain = rooms.length > 0;
    // a room that was chosen stays in sight, also when its sensor is not part of the list any more
    const shown = this.s.rooms.filter((r) => sensed.includes(r) || rooms.includes(r.id));
    const flip = (id: string) => {
      if (!rooms.includes(id)) this.where(d.id, [...rooms, id]);
      else if (rooms.length > 1) this.where(d.id, rooms.filter((r) => r !== id));
      else this.told(t("cameras.certain.last")); // no room means anywhere: that is never chosen by taking something away
    };
    return html`<div class="moves"><span class="lab">${t("cameras.where")}</span>
      <div class="seg" role="radiogroup" aria-label=${t("cameras.where")}><button role="radio" aria-checked=${!certain} @click=${() => certain && this.where(d.id, [])}>${t("cameras.everywhere")}</button>
        <button role="radio" aria-checked=${certain} ?disabled=${!certain && !first} @click=${() => !certain && first && this.where(d.id, [first])}>${t("cameras.certain")}</button></div>
      ${certain ? html`<div class="chips">${shown.map((r) => html`<button class="chip" aria-pressed=${rooms.includes(r.id)} @click=${() => flip(r.id)}>${roomIcon(r.icon, 16)}${r.name}</button>`)}</div>` : !first ? html`<p class="note">${t("cameras.certain.none")}</p>` : nothing}</div>`;
  }

  private toggle(on: boolean, title: string, sub: string, i: IconName, flip: () => void) {
    return html`<button class="r ${on ? "on" : ""}" role="switch" aria-checked=${on} @click=${flip}><span class="disc">${icon(i)}</span><span class="t"><b>${title}</b><small>${sub}</small></span><span class="sw"></span></button>`;
  }
  private section(title: string, body: unknown, key: string) { return html`<section class=${key}><h2 class="lab">${title}</h2><div class="stack">${body}</div></section>`; }

  private start() {
    const t = this.t, inv = this.store.inv, any = inv.devices.some((d) => ["motion", "presence", "contact"].includes(d.kind) && this.s.devices[d.id]?.room);
    return this.section(t("cameras.start"), any ? html`<p class="note">${t("cameras.start.sub")}</p>${sensorChips(inv, this.s, (id) => this.store.change((s) => { const list = s.options.guard.sensors, i = list.indexOf(id); if (i < 0) list.push(id); else list.splice(i, 1); }))}` : html`<p class="note">${t("cameras.start.none")}</p>`, "start");
  }
  private when() {
    const t = this.t, s = this.s, o = this.o, watching = s.features.guard, people = this.store.inv.people, unsure = people.filter((p) => !p.tracked);
    // one person nobody can place is enough: TARS never films somebody who may be at home, so it would never begin
    const never = !unsure.length && people.length ? "" : unsure.length === people.length ? t("cameras.empty.nophone") : t(unsure.length === 1 ? "cameras.empty.unsure" : "cameras.empty.unsure.n", unsure.map((p) => p.name).join(", "));
    return this.section(t("cameras.when"), html`${this.toggle(o.watch, t("cameras.watch"), t(watching ? "cameras.watch.sub" : "cameras.watch.off"), "guard", () => this.store.change((x) => (x.options.camera.watch = !x.options.camera.watch)))}
      ${o.watch && !watching && !missing("guard", this.store.inv) ? html`<button class="btn small guard" @click=${() => this.store.change((x) => (x.features.guard = true))}>${icon("guard", 18)}${t("cameras.watch.on")}</button>` : nothing}
      ${this.toggle(o.empty, t("cameras.empty"), t("cameras.empty.sub"), "home", () => this.store.change((x) => (x.options.camera.empty = !x.options.camera.empty)))}
      ${o.empty ? html`<p class="hint ${never ? "" : "calm"}">${icon(never ? "alert" : "person")}<span>${never || t("cameras.empty.phoneless")}</span></p>` : nothing}`, "when");
  }
  private sound() {
    const t = this.t, on = this.o.sound;
    return html`<div class="stack sound">${this.toggle(on, t("cameras.sound"), t("cameras.sound.sub"), on ? "sound" : "mute", () => this.store.change((x) => (x.options.camera.sound = !x.options.camera.sound)))}
      ${on ? html`<p class="hint calm in" role="status">${icon("alert")}<span>${t("cameras.sound.hint")}</span></p>` : nothing}</div>`;
  }
  private who() {
    const t = this.t, people = this.store.inv.people, chosen = this.o.people;
    return this.section(t("cameras.who"), html`<p class="note">${t("cameras.who.admins")}</p>
      ${people.length ? html`<div class="chips">${people.map((p) => html`<button class="chip" aria-pressed=${chosen.includes(p.id)} @click=${() => this.store.change((s) => { const list = s.options.camera.people; s.options.camera.people = list.includes(p.id) ? list.filter((x) => x !== p.id) : [...list, p.id]; })}>${icon("person", 16)}${p.name}</button>`)}</div><p class="note">${t("cameras.who.sub")}</p>` : html`<p class="note">${t("cameras.who.none")}</p>`}`, "who");
  }

  /** A shorter time deletes: the person hears how much first. */
  private async keep(months: Months) {
    const now = this.o.months, asked = ++this.asked;
    this._older = undefined;
    if (months === now) return;
    if (months && (!now || months < now) && this.act.older) {
      let count: number;
      try { count = await this.act.older(months); } catch { if (asked === this.asked) this.told(this.t("cameras.older.failed")); return; }
      if (asked !== this.asked) return; // something else was chosen in the meantime
      if (count > 0) { this._older = { months, count }; return; }
    }
    this.store.change((s) => (s.options.camera.months = months));
  }
  private kept() {
    const t = this.t, months = this.o.months, ask = this._older;
    return this.section(t("cameras.keep"), html`<div class="seg months" role="radiogroup" aria-label=${t("cameras.keep")}>${MONTHS.map((m) => html`<button role="radio" aria-checked=${m === months} @click=${() => void this.keep(m)}>${m || t("cameras.keep.always")}</button>`)}</div>
      ${ask ? html`<div class="card ask" role="alertdialog" aria-label=${t("cameras.keep")}><p>${ask.count === 1 ? t("cameras.older.1") : t("cameras.older", ask.count)}</p><div class="two">
          <button class="btn small" @click=${() => (this._older = undefined)}>${t("cameras.older.no")}</button>
          <button class="btn small yes" @click=${() => { this._older = undefined; this.store.change((s) => (s.options.camera.months = ask.months)); }}>${t("cameras.older.yes")}</button></div></div>`
        : html`<p class="note">${!months ? t("cameras.keep.never") : months === 1 ? t("cameras.keep.sub.1") : t("cameras.keep.sub", months)}</p>`}`, "keep");
  }
  private async tries() {
    this._tried = "busy";
    try { await this.act.tryCameras!(); this._tried = "done"; haptic(this, "success"); } catch { this._tried = "failed"; haptic(this, "failure"); }
  }
  private trial(): TemplateResult | typeof nothing {
    // only a TARS that is running and knows these settings can film
    if (!this.act.tryCameras || !this.store.place.done || !this.s.features.camera || !this.o.cameras.length) return nothing;
    const t = this.t, state = this._tried;
    return html`<div class="stack trial"><button class="btn" ?disabled=${state === "busy"} @click=${() => void this.tries()}>${state === "busy" ? html`<i class="spin"></i>` : icon("camera")}${t("cameras.try")}</button>
      <p class="note" role="status">${t(state === "done" ? "cameras.try.done" : state === "failed" ? "cameras.try.failed" : "cameras.try.sub")}</p></div>`;
  }

  render() {
    if (!this.store) return nothing;
    const list = this.cameras();
    if (!list.length) return html`<p class="hint calm">${icon("camera")}<span>${this.t("cameras.none")}</span></p>`;
    return html`<div class="list cascade n${Math.min(list.length, 3)}">${list.map((d) => this.card(d))}</div>
      <div class="rest"><div class="col">${this.start()}${this.when()}${this.sound()}</div><div class="col">${this.who()}${this.kept()}${this.trial()}</div></div>`;
  }

  static styles = [style, motion, css`
    :host { display: grid; gap: 26px; container-type: inline-size; }
    .list, .rest, .col { display: grid; gap: 12px; } .rest { gap: 26px; align-items: start; } .col { gap: 26px; align-content: start; }
    .cam { padding: 0 0 8px; overflow: hidden; display: flex; flex-direction: column; gap: 8px; }
    .view { aspect-ratio: 16 / 9; background: var(--bg2); display: grid; } .view img { width: 100%; height: 100%; min-height: 0; object-fit: cover; grid-area: 1 / 1; animation: focus .5s var(--out); } .blank { place-self: center; color: var(--faint); }
    .cam > .r { width: auto; margin: 0 8px; padding-left: 12px; background: none; } .cam > .r:hover { background: var(--row); } .cam .t small + small { margin-top: 2px; }
    .moves { display: grid; gap: 10px; padding: 4px 12px 4px; animation: come .45s var(--out); } .moves .lab { margin: 0; } .seg button:disabled { opacity: .4; cursor: default; }
    .stack .note { padding: 0 2px; } .chips + .note { margin-top: 2px; }
    .guard { justify-self: start; min-height: 44px; }
    .hint.in { animation: come .45s var(--out); }
    .seg.months button { padding-inline: 2px; }
    .ask { display: grid; gap: 12px; background: var(--amber-bg); animation: come .45s var(--out); } .two { display: flex; flex-wrap: wrap; gap: 8px; } .two .btn { flex: 1 1 130px; min-height: 44px; border-radius: 22px; } .two .yes { background: var(--text); color: var(--ink); }
    @container (min-width: 600px) { .list { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      /* one camera alone lies down and takes the whole width */
      .list.n1 { grid-template-columns: minmax(0, 1fr); } .n1 .cam { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); grid-template-rows: auto 1fr; padding: 0; column-gap: 0; } .n1 .view { grid-row: 1 / span 2; align-self: stretch; aspect-ratio: auto; min-height: 220px; } .n1 .cam > .r { align-self: start; margin-top: 12px; } .n1 .moves { grid-column: 2; align-self: start; padding-bottom: 14px; } }
    @container (min-width: 720px) { .rest { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 28px; } }
    @container (min-width: 940px) { .list.n3 { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
  `];
}
if (!customElements.get("tars-cameras")) customElements.define("tars-cameras", TarsCameras);
declare global { interface HTMLElementTagNameMap { "tars-cameras": TarsCameras } }
