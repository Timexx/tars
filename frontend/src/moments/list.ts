// <tars-moments>: the page "Light moments" in the settings. All of them as pictures that play, a new one from an idea, and the
// editor for one.
import { LitElement, css, html, nothing, type PropertyValues } from "lit";
import { TEMPLATES, compose, type Template } from "../core/compose";
import { lightAt } from "../core/curve";
import { isLamp, type Goal, type Moment, type Room } from "../core/model";
import type { Store } from "../core/store";
import { say } from "../core/texts";
import { icon, roomIcon, type IconName } from "../ui/icons";
import { bloom, motion } from "../ui/motion";
import { style } from "../ui/style";
import "./editor";
import { MOMENT_ICONS, type Live } from "./editor";
import "./pic";

export class TarsMoments extends LitElement {
  static properties = { store: { attribute: false }, live: { attribute: false }, open: {}, _room: { state: true }, _now: { state: true } };
  store!: Store;
  live?: Live;
  /** the one that is being worked on, or "new". The page around it knows, for its way back. */
  open = "";
  private _room = "";
  private _now?: Record<string, Goal>;

  private get s() { return this.store.s; }
  private get t() { return say(this.s.language); }
  private get moments() { return this.s.options.choreo.moments; }
  private get rooms(): Room[] { return this.s.rooms.filter((r) => this.lamps(r.id).length); }
  private lamps(room: string) { return this.store.inv.devices.filter((d) => this.s.devices[d.id]?.room === room && !this.s.devices[d.id]?.hidden && isLamp(d, this.s)); }
  private get light() { const h = this.s.house; return lightAt(h.plan.work, h.skip.work, h.curve, h.plan.work.evening + 60) ?? h.curve.evening; }
  private go(id: string) { this.dispatchEvent(new CustomEvent("open", { detail: id })); }
  private told(text: string) { this.dispatchEvent(new CustomEvent("told", { detail: text })); }
  willUpdate(c: PropertyValues) {
    // the room with most lamps has most to gain
    if (c.has("open") && this.open === "new") this.pick(this.rooms.map((r) => ({ r, n: this.lamps(r.id).length })).sort((a, b) => b.n - a.n)[0]?.r.id ?? "");
  }
  private pick(room: string) {
    this._room = room; this._now = undefined;
    if (this.live && room) void this.live.look(this.lamps(room).map((d) => d.id)).then((look) => { if (this._room === room) this._now = look; }, () => {});
  }
  private add(m: Moment) {
    const taken = this.moments.filter((x) => x.room === m.room && x.name === m.name).length;
    if (taken) m.name = `${m.name} ${taken + 1}`;
    this.store.change((s) => s.options.choreo.moments.push(m), this.t("moment.added", m.name));
    this.go(m.id);
  }
  private drop(id: string) {
    const m = this.moments.find((x) => x.id === id);
    this.go("");
    if (m) this.store.change((s) => { s.options.choreo.moments = s.options.choreo.moments.filter((x) => x.id !== id); }, this.t("moment.removed", m.name));
  }
  private picture(m: Moment, loop = false) { return html`<tars-moment-pic small .inv=${this.store.inv} .s=${this.s} .moment=${m} .light=${this.light} .loop=${loop}></tars-moment-pic>`; }

  private card(m: Moment) {
    const t = this.t, sign = MOMENT_ICONS.includes(m.icon as IconName) ? (m.icon as IconName) : "moment";
    const peek = (e: Event) => { const p = (e.currentTarget as HTMLElement).querySelector("tars-moment-pic"); if (p && !p.playing) p.play(0); };
    return html`<div class="pic tap" data-k=${m.id} @pointerenter=${peek}><button class="open" aria-label=${m.name} @focus=${peek} @click=${() => this.go(m.id)}></button><span class="im">${this.picture(m)}</span><span class="tx"><span class="disc">${icon(sign)}</span><span class="t"><b>${m.name}</b><small>${this.s.rooms.find((r) => r.id === m.room)?.name ?? ""} · ${t(`moment.plays.${m.plays}`)}</small></span>
      ${this.live ? html`<button class="round" aria-label=${t("moment.play.name", m.name)} @click=${(e: Event) => { bloom(e.currentTarget as HTMLElement); peek({ currentTarget: (e.currentTarget as HTMLElement).closest(".pic") } as unknown as Event); void this.live!.play(m, true, 0).then((ok) => this.told(ok ? t("moment.played", m.name) : t("moment.failed"))); }}>${icon("play")}</button>` : nothing}</span></div>`;
  }
  private fresh() {
    const t = this.t, room = this._room, has = this.moments.some((m) => m.room === room && m.plays === "room"), ideas = TEMPLATES.filter((k) => k !== "now" || (this._now && Object.keys(this._now).length));
    const idea = (k: Template) => { const m = compose(k, this.store.inv, this.s, room, t, this._now), no = k === "arrive" && has; return html`<button class="pic tap" ?disabled=${no} @click=${() => this.add(m)}><span class="im">${this.picture(m, !no)}</span><span class="tx"><span class="t"><b>${t(`moment.kind.${k}`)}</b><small>${t(no ? "moment.kind.arrive.has" : `moment.kind.${k}.sub`)}</small></span></span></button>`; };
    return html`<div class="wrap cascade"><header><h1 class="h">${t("moment.new")}</h1><p class="lead">${t("moment.new.kind.sub")}</p></header>
      <section><h2 class="lab">${t("moment.new.room")}</h2><div class="chips" role="radiogroup">${this.rooms.map((r) => html`<button class="chip" role="radio" aria-checked=${r.id === room} @click=${() => this.pick(r.id)}>${roomIcon(r.icon, 18)}${r.name}</button>`)}</div></section>
      ${room ? html`<section><h2 class="lab">${t("moment.new.kind")}</h2><div class="pics">${ideas.map(idea)}</div></section>` : nothing}</div>`;
  }
  render() {
    const t = this.t, list = this.moments, open = list.find((m) => m.id === this.open);
    if (open) return html`<tars-moment .store=${this.store} .live=${this.live} .mid=${open.id} @remove=${() => this.drop(open.id)} @told=${(e: CustomEvent<string>) => this.told(e.detail)}></tars-moment>`;
    if (this.open === "new") return this.fresh();
    const sorted = this.s.rooms.flatMap((r) => list.filter((m) => m.room === r.id).sort((a, b) => +(b.plays === "room") - +(a.plays === "room")));
    return html`<div class="wrap cascade"><header><h1 class="h">${t("moment.title")}</h1><p class="lead">${this.rooms.length ? t("moment.lead") : t("moment.nolamps")}</p></header>
      ${this.rooms.length ? html`<div class="pics">${sorted.map((m) => this.card(m))}<button class="pic tap new" @click=${() => this.go("new")}><span class="round">${icon("plus")}</span><b>${t("moment.new")}</b>${sorted.length ? nothing : html`<small>${t("moment.none.sub")}</small>`}</button></div>` : nothing}</div>`;
  }
  static styles = [style, motion, css`
    :host { display: block; container-type: inline-size; } tars-moment { height: 100%; } .wrap, header { display: grid; gap: 22px; } header { gap: 12px; max-width: 46em; }
    .pics { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 270px), 1fr)); gap: 14px; } .pic { position: relative; display: grid; grid-template-rows: auto 1fr; border-radius: 24px; overflow: hidden; background: var(--card); box-shadow: var(--edge); text-align: left; transition: transform .5s var(--spring), background-color .24s; } .pic:disabled { opacity: .5; cursor: default; }
    /* whatever is left over in the last row shares its whole width */
    @container (min-width: 580px) { .pics { grid-template-columns: repeat(2, minmax(0, 1fr)); } .pic:last-child:nth-child(2n + 1) { grid-column: 1 / -1; } }
    @container (min-width: 860px) { .pics { grid-template-columns: repeat(6, minmax(0, 1fr)); } .pic, .pic:last-child:nth-child(n) { grid-column: span 2; } .pic:last-child:nth-child(3n + 2), .pic:nth-last-child(2):nth-child(3n + 1) { grid-column: span 3; } .pic:last-child:nth-child(3n + 1) { grid-column: 1 / -1; } }
    .im { display: block; } tars-moment-pic { height: 158px; } .tx { position: relative; display: flex; align-items: center; gap: 12px; padding: 13px 14px 14px; } .tx .t { flex: 1; line-height: 1.3; } .t b { display: block; font-weight: 500; font-size: 15.5px; overflow-wrap: anywhere; } .t small { display: block; margin-top: 2px; font-size: 13px; color: var(--dim); text-wrap: pretty; } .tx .round { position: relative; background: var(--row-hi); }
    .open { position: absolute; inset: 0; border-radius: inherit; } .open:focus-visible { outline-offset: -3px; } .tx { pointer-events: none; } .tx button { pointer-events: auto; } button.pic .tx { align-items: start; padding: 13px 16px 16px; }
    .new { grid-template-rows: none; place-content: center; justify-items: center; text-align: center; gap: 12px; min-height: 226px; padding: 20px; background: none; box-shadow: inset 0 0 0 1.5px rgba(242, 239, 233, .22); } .new b { font-weight: 500; font-size: 15.5px; } .new small { color: var(--dim); font-size: 13px; max-width: 24em; line-height: 1.4; } .new .round { width: 52px; height: 52px; }
    @media (hover: hover) and (pointer: fine) { .pic:not(:disabled):hover { background: var(--row); } .new:hover { background: rgba(255, 255, 255, .04); } }
  `];
}
if (!customElements.get("tars-moments")) customElements.define("tars-moments", TarsMoments);
declare global { interface HTMLElementTagNameMap { "tars-moment-pic": import("./pic").TarsMomentPic } }
