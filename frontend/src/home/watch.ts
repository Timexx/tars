// What TARS does while nobody is there or everybody sleeps: <tars-watch>, one calm card while away, and the waking light.
import { LitElement, css, html, nothing } from "lit";
import { keyed } from "lit/directives/keyed.js";
import { repeat } from "lit/directives/repeat.js";
import { roomNamed, type HomeSight } from "../core/home";
import { icon } from "../ui/icons";
import { Glide, motion } from "../ui/motion";
import { style } from "../ui/style";
import type { Ctx } from "./ctx";
import { dated, dayOf, hm } from "../core/clock";
import { clock, wakeSpan } from "../core/model";

const SHOWN = 4;
/** The waking light is worth a place on the overview from the evening until it is over. */
const NEAR = 14 * 3600_000;

/** "at 06:30", "tomorrow at 06:30", "on Monday at 06:30" */
export function whenAt(ctx: Ctx, iso: string): string {
  const { t, lang, now } = ctx, at = new Date(iso), days = dayOf(at) - dayOf(now);
  return days <= 0 ? t("at.today", hm(at, lang)) : days === 1 ? t("at.tomorrow", hm(at, lang)) : t("at.day", dated(at, lang, { weekday: "long" }), hm(at, lang));
}
export const wakeIsNear = (ctx: Ctx) => !!ctx.home.wake && (ctx.home.wake.now || Date.parse(ctx.home.wake.at) - ctx.now.getTime() < NEAR);

const dateOf = (iso: string) => new Date(dayOf(iso) * 86400_000).toISOString().slice(0, 10);

/** The next waking light, and the way to sleep in for once. `here`: on the page of its own room, where the name says nothing new. */
export function wakeRow(ctx: Ctx, here = false) {
  const { t, home, lang } = ctx, w = home.wake;
  if (!w) return nothing;
  const room = roomNamed(home, w.room), at = whenAt(ctx, w.at), span = wakeSpan(0, w.before), moment = (minute: number) => hm(new Date(Date.parse(w.at) + minute * 60_000), lang), cut = (text: string) => { const x = here ? text.replace(`${room}, `, "") : text; return x.charAt(0).toLocaleUpperCase(lang) + x.slice(1); };
  // the day it speaks of, what is usual then, and what it was before somebody left it out
  const day = w.days.find((d) => d.date === dateOf(w.at)), ask = (to: number | null | "usual") => ctx.ask({ type: "tars/home/wake", date: day?.date, at: to }), was = day && (day.at === day.usual ? "usual" : day.at);
  const set = (skip: boolean) => (day ? ask(skip ? null : "usual") : Promise.reject(new Error())).then(() => ctx.told(t(skip ? "wake.done.skip" : "wake.done.on", at), () => ask(was!)), () => ctx.told(t("home.failed")));
  if (w.now && !w.skip) return html`<div class="r wakes now"><span class="disc on">${icon("early")}</span><span class="t"><b>${t("wake.now")}</b><small class="num">${cut(t("wake.now.sub", room, moment(span.full)))}</small></span><button class="btn small" @click=${() => void set(true)}>${t("wake.now.stop")}</button></div>`;
  const once = day && !w.skip && day.at !== day.usual, sub = w.skip ? t("wake.skip.sub", at) : once ? (day.usual === null ? t("wake.only.none") : t("wake.only", clock(day.usual))) : cut(w.before ? t("wake.on.sub", room, moment(span.begins)) : t("wake.now.sub", room, moment(span.full)));
  const title = t(w.skip ? "wake.skip" : "wake.on", at);
  return html`<div class="r wakes ${w.skip ? "" : "on"}"><button class="open" @click=${() => ctx.today("wake")}><span class="disc ${w.skip ? "" : "on"}">${icon(w.skip ? "sleep" : "waking")}</span>
    <span class="t">${keyed(title, html`<b class="swap">${title}</b>`)}<small class="num">${sub}</small></span></button><button class="swb" role="switch" aria-checked=${!w.skip} aria-label=${t("wake.mode.on")} @click=${() => void set(!w.skip)}><i class="sw"></i></button></div>`;
}
export const wakeStyle = css`
  .wakes { background: var(--card); box-shadow: var(--edge); border-radius: 22px; min-height: 68px; padding-right: 8px; } .wakes .open { flex: 1; display: flex; align-items: center; gap: 12px; align-self: stretch; } .wakes .swb { display: grid; place-items: center; width: 60px; height: 52px; border-radius: 18px; flex: none; } .wakes .swb .sw { display: block; } .wakes.now { padding-right: 12px; } .wakes .swap { display: inline-block; animation: focus .45s var(--out); }
  /* the light of the morning comes from below */
  .wakes.now { position: relative; overflow: hidden; isolation: isolate; } .wakes.now::before { content: ""; position: absolute; z-index: -1; inset: 0; background: radial-gradient(120% 160% at 50% 130%, rgba(255, 138, 64, .5), rgba(255, 165, 85, .16) 55%, transparent 80%); animation: dawning 7s ease-in-out infinite alternate; } @keyframes dawning { from { opacity: .45; } to { opacity: 1; } }
`;

export class TarsWatch extends LitElement {
  static properties = { ctx: { attribute: false }, _all: { state: true } };
  ctx!: Ctx;
  private _all = false;
  private glide = new Glide(this);

  willUpdate() {
    // an empty card would leave a gap on the page
    this.toggleAttribute("shown", !!this.ctx.home.away && !!(this.ctx.home.guard || this.ctx.home.away.simulation));
    this.glide.expect((this.ctx.home.guard?.seen ?? []).map((s) => s.id));
  }
  private place(s: HomeSight) { const room = roomNamed(this.ctx.home, s.room), contact = this.ctx.home.devices.find((d) => d.id === s.device)?.kind === "contact"; return contact || !room ? s.name : room; }
  private do(what: "good" | "empty") {
    const { ask, told, t } = this.ctx;
    ask({ type: "tars/home/guard", do: what }).then(() => { this._all = false; told(t(what === "good" ? "watch.good.done" : "watch.empty.done")); }, () => told(t("home.failed")));
  }
  private lived() {
    const { t, home, lang } = this.ctx, s = home.away!.simulation;
    return s ? html`<p class="lived">${icon("bulb", 18)}<span><b>${t("watch.lived")}</b><small class="num">${t("watch.lived.sub", hm(s.from, lang), hm(s.until, lang))}</small></span></p>` : nothing;
  }
  render() {
    // where there are cameras, what moved stands in the card of their reports, with pictures
    const { t, home, lang } = this.ctx, g = home.guard, told = !!this.ctx.cameras, seen = g?.seen ?? [], listed = told ? [] : seen, shown = this._all ? listed : listed.slice(0, SHOWN), state = !g ? "lived" : listed.length ? "seen" : g.state;
    if (!home.away || (!g && !home.away.simulation)) return nothing;
    const title = !g ? t("watch.lived") : listed.length ? t("watch.seen") : t(g.state === "watching" ? "watch.on" : "watch.wait"), s = home.away.simulation;
    const sub = !g ? t("watch.lived.sub", hm(s!.from, lang), hm(s!.until, lang)) : listed.length ? t("watch.seen.sub", this.place(seen[0]), hm(seen[0].at, lang)) : g.state === "watching" ? t(told && seen.length ? "cam.since" : "watch.on.sub", hm(g.since, lang)) : t("watch.wait.sub");
    return html`<section class="card ${state}"><div class="say"><span class="eye"><i></i><i></i><span class="disc">${icon(g ? "guard" : "bulb", 24)}</span></span><div>${keyed(title, html`<h2 class="swap">${title}</h2>`)}<p class="num">${keyed(sub, html`<span class="swap">${sub}</span>`)}</p></div></div>
      ${listed.length ? html`<div class="seen"><h3 class="lab">${t("watch.list")}</h3><ol>${repeat(shown, (x) => x.id, (x, i) => html`<li data-k=${x.id} class=${i ? "" : "new"}><time class="num">${hm(x.at, lang)}</time><i></i><span><b>${this.place(x)}</b>${this.place(x) === x.name ? nothing : html`<small>${x.name}</small>`}</span></li>`)}</ol>
        ${listed.length > shown.length ? html`<button class="chip more" @click=${() => (this._all = true)}>${t("watch.more", listed.length)}</button>` : nothing}</div>` : nothing}
      ${g ? this.lived() : nothing}
      ${seen.length ? html`<div class="acts"><button class="btn" @click=${() => this.do("good")}>${icon("check", 18)}${t("watch.good")}</button>${told ? nothing : html`<button class="btn" @click=${() => this.do("empty")}>${t("watch.empty")}</button>`}</div>` : nothing}</section>`;
  }
  static styles = [style, motion, css`
    :host { display: block; container-type: inline-size; } .swap { display: inline-block; animation: focus .5s var(--out); }
    .card { display: grid; gap: 18px; padding: 20px; border-radius: 26px; transition: background-color .9s; } .card.seen { background: var(--amber-bg); }
    .say { display: flex; align-items: center; gap: 18px; } h2 { font-size: 20px; font-weight: 450; letter-spacing: -.02em; line-height: 1.2; } .say p { color: var(--dim); margin-top: 3px; line-height: 1.35; }
    /* it breathes while it watches: slowly, so that it calms */
    .eye { position: relative; display: grid; place-items: center; width: 54px; height: 54px; flex: none; } .eye .disc { width: 52px; height: 52px; background: rgba(127, 214, 164, .14); color: var(--green); transition: background-color .9s, color .9s; } .eye > i { position: absolute; inset: 4px; border-radius: 50%; border: 1.5px solid var(--green); opacity: 0; } .watching .eye > i { animation: watch 5.6s cubic-bezier(.2, .6, .3, 1) infinite; } .watching .eye > i + i { animation-delay: 1.1s; } @keyframes watch { 0% { transform: scale(.92); opacity: 0; } 12% { opacity: .5; } 55%, 100% { transform: scale(1.7); opacity: 0; } }
    .waiting .eye .disc { background: rgba(255, 255, 255, .08); color: var(--dim); } .lived .eye .disc { background: var(--warm-bg); color: var(--warm); } .seen .eye .disc { background: var(--amber-bg); color: var(--amber); }
    .seen > .lab { margin-bottom: 10px; } ol { display: grid; } li { position: relative; display: grid; grid-template-columns: 50px 14px 1fr; gap: 12px; align-items: baseline; padding: 7px 0; } time { color: var(--dim); } li > i { position: relative; width: 9px; height: 9px; border-radius: 50%; background: rgba(255, 255, 255, .34); justify-self: center; align-self: start; margin-top: 7px; } li:not(:last-child) > i::after { content: ""; position: absolute; left: 4px; top: 13px; width: 1px; height: calc(100% + 20px); background: var(--line); } li.new > i { background: var(--amber); animation: seen 2.4s ease-out infinite; } @keyframes seen { from { box-shadow: 0 0 0 0 rgba(255, 196, 92, .55); } 70%, to { box-shadow: 0 0 0 11px rgba(255, 196, 92, 0); } }
    li b { font-weight: 500; } li small { display: block; font-size: 12.5px; color: var(--dim); } .more { margin-top: 8px; }
    .lived { display: flex; align-items: center; gap: 12px; } p.lived { padding-top: 16px; border-top: 1px solid var(--line); } p.lived svg { color: var(--warm); flex: none; } p.lived b { display: block; font-weight: 500; } p.lived small { font-size: 12.5px; color: var(--dim); }
    .acts { display: flex; gap: 8px; } .acts .btn { flex: 1 1 auto; padding: 0 12px; min-height: 44px; white-space: nowrap; background: rgba(255, 255, 255, .1); }
    @container (min-width: 700px) { .card { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); column-gap: 32px; padding: 24px 26px; align-items: center; } .seen .say { align-self: start; } div.seen { grid-column: 2; grid-row: 1 / 4; align-self: start; } p.lived { border: 0; padding: 0; } .waiting p.lived, .watching p.lived { justify-self: end; } .card.seen .lived, .card.seen .acts { grid-column: 1; } .acts { max-width: 420px; } }
  `];
}
if (!customElements.get("tars-watch")) customElements.define("tars-watch", TarsWatch);
declare global { interface HTMLElementTagNameMap { "tars-watch": TarsWatch } }
