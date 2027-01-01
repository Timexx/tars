// The cameras on the home: what happened as long as nobody has ticked it off (<tars-report-card>), the live picture with
// what was seen last (<tars-camera-card>), and the words for a report, which the dialog uses as well (home/reports.ts).
import { LitElement, css, html, nothing } from "lit";
import { repeat } from "lit/directives/repeat.js";
import type { Camera, Cameras, Report, Take } from "../core/camera";
import { calendarOf, dated, dayOf, hm } from "../core/clock";
import type { HomeRoom } from "../core/home";
import { icon, type IconName } from "../ui/icons";
import "../ui/live";
import { Glide, Lasting, haptic, motion } from "../ui/motion";
import { style } from "../ui/style";
import type { Ctx } from "./ctx";

// ------------------------------------------------------------------ a report in words

export const kindIcon = (what: Report["what"]): IconName => (what === "door" ? "doorOpen" : what === "window" ? "open" : "motion");
/** "Hallway", "Front door opened" */
export const titleOf = (ctx: Ctx, r: Report) => (r.what === "motion" ? r.place : ctx.t("cam.opened", r.place));
/** "Movement: Hallway", as the message on the phone says it */
export const saidOf = (ctx: Ctx, r: Report) => ctx.t(r.what === "motion" ? "cam.motion" : "cam.opened", r.place);
/** "03:57", "03:57–04:02", for a door that is open "03:57, still open" */
export function spanOf(ctx: Ctx, r: Report) {
  const from = hm(r.at, ctx.lang);
  if (!r.until) return r.what === "motion" ? from : ctx.t("cam.still.open", from);
  const to = hm(r.until, ctx.lang);
  return to === from ? from : `${from}–${to}`;
}
/** "Today", "Yesterday", "Monday, 14 December" */
export function dayName(ctx: Ctx, at: string | number) {
  const day = dayOf(at), days = dayOf(ctx.now) - day;
  if (days === 0) return ctx.t("cam.today");
  if (days === 1) return ctx.t("cam.yesterday");
  return dated(at, ctx.lang, { weekday: "long", day: "numeric", month: "long", ...(calendarOf(day).year === calendarOf(dayOf(ctx.now)).year ? {} : { year: "numeric" }) });
}
/** When it was, as short as it can be said. */
export function whenOf(ctx: Ctx, r: Report) {
  const days = dayOf(ctx.now) - dayOf(r.at), span = spanOf(ctx, r);
  return days === 0 ? span : days === 1 ? ctx.t("cam.yesterday.at", span) : `${dated(r.at, ctx.lang, { weekday: "short", day: "numeric", month: "short" })}, ${span}`;
}
export const hasRecording = (take: Take) => take.state !== "deleted" && (!!take.video || take.photos.length > 0);
export const recorded = (r: Report) => r.takes.some(hasRecording);
/** What is worth saying about its recording, "" if it is there or on its way. */
export function lacks(ctx: Ctx, r: Report) {
  if (!r.takes.length) return "";
  if (r.takes.every((t) => t.state === "deleted")) return ctx.t("cam.rec.gone");
  return r.takes.every((t) => t.state === "missing" && !hasRecording(t)) ? ctx.t("cam.rec.none") : "";
}
/** The photo of a report, small, with a mark if there is a video. */
export function thumb(r: Report) {
  const take = r.takes.find((t) => hasRecording(t) && t.photos.length), video = r.takes.some((t) => hasRecording(t) && t.video);
  return html`<span class="thumb">${take ? html`<img src=${take.photos[0]} alt="" loading="lazy" decoding="async">` : icon(kindIcon(r.what), 20)}${video ? html`<i>${icon("play", 12)}</i>` : nothing}</span>`;
}
export const thumbStyle = css`
  .thumb { position: relative; flex: none; width: 72px; height: 44px; border-radius: 10px; overflow: hidden; background: var(--disc); display: grid; place-items: center; color: var(--dim); }
  .thumb img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; display: block; }
  .thumb i { position: absolute; right: 3px; bottom: 3px; width: 18px; height: 18px; border-radius: 50%; display: grid; place-items: center; background: rgba(0, 0, 0, .64); color: #fff; }
`;

/** Says why a command was refused. A few reasons have words of their own. */
export function refused(ctx: Ctx, error: unknown) {
  const code = (error as { code?: unknown } | undefined)?.code;
  ctx.told(ctx.t(code === "busy" || code === "full" || code === "guest" ? `cam.refused.${code}` : "cam.refused"));
}

/** Ticks off these reports, or all that are open, on every device, with a way back. */
export function tickOff(ctx: Ctx, ids?: string[]) {
  const failed = (error: unknown) => refused(ctx, error);
  return ctx.ask<{ ids: string[] }>({ type: "tars/camera/done", ...(ids ? { ids } : {}), on: true }).then((done) => {
    const changed = done?.ids ?? [];
    if (changed.length) ctx.told(ctx.t(changed.length === 1 ? "cam.ticked.1" : "cam.ticked.n", changed.length), () => ctx.ask({ type: "tars/camera/done", ids: changed, on: false }).catch(failed));
  }, failed);
}

/** The camera that says most right now: the one of the newest open report, else the first. */
export const cameraOfNews = (c: Cameras): Camera | undefined => c.cameras.find((x) => x.id === c.open[0]?.takes[0]?.camera) ?? c.cameras[0];
/** The newest of what is known that this camera has seen. */
export const lastOf = (c: Cameras, camera: string): Report | undefined => [...c.open, ...(c.last ? [c.last] : [])].filter((r) => r.takes.some((t) => t.camera === camera)).sort((a, b) => Date.parse(b.at) - Date.parse(a.at))[0];
/** Why it films, or that it does not, in one line. */
export const filmsWords = (ctx: Ctx, c: Cameras) =>
  ctx.t(c.films === "watch" ? "cam.films.watch" : c.films === "empty" ? "cam.films.empty" : ctx.home.guard?.state === "waiting" ? "watch.wait" : "cam.films.off");

// ------------------------------------------------------------------ what happened

/** So long a ticked off line stays before it fades, so that nothing vanishes under a finger. */
const STAY = 500, SHOWN = 3;

export class TarsReportCard extends LitElement {
  static properties = { ctx: { attribute: false }, paired: { type: Boolean, reflect: true } };
  ctx!: Ctx;
  /** the live picture is beside it */
  paired = false;
  private glide = new Glide(this);
  private stay = new Lasting<Report>(this, STAY);
  private rows: { item: Report; going: boolean }[] = [];

  willUpdate() {
    const open = this.ctx.cameras?.open ?? [], at = (x: { item: Report }) => Date.parse(x.item.at);
    const kept = this.stay.of(open.slice(0, SHOWN)).sort((a, b) => at(b) - at(a));
    // a new one moves up only once the ticked off one has left
    const before = new Set(this.rows.map((x) => x.item.id));
    this.rows = kept.filter((x, i) => before.has(x.item.id) || i < SHOWN);
    while (this.rows.length > SHOWN && this.rows.some((x) => !before.has(x.item.id))) this.rows.splice(this.rows.findLastIndex((x) => !before.has(x.item.id)), 1);
    this.toggleAttribute("shown", this.rows.length > 0);
    this.glide.expect(this.rows.map((x) => x.item.id));
  }
  private line(r: Report, going: boolean) {
    const { ctx } = this, t = ctx.t;
    return html`<div class="line ${going ? "going" : ""}" data-k=${r.id}>
      <button class="see" aria-label=${t("cam.open.report", saidOf(ctx, r), whenOf(ctx, r))} @click=${() => ctx.go(`camera/${r.id}`)}>${thumb(r)}<span class="t"><b>${titleOf(ctx, r)}</b><small class="num">${whenOf(ctx, r)}</small></span></button>
      <button class="tick" aria-label=${t("cam.tick.one", saidOf(ctx, r))} @click=${() => { haptic(this, "success"); void tickOff(ctx, [r.id]); }}>${icon("check", 18)}</button></div>`;
  }
  render() {
    const c = this.ctx.cameras, t = this.ctx.t;
    if (!c || !this.rows.length) return nothing;
    const n = Math.max(c.openCount, this.rows.filter((x) => !x.going).length), one = n === 1;
    return html`<section class="card" aria-label=${t("cam.card.title")}>
      <div class="head"><h2>${t("cam.card.title")}</h2><p class="num">${t(one ? "cam.card.sub.1" : "cam.card.sub.n", n)}</p></div>
      <div class="rows" style="--n:${this.rows.length}">${repeat(this.rows, (x) => x.item.id, (x) => this.line(x.item, x.going))}</div>
      <div class="foot"><button class="btn" @click=${() => this.ctx.go(one && c.open[0] ? `camera/${c.open[0].id}` : "camera")}>${t(one ? "cam.see" : "cam.see.all")}</button>
        <button class="btn" @click=${() => { haptic(this, "success"); void tickOff(this.ctx); }}>${icon(one ? "check" : "checkAll", 18)}${t(one ? "cam.tick" : "cam.tick.all")}</button></div></section>`;
  }
  static styles = [style, motion, thumbStyle, css`
    :host { display: flex; flex-direction: column; container-type: inline-size; } :host(:not([shown])) { display: none; }
    .card { flex: 1; display: flex; flex-direction: column; gap: 12px; padding: 16px; border-radius: 26px; }
    .head { min-height: 40px; display: grid; align-content: center; } h2 { font-size: 17px; font-weight: 500; letter-spacing: -.01em; line-height: 1.25; } .head p { font-size: 12.5px; color: var(--dim); line-height: 1.35; }
    .rows { flex: 1; display: grid; gap: 8px; grid-template-columns: minmax(0, 1fr); grid-auto-rows: minmax(60px, 1fr); }
    .line { display: flex; align-items: center; gap: 4px; max-height: 92px; height: 100%; padding-right: 6px; border-radius: 16px; background: var(--row); }
    .see { flex: 1; align-self: stretch; display: flex; align-items: center; gap: 12px; padding: 8px 4px 8px 8px; border-radius: inherit; transition: transform .5s var(--spring); } .see:active { transform: scale(.985); transition-duration: .12s; }
    .t { flex: 1; line-height: 1.3; } .t b { display: block; font-weight: 500; overflow-wrap: anywhere; hyphens: auto; -webkit-hyphenate-limit-after: 4; hyphenate-limit-chars: 8 4 4; } .t small { display: block; font-size: 12.5px; color: var(--dim); }
    .tick { flex: none; width: 44px; height: 44px; border-radius: 50%; display: grid; place-items: center; color: var(--dim); position: relative; transition: transform .5s var(--spring), background-color .24s var(--out), color .24s; }
    .tick::before { content: ""; position: absolute; inset: 4px; border-radius: 50%; box-shadow: inset 0 0 0 1.5px rgba(242, 239, 233, .3); }
    .tick:active { transform: scale(.9); background: var(--green-bg); color: var(--green); transition-duration: .12s; }
    .foot { display: flex; gap: 8px; } .foot .btn { flex: 1 1 0; min-height: 44px; padding: 0 12px; white-space: nowrap; background: rgba(255, 255, 255, .1); font-size: 14px; }
    /* alone and with room for it, the reports lie beside each other */
    @container (min-width: 620px) { :host(:not([paired])) .rows { grid-template-columns: repeat(var(--n), minmax(0, 1fr)); } :host(:not([paired])) .foot { justify-content: flex-end; } :host(:not([paired])) .foot .btn { flex: 0 1 220px; } }
    /* three of them need their width for the words */
    @container (min-width: 620px) and (max-width: 880px) { :host(:not([paired])) .rows:has(> :nth-child(3)) { .thumb { width: 48px; } .see { gap: 9px; } .line { gap: 0; padding-right: 4px; } } }
    @media (hover: hover) and (pointer: fine) { .see:hover { background: var(--row-hi); } .tick:hover { background: var(--green-bg); color: var(--green); } }
  `];
}
if (!customElements.get("tars-report-card")) customElements.define("tars-report-card", TarsReportCard);

// ------------------------------------------------------------------ the live picture

/** "home": on the overview · "grid": one of all, in Technology · "room": the tile in its room */
export type CardKind = "home" | "grid" | "room";

export class TarsCameraCard extends LitElement {
  static properties = { ctx: { attribute: false }, camera: {}, kind: { reflect: true }, paired: { type: Boolean, reflect: true }, _pick: { state: true } };
  ctx!: Ctx;
  /** its id. Without one, the card shows the camera of the newest report, and lets choose */
  camera?: string;
  kind: CardKind = "home";
  paired = false;
  private _pick = "";

  private pill(c: Camera) {
    const t = this.ctx.t, e = this.ctx.states[c.entity];
    if (c.resting) return html`<span class="pill">${t("cam.resting.short")}</span>`;
    if (!e || e.state === "unavailable") return html`<span class="pill amber">${t("cam.gone")}</span>`;
    // only one picture moves at a time: among several cards none may claim to
    return this.kind === "home" ? html`<span class="pill green dot">${t("cam.live")}</span>` : nothing;
  }
  private tile(c: Camera, named = false) {
    const { ctx } = this;
    return html`<button class="tile" aria-label=${ctx.t("cam.live.open", c.name)} @click=${() => ctx.look?.(c.id)}>
      <tars-live .camera=${c} .ent=${ctx.states[c.entity]} .ask=${ctx.ask} .listen=${ctx.listen} .t=${ctx.t} .lang=${ctx.lang}></tars-live>
      ${named ? html`<span class="name">${c.name}${icon("chevron", 16)}</span>` : nothing}</button>`;
  }
  private row(name: IconName, title: string, sub: string, open: string, tint = "") {
    return html`<button class="r" @click=${() => this.ctx.go(open)}><span class="disc ${tint}">${icon(name)}</span><span class="t"><b>${title}</b><small class="num">${sub}</small></span>${icon("chevron", 18)}</button>`;
  }
  private report(r: Report | undefined) {
    const { ctx } = this, t = ctx.t;
    return r ? this.row(kindIcon(r.what), saidOf(ctx, r), `${dayName(ctx, r.at)}, ${spanOf(ctx, r)}`, `camera/${r.id}`, r.done ? "" : "amber")
      : this.row("check", t("cam.quiet"), t("cam.quiet.sub"), "camera");
  }
  private doors(c: Cameras) {
    const open = c.doors.filter((d) => d.open);
    return open.length ? this.row("doorOpen", open.map((d) => d.name).join(", "), this.ctx.t("cam.door.open", hm(open.map((d) => d.since).sort()[0], this.ctx.lang)), "camera", "amber") : nothing;
  }
  render() {
    const { ctx } = this, c = ctx.cameras, t = ctx.t;
    if (!c) return nothing;
    const cam = c.cameras.find((x) => x.id === (this.camera ?? this._pick)) ?? (this.camera ? undefined : cameraOfNews(c));
    if (!cam) return nothing;
    if (this.kind === "room") return this.tile(cam, true);
    const home = this.kind === "home", doubled = home && c.openCount > 0, open = c.doors.some((d) => d.open);
    return html`<section class="card ${home ? "home" : ""}"><div class="info">
      <div class="head"><div><h2>${cam.name}</h2>${home && !ctx.home.guard ? html`<p>${filmsWords(ctx, c)}</p>` : nothing}</div>${this.pill(cam)}</div>
      ${home && !this.camera && c.cameras.length > 1 ? html`<div class="chips" role="radiogroup" aria-label=${t("cam.choose.camera")}>${c.cameras.map((x) => html`<button class="chip" role="radio" aria-checked=${x.id === cam.id} @click=${() => (this._pick = x.id)}>${x.name}</button>`)}</div>` : nothing}
      ${doubled && !open ? nothing : html`<div class="more">${doubled ? nothing : this.report(home ? (c.last ?? undefined) : lastOf(c, cam.id))}${home ? this.doors(c) : nothing}</div>`}</div>
      ${this.tile(cam)}</section>`;
  }
  static styles = [style, motion, css`
    :host { display: flex; flex-direction: column; container-type: inline-size; }
    .card { flex: 1; display: flex; flex-direction: column; gap: 12px; padding: 16px; border-radius: 26px; }
    .info { display: contents; }
    .head { order: 1; display: flex; align-items: center; justify-content: space-between; gap: 12px; min-height: 40px; } .head h2 { font-size: 17px; font-weight: 500; letter-spacing: -.01em; line-height: 1.25; overflow-wrap: anywhere; } .head p { font-size: 12.5px; color: var(--dim); line-height: 1.35; }
    .pill.dot { display: inline-flex; align-items: center; gap: 6px; } .pill.dot::before { content: ""; width: 7px; height: 7px; border-radius: 50%; background: currentColor; }
    .chips { order: 2; display: flex; flex-wrap: wrap; gap: 6px; } .chips .chip { min-height: 44px; border-radius: 22px; }
    .tile { order: 3; flex: 1 0 auto; position: relative; display: block; width: 100%; aspect-ratio: 16 / 9; border-radius: 16px; overflow: hidden; transition: transform .5s var(--spring); } .tile:active { transform: scale(.99); transition-duration: .12s; }
    .tile tars-live { position: absolute; inset: 0; aspect-ratio: auto; pointer-events: none; }
    .more { order: 4; display: grid; gap: 8px; }
    :host([kind="room"]) .tile { border-radius: 22px; box-shadow: var(--edge); flex: 1 0 auto; }
    .name { position: absolute; left: 10px; bottom: 10px; max-width: calc(100% - 20px); display: flex; align-items: center; gap: 4px; min-height: 30px; padding: 4px 8px 4px 14px; border-radius: 15px; background: rgba(0, 0, 0, .62); color: #fff; font-size: 13.5px; line-height: 1.2; }
    /* with room for it the card lies flat: the picture on the left, what it saw beside it */
    @container (min-width: 600px) {
      :host(:not([paired], [kind="room"])) .card { display: grid; grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr); gap: 16px; align-items: start; }
      :host(:not([paired], [kind="room"])) .info { display: flex; flex-direction: column; gap: 12px; grid-column: 2; grid-row: 1; min-width: 0; }
      :host(:not([paired], [kind="room"])) .tile { grid-column: 1; grid-row: 1; }
    }
  `];
}
if (!customElements.get("tars-camera-card")) customElements.define("tars-camera-card", TarsCameraCard);
declare global { interface HTMLElementTagNameMap { "tars-report-card": TarsReportCard; "tars-camera-card": TarsCameraCard } }

// ------------------------------------------------------------------ where they appear

export const reportsCard = (ctx: Ctx, paired = false) => (ctx.cameras ? html`<tars-report-card .ctx=${ctx} ?paired=${paired}></tars-report-card>` : nothing);
export const cameraCard = (ctx: Ctx, kind: CardKind, camera?: string, paired = false) => html`<tars-camera-card .ctx=${ctx} kind=${kind} .camera=${camera} ?paired=${paired}></tars-camera-card>`;

/** The overview: what is not ticked off, and beside it the live picture while TARS is away and watching or waiting. */
export function cameraPair(ctx: Ctx) {
  const c = ctx.cameras;
  if (!c) return nothing;
  const live = !!ctx.home.away && (!!ctx.home.guard || !!c.films) && c.cameras.length > 0, both = live && c.openCount > 0;
  return html`<div class="pair">${reportsCard(ctx, both)}${live ? cameraCard(ctx, "home", undefined, both) : nothing}</div>`;
}
export const pairStyle = css`
  .pair { display: grid; gap: 12px; grid-template-columns: minmax(0, 1fr); } .pair:not(:has(> [shown], > tars-camera-card)) { display: none; }
  @container (min-width: 640px) { .pair:has(> [shown]):has(> tars-camera-card) { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
`;

export const sectionStyle = css`
  .camhead { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 4px; } .camhead .lab { margin: 0; }
  .allreports { display: flex; align-items: center; gap: 2px; min-height: 44px; margin-right: -4px; font-size: 13.5px; color: var(--dim); white-space: nowrap; }
  @media (hover: hover) and (pointer: fine) { .allreports:hover { color: var(--text); } }
`;
/** Technology: every camera, live, with what it saw last. */
export function camerasSection(ctx: Ctx) {
  const c = ctx.cameras;
  if (!c || (!c.cameras.length && !c.total)) return nothing;
  return html`<section><div class="camhead"><h2 class="lab">${ctx.t("cam.title")}</h2><button class="allreports" @click=${() => ctx.go("camera")}>${ctx.t("cam.section.all")}${icon("chevron", 16)}</button></div>
    ${c.problem ? html`<p class="hint">${icon("alert", 18)}<span>${ctx.t(`cam.problem.${c.problem}`)}</span></p>` : nothing}
    <div class="grid">${repeat(c.cameras, (x) => x.id, (x) => cameraCard(ctx, "grid", x.id))}</div></section>`;
}
/** In a room: what its cameras see right now. */
export function roomCameras(ctx: Ctx, room: HomeRoom) {
  const mine = ctx.cameras?.cameras.filter((x) => x.room === room.id) ?? [];
  return mine.length ? html`<section><h2 class="lab">${ctx.t("cam.title")}</h2><div class="grid">${repeat(mine, (x) => x.id, (x) => cameraCard(ctx, "room", x.id))}</div></section>` : nothing;
}
