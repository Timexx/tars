// <tars-extras>: the page "Extras" in the settings. What is there, what was found, one to set up, and how to build one.
import { LitElement, css, html, nothing, type PropertyValues } from "lit";
import { clock, type Lang, type Settings } from "../core/model";
import { SPOTS, type ExtraField, type FoundExtra, type Spot } from "../core/extras";
import { say, type Key } from "../core/texts";
import { zip } from "../core/zip";
import { mdi } from "../extras/kit";
import type { Ctx } from "../home/ctx";
import "../home/extras";
import { icon, roomIcon, type IconName } from "../ui/icons";
import { motion } from "../ui/motion";
import { style } from "../ui/style";
import "./extra-log";
import "./order";
import about from "../../../docs/examples/my_extra/extra.yaml?raw";
import main from "../../../docs/examples/my_extra/main.js?raw";

export const GUIDE = "https://github.com/Timexx/tars/blob/main/docs/extras.md";
export interface Named { id: string; name: string; now?: string }
/** What the page can ask for. Every answer is how all of them are afterwards. */
export interface ExtraActions {
  list(): Promise<FoundExtra[]>;
  turn(extra: string, on: boolean): Promise<FoundExtra[]>;
  set(extra: string, key: string, value: unknown): Promise<FoundExtra[]>;
  place(extra: string, place: Spot, shown: boolean): Promise<FoundExtra[]>;
  sort(place: Spot, order: string[]): Promise<FoundExtra[]>;
  /** what Home Assistant has, for a field */
  entities(field: ExtraField): Named[];
  /** everything that is needed to show an extra as it will look. `changed` is called when there is something new. */
  watch(changed: () => void): { ctx(): Ctx | undefined; stop(): void };
}
const SHOWN = 24;
type Line = { sign: IconName; text: string; now?: string };

export class TarsExtras extends LitElement {
  static properties = { s: { attribute: false }, act: { attribute: false }, open: {}, _all: { state: true }, _problem: { state: true }, _told: { state: true }, _pick: { state: true }, _find: { state: true } };
  s!: Settings;
  act!: ExtraActions;
  /** the one that is being looked at, or "build". The page around it knows, for its way back. */
  open = "";
  private _all?: FoundExtra[];
  private _problem = false;
  private _told?: { text: string; back?: () => unknown };
  private _pick = "";
  private _find = "";
  private timer = 0;
  private later = 0;
  private view?: ReturnType<ExtraActions["watch"]>;
  private get tongue(): Lang { return this.s.language; }
  private get t() { return say(this.tongue); }
  private one(id: string) { return this._all?.find((e) => e.id === id); }

  connectedCallback() { super.connectedCallback(); void this.updateComplete.then(() => { if (!this.isConnected) return; this.view ??= this.act.watch(() => this.requestUpdate()); void this.take(this.act.list(), true); }); }
  disconnectedCallback() { super.disconnectedCallback(); clearTimeout(this.timer); clearTimeout(this.later); this.view?.stop(); this.view = undefined; }
  willUpdate(c: PropertyValues) { if (c.has("open")) { this._pick = ""; this._find = ""; } }
  private go(id: string) { this.dispatchEvent(new CustomEvent("open", { detail: id })); }
  private tell(text: string, back?: () => unknown) { clearTimeout(this.timer); this._told = { text, back }; this.timer = window.setTimeout(() => (this._told = undefined), 6000); }
  /** An answer is how all of them are now. */
  private async take(asked: Promise<FoundExtra[]>, first = false): Promise<boolean> {
    try { this._all = await asked; this._problem = false; return true; } catch { if (first) this._problem = true; else this.tell(this.t("extras.failed")); return false; }
  }
  private async turn(e: FoundExtra, on: boolean) {
    if (await this.take(this.act.turn(e.id, on))) this.tell(this.t(on ? "extras.on" : "extras.off", e.name), () => this.take(this.act.turn(e.id, !on)));
  }
  /** Shown at once, and saved as soon as the finger rests. */
  private set(e: FoundExtra, f: ExtraField, value: unknown, wait = 0) {
    this._all = this._all?.map((x) => (x.id === e.id ? { ...x, values: { ...x.values, [f.key]: value } } : x));
    clearTimeout(this.later);
    this.later = window.setTimeout(() => void this.take(this.act.set(e.id, f.key, value)).then((ok) => { if (!ok) void this.take(this.act.list()); }), wait);
  }
  private order(spot: Spot): string[] { const ctx = this.view?.ctx(); return ctx?.extras ? ctx.extras.sequence(spot) : []; }
  private sorted = (spot: Spot) => async (e: CustomEvent<string[]>) => {
    const was = this.order(spot);
    if (await this.take(this.act.sort(spot, e.detail))) this.tell(this.t("extras.order.told"), () => this.take(this.act.sort(spot, was)));
  };
  private sorting(spot: Spot, current = "") { return html`<tars-order .place=${spot} .current=${current} .lang=${this.tongue} .order=${this.order(spot)} .names=${Object.fromEntries((this._all ?? []).map((e) => [e.id, e]))} @sorted=${this.sorted(spot)}></tars-order>`; }

  // ------------------------------------------------------------------ all of them

  private bad(e: FoundExtra) { return !!e.problem || !!this.view?.ctx()?.extras?.error(e.id); }
  /** In the settings an extra only shows itself, it can't be used. Without a place, or while it is off, there is its sign. */
  private show(e: FoundExtra) {
    const ctx = this.view?.ctx(), one = ctx?.extras?.one(e.id), spot = one && SPOTS.find((p) => one.places[p]);
    if (e.picture) return html`<img class="photo" src=${e.picture} alt="">`;
    return ctx && one?.main && spot ? html`<div class="live ${one.places[spot] === "wide" ? "broad" : "narrow2"}" inert aria-hidden="true"><tars-extra .ctx=${ctx} .extra=${e.id} place=${spot}></tars-extra></div>` : html`<span class="sign">${mdi(e.icon, 44)}</span>`;
  }
  private where(e: FoundExtra) { const t = this.t, at = SPOTS.filter((p) => e.places?.[p]).map((p) => t(`extras.place.${p}`)); if (e.dialog) at.push(t("extras.place.dialog")); return at.join(", ") || (e.gives?.length ? this.gives(e)[0]?.text : "") || t("extras.state.nowhere"); }
  private about(e: FoundExtra) { const t = this.t; return this.bad(e) ? t("extras.state.bad") : !e.on ? t("extras.state.off") : e.missing?.length ? t("extras.state.missing") : this.where(e); }
  private list() {
    const t = this.t, all = this._all ?? [], fresh = all.filter((e) => e.new && !e.on && !e.problem), rest = all.filter((e) => !fresh.includes(e));
    return html`<div class="wrap cascade"><header><h1 class="h">${t("extras.title")}</h1><p class="lead">${t("extras.lead")}</p></header>
      ${this._problem ? html`<p class="hint">${icon("alert")}<span>${t("extras.failed")}</span></p>` : !this._all ? html`<p class="note" role="status">${t("extras.wait")}</p>` : nothing}
      ${fresh.map((e) => html`<button class="r waits" @click=${() => this.go(e.id)}><span class="disc on">${mdi(e.icon)}</span><span class="t"><b>${t("extras.found", e.name)}</b><small>${e.about ? `${e.about}. ` : ""}${t("extras.found.sub")}</small></span>${icon("chevron", 18)}</button>`)}
      <div class="cards">${rest.map((e) => html`<article class="ex ${e.on ? "" : "off"}"><button class="open" aria-label=${`${e.name}: ${t("extras.settings")}`} @click=${() => this.go(e.id)}></button><div class="im">${this.show(e)}</div>
        <div class="tx"><span class="disc ${this.bad(e) ? "bad" : ""}">${mdi(e.icon)}</span><span class="t"><b>${e.name}</b><small>${this.about(e)}</small></span><button class="swb" role="switch" aria-checked=${e.on} aria-label=${e.name} ?disabled=${!!e.problem && !e.on} @click=${() => void this.turn(e, !e.on)}><i class="sw"></i></button></div></article>`)}
        <button class="ex new" @click=${() => this.go("build")}><span class="round">${icon("plus")}</span><b>${t("extras.build")}</b><small>${t("extras.build.sub")}</small></button></div>
      ${this.order("overview").length > 2 ? html`<section class="sorting"><div><h2 class="q">${t("extras.order")}</h2><p class="lead">${t("extras.order.lead")}</p></div>${this.sorting("overview")}</section>` : nothing}</div>`;
  }

  // ------------------------------------------------------------------ one of them

  private gives(e: FoundExtra): Line[] { const t = this.t, sign: Record<string, IconName> = { status: "home", next: "clock", hold: "hand", warn: "alert" }; return (e.gives ?? []).filter((g) => g in sign).map((g) => ({ sign: sign[g], text: t(`extras.does.${g}` as Key) })); }
  private flows(e: FoundExtra) {
    const t = this.t, reads: Line[] = (e.fields ?? []).filter((f) => f.type === "entity").map((f) => { const v = e.values?.[f.key], one = typeof v === "string" ? this.act.entities(f).find((x) => x.id === v) : undefined; return { sign: "grid", text: one?.name ?? f.name, now: one?.now }; });
    reads.push(...(e.reads ?? []).map((text): Line => ({ sign: "grid", text })), { sign: "home", text: t("extras.reads.home") });
    const shown = e.places && Object.keys(e.places).length, does: Line[] = [...(shown ? [{ sign: "dashboard" as const, text: t("extras.does.shown") }] : []), ...(e.dialog ? [{ sign: "dashboard" as const, text: t("extras.does.dialog") }] : []), ...this.gives(e), ...(e.does ?? []).map((text): Line => ({ sign: "flash", text }))];
    const col = (name: Key, sub: Key, sign: IconName, list: Line[]) => html`<section class="card flow"><h2><span class="disc">${icon(sign)}</span><span>${t(name)}<small>${t(sub)}</small></span></h2><ul>${list.map((f) => html`<li>${icon(f.sign, 18)}<span>${f.text}</span>${f.now ? html`<b class="num">${f.now}</b>` : nothing}</li>`)}</ul></section>`;
    return html`<div class="both">${col("extras.reads", "extras.reads.sub", "takes", reads)}${col("extras.does", "extras.does.sub", "gives", does)}</div>`;
  }
  private told(e: FoundExtra) { return html`${e.about ? `${e.about}. ` : ""}${e.by ? this.t("extras.by", e.by) : ""}`; }
  private consent(e: FoundExtra) {
    const t = this.t;
    return html`<div class="wrap narrow cascade"><header><span class="disc big on">${mdi(e.icon, 30)}</span><h1 class="h">${t("extras.ask", e.name)}</h1><p class="lead">${this.told(e)}</p></header>
      ${this.flows(e)}
      <p class="hint">${icon("info")}<span><b>${t("extras.care")}</b> ${t("extras.care.sub")}</span></p>
      <div class="acts"><button class="btn pri" @click=${() => void this.turn(e, true)}>${t("extras.yes")}</button><button class="btn" @click=${() => this.go("")}>${t("extras.no")}</button></div></div>`;
  }
  private stepper(text: string, less: () => void, more: () => void) { const t = this.t; return html`<span class="time"><button class="round" aria-label=${t("extras.less")} @click=${less}>${icon("minus")}</button><b class="num" aria-live="polite">${text}</b><button class="round" aria-label=${t("extras.more")} @click=${more}>${icon("plus")}</button></span>`; }
  /** One or several out of a list. Long lists get a search. */
  private pick(e: FoundExtra, f: ExtraField, list: Named[], sign: unknown, many: boolean) {
    const t = this.t, v = e.values?.[f.key], chosen = (Array.isArray(v) ? v : v === undefined || v === null ? [] : [v]).map(String), open = this._pick === f.key, word = this._find.trim().toLowerCase();
    const names = chosen.map((id) => list.find((x) => x.id === id)?.name ?? id), fits = list.filter((x) => !word || x.name.toLowerCase().includes(word) || x.id.includes(word)).sort((a, b) => +chosen.includes(b.id) - +chosen.includes(a.id) || a.name.localeCompare(b.name, this.tongue)), shown = fits.slice(0, SHOWN);
    return html`<div class="pick"><button class="r" aria-expanded=${open} @click=${() => { this._pick = open ? "" : f.key; this._find = ""; }}><span class="disc ${chosen.length || f.optional ? "" : "bad"}">${sign}</span><span class="t"><small>${f.name}</small><b>${names.join(", ") || t("extras.choose")}</b>${f.about ? html`<small>${f.about}</small>` : nothing}</span><span class="turn ${open ? "down" : ""}">${icon("chevron", 18)}</span></button>
      ${open ? html`${list.length > SHOWN ? html`<input class="field" type="search" autocomplete="off" placeholder=${t("extras.choose.find")} aria-label=${t("extras.choose.find")} .value=${this._find} @input=${(i: Event) => (this._find = (i.target as HTMLInputElement).value)}>` : nothing}
        <div class="chips" role=${many ? "group" : "radiogroup"} aria-label=${f.name}>${shown.map((x) => { const on = chosen.includes(x.id); return many ? html`<button class="chip" aria-pressed=${on} @click=${() => this.set(e, f, on ? chosen.filter((c) => c !== x.id) : [...chosen, x.id])}>${x.name}</button>` : html`<button class="chip" role="radio" aria-checked=${on} @click=${() => { this.set(e, f, on && f.optional ? null : x.id); this._pick = ""; }}>${x.name}</button>`; })}</div>
        ${!fits.length ? html`<p class="note">${t("extras.choose.none")}</p>` : fits.length > shown.length ? html`<p class="note">${t("extras.choose.more", fits.length - shown.length)}</p>` : nothing}` : nothing}</div>`;
  }
  private field(e: FoundExtra, f: ExtraField) {
    const v = e.values?.[f.key], words = html`<span class="t"><b>${f.name}</b>${f.about ? html`<small>${f.about}</small>` : nothing}</span>`;
    switch (f.type) {
      case "toggle": return html`<button class="r" role="switch" aria-checked=${!!v} @click=${() => this.set(e, f, !v)}>${words}<i class="sw"></i></button>`;
      case "entity": return this.pick(e, f, this.act.entities(f), icon("grid"), !!f.many);
      case "room": return this.pick(e, f, this.s.rooms.map((r) => ({ id: r.id, name: r.name })), roomIcon(this.s.rooms.find((r) => r.id === (Array.isArray(v) ? v[0] : v))?.icon ?? "mdi:door"), !!f.many);
      case "lamps": return this.pick(e, f, this.view?.ctx()?.home.devices.filter((d) => d.light).map((d) => ({ id: d.id, name: d.name })) ?? [], icon("bulb"), true);
      case "choice": return html`<div class="set"><b>${f.name}</b>${f.about ? html`<small class="note">${f.about}</small>` : nothing}<div class="chips" role="radiogroup" aria-label=${f.name}>${f.options!.map((o) => html`<button class="chip" role="radio" aria-checked=${v === o.value} @click=${() => this.set(e, f, o.value)}>${o.name}</button>`)}</div></div>`;
      case "text": return html`<label class="set"><b>${f.name}</b>${f.about ? html`<small class="note">${f.about}</small>` : nothing}<input class="field" maxlength="500" autocomplete="off" .value=${String(v ?? "")} @input=${(i: Event) => this.set(e, f, (i.target as HTMLInputElement).value, 700)}></label>`;
      case "time": { const at = /^(\d+):(\d+)$/.exec(String(v ?? "")), m = at ? +at[1] * 60 + +at[2] : 720, set = (by: number) => this.set(e, f, clock((m + by + 1440) % 1440), 500); return html`<div class="r plain">${words}${this.stepper(at ? clock(m) : "–", () => set(-15), () => set(15))}</div>`; }
      default: { const step = f.step ?? 1, low = f.min ?? 0, high = f.max ?? 100, n = typeof v === "number" ? v : low, digits = (String(step).split(".")[1] ?? "").length, set = (x: number) => this.set(e, f, Math.min(high, Math.max(low, +x.toFixed(digits))), 400); return html`<div class="r plain">${words}${this.stepper(`${n.toLocaleString(this.tongue)}${f.unit ? `\u202f${f.unit}` : ""}`, () => set(n - step), () => set(n + step))}</div>`; }
    }
  }
  private trouble(e: FoundExtra) {
    const t = this.t, engine = this.view?.ctx()?.extras, kind = e.problem === "newer" ? "newer" : e.problem === "nothing" ? "nothing" : "bad";
    return html`<div class="hint">${icon("alert")}<span><b>${t(`extras.${kind}`)}</b> ${t(`extras.${kind}.sub`)}</span></div>
      <div class="acts"><button class="btn pri" @click=${() => { engine?.again(e.id); void this.take(this.act.list()); }}>${icon("again", 18)}${t("extras.again")}</button></div>`;
  }
  private copy(text: string, told: Key) { void navigator.clipboard?.writeText(text).then(() => this.tell(this.t(told)), () => this.tell(this.t("extras.failed"))); }
  private one2(e: FoundExtra) {
    const t = this.t, bad = this.bad(e), ctx = this.view?.ctx(), one = ctx?.extras?.one(e.id), spot = one?.main && SPOTS.find((p) => one.places[p]), can = SPOTS.filter((p) => e.places && p in e.places);
    return html`<div class="wrap cascade"><header class="top"><span class="disc big ${bad ? "bad" : e.on ? "on" : ""}">${mdi(e.icon, 30)}</span><div><h1 class="h">${e.name}</h1><p class="lead">${this.told(e)}</p></div><button class="swb" role="switch" aria-checked=${e.on} aria-label=${e.name} ?disabled=${!!e.problem && !e.on} @click=${() => void this.turn(e, !e.on)}><i class="sw"></i></button></header>
      ${bad ? this.trouble(e) : ctx && one && spot ? html`<div class="stage ${one.places[spot] === "wide" ? "" : "half"}" inert><tars-extra .ctx=${ctx} .extra=${e.id} place=${spot}></tars-extra></div>` : nothing}
      <tars-extra-log .extra=${e.id} .detail=${e.detail ?? ""} .lang=${this.tongue} .guide=${GUIDE} @copy-text=${(c: CustomEvent<string>) => this.copy(c.detail, "extras.copied")}></tars-extra-log>
      ${e.fields ? html`<div class="cols"><section><h2 class="lab">${t("extras.settings")}</h2><div class="stack">${e.fields.length ? e.fields.map((f) => this.field(e, f)) : html`<p class="note">${t("extras.settings.none")}</p>`}</div></section>
        ${can.length ? html`<section><h2 class="lab">${t("extras.where")}</h2><div class="stack">${can.map((p) => html`<button class="r" role="switch" aria-checked=${!!e.places![p]} @click=${() => void this.take(this.act.place(e.id, p, !e.places![p]))}><span class="t"><b>${t(`extras.place.${p}`)}</b></span><i class="sw"></i></button>
          ${e.places![p] && e.on && this.order(p).includes(e.id) ? html`<div class="place"><p class="note">${t("extras.order.drag")}</p>${this.sorting(p, e.id)}</div>` : nothing}`)}</div></section>` : nothing}</div>
        <section><h2 class="lab">${t("extras.both")}</h2>${this.flows(e)}</section>` : nothing}</div>`;
  }

  // ------------------------------------------------------------------ how to build one

  private template() {
    const url = URL.createObjectURL(new Blob([zip({ "my_extra/extra.yaml": about, "my_extra/main.js": main }) as BlobPart], { type: "application/zip" })), a = document.createElement("a");
    a.href = url; a.download = "my_extra.zip"; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 10_000);
  }
  private build() {
    const t = this.t, text = t("extras.own.say", GUIDE, "/config/tars_extras/<name>"), [before, after] = t("extras.own.2.sub", "\u0000").split("\u0000"), step = (n: number, title: Key, sub: unknown, more: unknown) => html`<li><span class="no num">${n}</span><div><h2>${t(title)}</h2><p>${sub}</p>${more}</div></li>`;
    return html`<div class="wrap narrow cascade"><header><h1 class="h">${t("extras.own.title")}</h1><p class="lead">${t("extras.own.lead")}</p></header>
      <ol class="steps">${step(1, "extras.own.1", t("extras.own.1.sub"), html`<pre>${text}</pre><button class="btn small pri" @click=${() => this.copy(text, "extras.own.told")}>${icon("copy", 17)}${t("extras.own.copy")}</button>`)}
        ${step(2, "extras.own.2", html`${before}<code>/config/tars_extras</code>${after}`, html`<button class="btn small" @click=${() => this.template()}>${icon("download", 17)}${t("extras.own.template")}</button>`)}
        ${step(3, "extras.own.3", t("extras.own.3.sub"), nothing)}</ol></div>`;
  }
  render() {
    const e = this.one(this.open), told = this._told;
    return html`${e ? (e.new && !e.on && !e.problem ? this.consent(e) : this.one2(e)) : this.open === "build" ? this.build() : this.list()}<div class="told" role="status">${told ? html`<p class=${told.back ? "" : "plain"}><span>${told.text}</span>${told.back ? html`<button class="btn small" @click=${() => { void told.back!(); this._told = undefined; }}>${this.t("nav.undo")}</button>` : nothing}</p>` : nothing}</div>`;
  }
  static styles = [style, motion, css`
    :host { display: block; container-type: inline-size; } .wrap { display: grid; grid-template-columns: minmax(0, 1fr); gap: 24px; align-content: start; } .narrow { max-width: 860px; } .narrow, .top { margin-top: 14px; } header { display: grid; gap: 12px; max-width: 46em; } .top { max-width: none; grid-template-columns: auto minmax(0, 1fr) auto; align-items: center; gap: 18px; } .top .h { margin-bottom: 6px; overflow-wrap: anywhere; } .disc.big { width: 60px; height: 60px; } .bad { background: var(--amber-bg) !important; color: var(--amber) !important; }
    .waits { min-height: 72px; border-radius: 22px; padding-left: 14px; background: linear-gradient(110deg, rgba(255, 183, 101, .24), rgba(255, 170, 90, .1)); box-shadow: var(--edge), 0 0 34px rgba(255, 178, 104, .12); }
    .cards { display: grid; gap: 14px; grid-template-columns: repeat(auto-fill, minmax(min(100%, 300px), 1fr)); } .ex { position: relative; display: grid; grid-template-rows: 148px auto; border-radius: 26px; overflow: hidden; background: var(--row); box-shadow: inset 0 0 0 1px rgba(255, 255, 255, .2); } /* it lies over all of the card, also over the picture. Only the switch is above it */ .ex .open { position: absolute; z-index: 1; inset: 0; border-radius: inherit; } .ex .open:focus-visible { outline-offset: -3px; } .ex .swb { z-index: 2; } .tx { display: flex; align-items: center; gap: 12px; padding: 12px 8px 12px 14px; } .tx .t { flex: 1; min-width: 0; line-height: 1.3; } .t b { display: block; font-weight: 500; overflow-wrap: anywhere; } .tx b { font-size: 15.5px; } .tx small { display: block; margin-top: 2px; font-size: 13px; color: var(--dim); } .swb { position: relative; display: grid; place-items: center; width: 60px; height: 48px; flex: none; } .swb:disabled { opacity: .35; }
    /* the picture is a window in the card, so the card is seen all the way round it */
    .im { position: relative; overflow: hidden; margin: 8px 8px 0; border-radius: 19px; background: #171614; } .off .im > * { opacity: .45; filter: saturate(.3); } .im .live { position: absolute; left: 14px; top: 50%; width: calc((100% - 28px) / .5); transform: translateY(-50%) scale(.5); transform-origin: 0 50%; } .im .narrow2 { width: calc((100% - 28px) / .78); transform: translateY(-50%) scale(.78); } .sign { position: absolute; inset: 0; display: grid; place-items: center; color: var(--dim); } .photo { width: 100%; height: 100%; object-fit: cover; }
    .new { grid-template-rows: none; place-content: center; justify-items: center; text-align: center; gap: 8px; min-height: 210px; background: rgba(255, 255, 255, .03); box-shadow: inset 0 0 0 1.5px rgba(242, 239, 233, .3); } .new b { font-weight: 500; font-size: 15.5px; } .new small { font-size: 13px; color: var(--dim); } .new .round { width: 52px; height: 52px; margin-bottom: 6px; }
    .both { display: grid; gap: 12px; } .flow { padding: 18px 18px 8px; border-radius: 24px; display: grid; gap: 12px; align-content: start; } .flow h2 { display: flex; align-items: center; gap: 12px; font-size: 17px; font-weight: 500; line-height: 1.25; } .flow h2 small { display: block; font-size: 12.5px; font-weight: 400; color: var(--dim); } .flow li { display: flex; align-items: center; gap: 12px; min-height: 48px; border-top: 1px solid var(--line); line-height: 1.3; padding: 8px 0; } .flow li > svg { flex: none; color: var(--dim); } .flow li span { flex: 1; min-width: 0; overflow-wrap: anywhere; } .flow li b { font-weight: 400; color: var(--dim); text-align: right; max-width: 45%; overflow-wrap: anywhere; }
    .acts { display: flex; gap: 10px; flex-wrap: wrap; } .acts .btn { width: auto; flex: 1 1 140px; max-width: 280px; padding: 0 14px; white-space: nowrap; } .hint code { display: block; margin-top: 8px; font: 12.5px/1.5 ui-monospace, Menlo, monospace; color: var(--dim); overflow-wrap: anywhere; }
    .cols { display: grid; gap: 24px; } .place { display: grid; gap: 10px; padding: 6px 0 10px; } .sorting { display: grid; gap: 16px; margin-top: 10px; } .q { font-size: 20px; font-weight: 450; letter-spacing: -.02em; line-height: 1.2; margin-bottom: 6px; } .sorting .lead { font-size: 15px; } .plain { padding-left: 14px; } .cols .r:not(:has(> .disc)) { padding-left: 16px; } .cols .r { padding-right: 16px; } .plain.r { padding-right: 8px; } .time { display: flex; align-items: center; gap: 4px; flex: none; } .time b { min-width: 66px; text-align: center; font-size: 17px; font-weight: 450; white-space: nowrap; } .time .round { background: var(--row-hi); } .pick { display: grid; gap: 10px; } .pick .t small { margin-bottom: 1px; } .turn { transition: rotate .4s var(--out); color: var(--dim); } .turn.down { rotate: 90deg; } .stage.half { max-width: 480px; } .set { display: grid; gap: 8px; padding: 6px 4px 10px; } .set b { font-weight: 500; }
    .steps { display: grid; gap: 30px; } .steps li { display: grid; grid-template-columns: 40px minmax(0, 1fr); gap: 16px; } .no { width: 40px; height: 40px; border-radius: 50%; display: grid; place-items: center; background: var(--warm-bg); color: var(--warm); font-weight: 500; } .steps li > div { display: grid; grid-template-columns: minmax(0, 1fr); gap: 8px; justify-items: start; } .steps h2 { font-size: 20px; font-weight: 450; letter-spacing: -.02em; line-height: 40px; } .steps p { color: var(--dim); text-wrap: pretty; } .steps .btn { gap: 8px; margin-top: 4px; width: auto; } pre { width: 100%; margin: 4px 0; padding: 16px 18px; border-radius: 18px; background: var(--card); box-shadow: var(--edge); font: 13.5px/1.55 "Geist Variable", system-ui, sans-serif; white-space: pre-wrap; overflow-wrap: anywhere; } code { font-family: ui-monospace, Menlo, monospace; font-size: .92em; overflow-wrap: anywhere; }
    .told { position: fixed; z-index: 12; left: 0; right: 0; bottom: 22px; display: grid; justify-items: center; pointer-events: none; padding: 0 16px; } .told p { pointer-events: auto; display: flex; align-items: center; gap: 14px; padding: 8px 8px 8px 20px; border-radius: 28px; background: #45423c; box-shadow: var(--edge), 0 14px 40px rgba(0, 0, 0, .5); animation: rise .4s var(--out); } .told .plain { padding: 14px 22px; } .told .btn { background: rgba(255, 255, 255, .14); }
    @container (min-width: 700px) { .sorting { grid-template-columns: minmax(0, 1fr) minmax(0, 1.6fr); gap: 32px; } .both, .cols { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
    @media (hover: hover) and (pointer: fine) { .ex:hover { background: var(--row-hi); } .new:hover { background: rgba(255, 255, 255, .07); } }
  `];
}
if (!customElements.get("tars-extras")) customElements.define("tars-extras", TarsExtras);

