// <tars-visits>: for those who live here. Invite guests, show them the code, look after a visit. Only administrators ever
// see it, and Home Assistant checks that at every command. docs/guests.md is the plan behind it.
import { LitElement, css, html, nothing, type TemplateResult } from "lit";
import { keyed } from "lit/directives/keyed.js";
import { repeat } from "lit/directives/repeat.js";
import { roomNamed } from "../core/home";
import { qr, qrPath } from "../core/qr";
import type { Key } from "../core/texts";
import "../guest/room";
import { dayOf } from "../core/clock";
import { dateOf } from "../guest/time";
import type { Act, GuestPerson, Visit, Visits } from "../guest/types";
import { icon, roomIcon } from "../ui/icons";
import { Glide, glow, haptic, motion, still } from "../ui/motion";
import "../ui/sheet";
import type { TarsSheet } from "../ui/sheet";
import { style } from "../ui/style";
import type { Ctx } from "./ctx";
import { percent } from "./parts";

const NIGHTS = [1, 2, 3, 4, 5, 6];
/** So long a good moment stays before it goes on. */
const JOY = 1700;
/** They see that somebody helps for five minutes, so it is said again before that. */
const HELPING = 60_000;
/** A second tap within this time means it. */
const SURE = 5000;

/** "Robin", "Robin and Kim", "Robin, Kim and Alex" */
export const listOf = (names: string[], lang: string) => new Intl.ListFormat(lang === "de" ? "de" : "en-GB").format(names);
/** "Sunday" of the date as Home Assistant writes it, in the time of the home. */
export const weekdayOf = (iso: string, lang: string) => { const [y, m, d] = dateOf(iso).split("-").map(Number); return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString(lang === "de" ? "de-DE" : "en-GB", { weekday: "long", timeZone: "UTC" }); };
const today = (v: { now: string; until: string }) => dateOf(v.until) <= dateOf(v.now);

/** Who is staying here, on the overview. Whoever may not invite sees that there is a visit, not who it is. */
export function visitRows(ctx: Ctx) {
  const { t, home, lang, visits, host } = ctx;
  if (visits && host) return visits.visits.map((v) => { const names = v.people.map((p) => p.name);
    return html`<button class="r stays" data-k=${`visit:${v.id}`} @click=${() => host({ visit: v.id })}><span class="disc on">${icon("guests")}</span><span class="t"><b>${t(names.length === 1 ? "guests.here" : "guests.here.n", listOf(names, lang))}</b><small>${t("guests.until", v.room.name, today(v) ? "18:00" : weekdayOf(v.until, lang))}</small></span>${icon("chevron", 18)}</button>`; });
  return (home.guests ?? []).map((v) => html`<div class="r stays" data-k=${`visit:${v.room}`}><span class="disc on">${icon("guests")}</span><span class="t"><b>${t("guests.anon")}</b><small>${t("guests.until", roomNamed(home, v.room), weekdayOf(v.until, lang))}</small></span></div>`);
}
export const visitStyle = css`.stays { background: var(--card); box-shadow: var(--edge); border-radius: 22px; min-height: 68px; padding-right: 16px; } .stays > svg { color: var(--dim); }`;

type Page = "all" | "new" | "away" | "code" | "visit" | "view";
export interface At { visit?: string; room?: string }

export class TarsVisits extends LitElement {
  static properties = {
    ctx: { attribute: false }, at: { attribute: false }, _page: { state: true }, _id: { state: true }, _names: { state: true }, _typed: { state: true }, _known: { state: true }, _room: { state: true }, _nights: { state: true }, _shared: { state: true },
    _code: { state: true }, _wifi: { state: true }, _tab: { state: true }, _joy: { state: true }, _sure: { state: true }, _busy: { state: true }, _clean: { state: true },
  };
  ctx!: Ctx;
  /** where to begin */
  at: At = {};
  private _page: Page = "new";
  private _id?: string;
  private _names: string[] = [];
  private _typed = "";
  private _known: string[] = [];
  private _room = "";
  private _nights = 2;
  private _shared: string[] = [];
  private _code?: { url: string; until: string; rows: string; size: number };
  private _wifi?: { name: string; rows: string; size: number };
  private _tab: "in" | "wifi" = "in";
  /** something good has just happened, and is shown for a moment */
  private _joy = "";
  /** what has been tapped once and needs a second tap */
  private _sure = "";
  private _busy = false;
  private _clean = false;
  /** the visit on this page has been seen. If it is gone afterwards, it has ended, here or somewhere else. */
  private there = false;
  /** what goes on after they are back home */
  private then?: () => unknown;
  private timers = new Map<string, number>();
  private steps = new Map<string, string>();
  private lock?: { release(): Promise<void> };
  private glide = new Glide(this);

  private get visits(): Visits { return this.ctx.visits!; }
  private get visit(): Visit | undefined { return this.visits.visits.find((v) => v.id === this._id); }
  /** A tab with this in the background asks nobody for anything. */
  private later(name: string, ms: number, what: () => void) { clearTimeout(this.timers.get(name)); this.timers.set(name, window.setTimeout(what, ms)); }

  connectedCallback() {
    super.connectedCallback();
    const { visits, rooms } = this.visits, free = rooms.filter((r) => !visits.some((v) => v.room.id === r.id));
    this._room = this.at.room && free.some((r) => r.id === this.at.room) ? this.at.room : free.length === 1 ? free[0].id : "";
    const here = this.at.visit ?? (this.at.room ? visits.find((v) => v.room.id === this.at.room)?.id : !free.length && visits.length === 1 ? visits[0].id : undefined);
    if (here) { this._id = here; this._page = "visit"; } else this._page = visits.length && !this.at.room ? "all" : "new";
    this.steps = new Map(visits.flatMap((v) => v.people.map((p) => [p.id, p.step ?? ""] as [string, string])));
  }
  disconnectedCallback() { super.disconnectedCallback(); for (const x of this.timers.values()) clearTimeout(x); this.timers.clear(); this.help(false); void this.lock?.release().catch(() => {}); this.lock = undefined; }

  private go(page: Page) {
    if (page === this._page) return;
    const was = this._page;
    this._page = page; this._sure = ""; this._clean = false;
    if (was === "view") this.help(false);
    if (page === "view") this.help(true);
    void this.awake(page === "code");
    void this.updateComplete.then(() => this.renderRoot.querySelector<TarsSheet>("tars-sheet")?.top());
  }
  /** Nobody wants to wake their phone while others are scanning it. */
  private async awake(on: boolean) {
    if (!on) { await this.lock?.release().catch(() => {}); this.lock = undefined; return; }
    try { this.lock = await (navigator as unknown as { wakeLock?: { request(kind: "screen"): Promise<{ release(): Promise<void> }> } }).wakeLock?.request("screen"); } catch { /* then it goes dark as always */ }
  }
  private shut() { this.renderRoot.querySelector<TarsSheet>("tars-sheet")?.shut(); }

  // ------------------------------------------------------------------ what Home Assistant is asked for

  private async ask<T>(message: { type: string; [key: string]: unknown }, again?: () => unknown): Promise<T | undefined> {
    this._busy = true;
    try { return await this.ctx.ask<T>(message); }
    catch (e) {
      const why = (e as { code?: string })?.code ?? "";
      if (why === "away" && again) { this.then = again; this.go("away"); }
      else { haptic(this, "failure"); this.ctx.told(this.ctx.t(({ room_taken: "guests.no.room_taken", already_here: "guests.no.already_here", people: "guests.no.people", days: "guests.no.days" } as Record<string, Key>)[why] ?? "guests.no")); }
      return undefined;
    } finally { this._busy = false; }
  }
  /** For commands that have nothing to say: whether it worked. */
  private did(message: { type: string; [key: string]: unknown }) { return this.ask<unknown>(message).then((x) => x !== undefined); }
  private invite = async () => {
    this.addName();
    if (!this._room || !(this._names.length + this._known.length) || this._busy) return;
    // nobody has to find out only after everything is entered: but what is entered stays, and it goes on right here
    if (this.visits.why === "away") { this.then = this.invite; this.go("away"); return; }
    const known = this.visits.known, made = await this.ask<{ visit: string }>({ type: "tars/guests/invite", room: this._room, days: this._nights, names: this._names, known: this._known, shared: this._shared.filter((id) => id !== this._room) }, this.invite);
    if (!made) return;
    const fresh = this._names.length > 0, back = this._known.map((id) => known.find((p) => p.id === id)?.name ?? "");
    this._id = made.visit; this.there = false; this._names = []; this._known = []; this._shared = [];
    if (fresh) await this.code(); else { haptic(this, "success"); this.ctx.told(this.ctx.t(back.length === 1 ? "guests.welcome" : "guests.welcome.n", back[0])); this.go("visit"); }
  };
  private code = async () => {
    const id = this._id;
    if (!id) return;
    if (this.visits.why === "away") { this.then = this.code; this.go("away"); return; }
    const made = await this.ask<{ url: string; until: string }>({ type: "tars/guests/code", visit: id }, this.code);
    if (!made) { if (this._page === "new") this.go("visit"); return; }
    const drawn = qr(made.url);
    this._code = { ...made, rows: qrPath(drawn), size: drawn.length };
    this._tab = "in";
    this.later("over", Math.max(0, Date.parse(made.until) - Date.now()) + 500, () => this.requestUpdate());
    this.go("code");
    if (this.visits.wifi && !this._wifi) {
      const wifi = await this.ctx.ask<{ name: string; code: string }>({ type: "tars/guests/wifi" }).catch(() => undefined);
      if (wifi) { const rows = qr(wifi.code); this._wifi = { name: wifi.name, rows: qrPath(rows), size: rows.length }; }
    }
  };
  /** They see that somebody is helping, as long as this page is open. */
  private help(on: boolean) {
    clearTimeout(this.timers.get("help"));
    if (!this._id || (!on && !this.timers.has("help"))) return;
    void this.ctx.ask({ type: "tars/guests/help", visit: this._id, on }).catch(() => {});
    if (on) this.later("help", HELPING, () => this.help(true)); else this.timers.delete("help");
  }
  private act = (e: CustomEvent<Act>) => { void this.ask({ type: "tars/guests/do", visit: this._id, ...e.detail }); };
  private home = async () => {
    const away = this.ctx.home.modes.away;
    if (away?.on && !(await this.ctx.hand.do("switch.turn_off", [away.entity]))) return;
    haptic(this, "success");
    this._joy = "home";
    this.later("joy", still() ? 900 : JOY, () => { this._joy = ""; const next = this.then; this.then = undefined; void next?.(); });
  };
  /** The first tap asks, the second one does it. */
  private sure(what: string, then: () => unknown) {
    if (this._sure !== what) { this._sure = what; this.later("sure", SURE, () => (this._sure = "")); return; }
    this._sure = ""; clearTimeout(this.timers.get("sure")); void then();
  }

  willUpdate(changed: Map<string, unknown>) {
    this.glide.expect([...this._names, ...(this.visit?.people.map((p) => p.id) ?? []), ...this.visits.visits.map((v) => v.id)]);
    if (changed.has("ctx")) this.follow();
    if (this.visit) this.there = true;
    else if (this.there && this._page !== "new" && this._page !== "all") { this.there = false; queueMicrotask(() => this.shut()); }
  }
  /** Whoever is shown the code should not have to touch this phone: it says who has arrived, and turns to the Wi-Fi when somebody needs it. */
  private follow() {
    const people = this.visit?.people ?? [];
    for (const p of people) {
      const was = this.steps.get(p.id) ?? "", now = p.step ?? "";
      if (was === now) continue;
      this.steps.set(p.id, now);
      if (this._page !== "code") continue;
      if (!was) { haptic(this, "success"); this._joy = p.id; this.later("joy", JOY, () => (this._joy = "")); }
      if (now === "wifi" && this._wifi) this._tab = "wifi";
      else if (was === "wifi" && !people.some((x) => x.step === "wifi")) this._tab = "in";
    }
  }

  // ------------------------------------------------------------------ inviting

  private addName = () => { const name = this._typed.trim(); this._typed = ""; if (name && !this._names.some((n) => n.toLowerCase() === name.toLowerCase())) this._names = [...this._names, name]; };
  private formNew(): TemplateResult {
    const { t, lang } = this.ctx, v = this.visits, taken = (id: string) => v.visits.some((x) => x.room.id === id), end = dayOf(this.ctx.now) + this._nights;
    const flip = (list: string[], id: string) => (list.includes(id) ? list.filter((x) => x !== id) : [...list, id]), shared = v.shared.filter((r) => r.id !== this._room);
    return html`<section><h3 class="lab">${t("guests.who")}</h3>
        <div class="enter"><input class="field" maxlength="24" autocomplete="off" autocapitalize="words" enterkeyhint="done" aria-label=${t("guests.name")} placeholder=${t("guests.name")} .value=${this._typed} @input=${(e: Event) => (this._typed = (e.target as HTMLInputElement).value)} @keydown=${(e: KeyboardEvent) => { if (e.key === "Enter") { e.preventDefault(); this.addName(); } }}>
          <button class="round add ${this._typed.trim() ? "on" : ""}" aria-label=${t("guests.name.add")} ?disabled=${!this._typed.trim()} @click=${this.addName}>${icon("plus")}</button></div>
        ${this._names.length ? html`<div class="chips names">${repeat(this._names, (n) => n, (n) => html`<button class="chip" data-k=${n} aria-pressed="true" aria-label=${t("guests.name.off", n)} @click=${() => (this._names = this._names.filter((x) => x !== n))}>${n}${icon("close", 16)}</button>`)}</div>` : nothing}</section>
      ${v.known.length ? html`<section><div class="top2"><h3 class="lab">${t("guests.known")}</h3><button class="more" aria-pressed=${this._clean} @click=${() => (this._clean = !this._clean)}>${t(this._clean ? "nav.done" : "guests.edit")}</button></div>
        <div class="chips">${v.known.map((p) => this._clean ? html`<button class="chip gone" aria-label=${t("guests.forget", p.name)} @click=${() => { this._known = this._known.filter((x) => x !== p.id); void this.did({ type: "tars/guests/forget", person: p.id }).then((ok) => ok && this.ctx.told(t("guests.forgotten", p.name))); }}>${p.name}${icon("trash", 16)}</button>`
          : html`<button class="chip" aria-pressed=${this._known.includes(p.id)} @click=${() => (this._known = flip(this._known, p.id))}>${this._known.includes(p.id) ? icon("check", 16) : nothing}${p.name}</button>`)}</div></section>` : nothing}
      ${v.rooms.length > 1 ? html`<section><h3 class="lab">${t("guests.where")}</h3><div class="where" role="radiogroup">${v.rooms.map((r) => html`<button class="tile" role="radio" aria-checked=${this._room === r.id} ?disabled=${taken(r.id)} @click=${() => (this._room = r.id)}>${roomIcon(r.icon, 22)}<b>${r.name}</b>${taken(r.id) ? html`<small>${t("guests.taken")}</small>` : nothing}</button>`)}</div></section>` : nothing}
      <section><h3 class="lab">${t("guests.long")}</h3><div class="seg" role="radiogroup" aria-label=${t("guests.long")}>${NIGHTS.map((n) => html`<button role="radio" class="num" aria-checked=${this._nights === n} @click=${() => (this._nights = n)}>${n}</button>`)}</div><p class="note ends">${keyed(this._nights, html`<span class="swap">${t("guests.ends", new Date(end * 86400_000).toLocaleDateString(lang === "de" ? "de-DE" : "en-GB", { weekday: "long", timeZone: "UTC" }))}</span>`)}</p></section>
      ${shared.length ? html`<section><h3 class="lab">${t("guests.shared")}</h3><div class="chips">${shared.map((r) => html`<button class="chip" aria-pressed=${this._shared.includes(r.id)} @click=${() => (this._shared = flip(this._shared, r.id))}>${roomIcon(r.icon, 16)}${r.name}</button>`)}</div></section>` : nothing}`;
  }
  /** The one button of a page, always in reach. */
  private foot(page: string): TemplateResult | typeof nothing {
    const { t } = this.ctx, people = this.visit?.people ?? [], some = this._names.length + this._known.length + (this._typed.trim() ? 1 : 0);
    if (page === "new") return html`<button class="btn pri" ?disabled=${!some || !this._room || this._busy} @click=${this.invite}>${this._names.length || this._typed.trim() || !this._known.length ? html`${icon("code", 18)}${t("guests.go")}` : t("guests.go.known")}</button>`;
    if (page === "code") return html`<button class="btn ${people.length && people.every((p) => p.step === "done") ? "pri" : ""}" @click=${() => this.go("visit")}>${t("nav.done")}</button>`;
    return nothing;
  }
  private back(): TemplateResult {
    const { t } = this.ctx, done = this._joy === "home";
    return html`<div class="ask ${done ? "done" : ""}"><span class="big" aria-hidden="true"><i></i><span class="disc">${keyed(done, html`<span class="swap">${icon(done ? "check" : "guard", 31)}</span>`)}</span></span>
      <h3 role="status">${keyed(done, html`<span class="swap">${t(done ? "guests.away.done" : "guests.away.title")}</span>`)}</h3><p class="note">${t("guests.away.lead")}</p>
      <ul class="then"><li>${icon("guard", 18)}${t("guests.away.then")}</li><li>${icon("bulb", 18)}${t("guests.away.light")}</li><li>${icon("check", 18)}${t("guests.away.kept")}</li></ul>
      <div class="stack"><button class="btn pri" ?disabled=${done} @click=${this.home}>${t("guests.away.yes")}</button><button class="btn" ?disabled=${done} @click=${() => { const id = this.visit; this.then = undefined; this.go(id ? "visit" : "new"); }}>${t("guests.away.no")}</button></div></div>`;
  }

  // ------------------------------------------------------------------ the code

  private step(p: GuestPerson): Key { return p.step === "done" ? "guests.step.done" : p.step === "wifi" ? "guests.step.wifi" : p.step === "home" ? "guests.step.home" : "guests.step.none"; }
  private picture(): TemplateResult {
    const { t, now } = this.ctx, v = this.visit, code = this._code, wifi = this._tab === "wifi" ? this._wifi : undefined, left = code ? Math.ceil((Date.parse(code.until) - Math.max(now.getTime(), Date.now())) / 60_000) : 0, over = !wifi && left <= 0, shown = wifi ?? code, joined = v?.people.find((p) => p.id === this._joy);
    if (!shown) return html`<p class="note">${t("home.wait")}</p>`;
    return html`${this._wifi ? html`<div class="seg" role="radiogroup" aria-label=${t("guests.code.title")}>${(["in", "wifi"] as const).map((x) => html`<button role="radio" aria-checked=${this._tab === x} @click=${() => (this._tab = x)}>${t(x === "in" ? "guests.code.in" : "guests.code.wifi")}</button>`)}</div>` : nothing}
      <div class="paper ${over ? "over" : ""} ${joined ? "joined" : ""}">${keyed(shown.rows, html`<svg class="qr" viewBox="-3 -3 ${shown.size + 6} ${shown.size + 6}" role="img" aria-label=${t("guests.code.picture")} shape-rendering="crispEdges"><path d=${shown.rows}/></svg>`)}
        ${joined ? html`<div class="over2" role="status"><span class="disc on">${icon("check", 31)}</span><b>${t("guests.code.joined", joined.name)}</b></div>` : over ? html`<div class="over2"><b>${t("guests.code.over")}</b><button class="btn small pri" ?disabled=${this._busy} @click=${this.code}>${t("guests.code.new")}</button></div>` : nothing}</div>
      <p class="note mid num">${wifi ? t("guests.code.wifi.sub", wifi.name) : over ? "\u00a0" : `${t("guests.code.sub")}. ${t("guests.code.left", left)}`}</p>
      <div class="stack">${v ? repeat(v.people, (p) => p.id, (p) => html`<div class="r who ${p.step === "done" ? "on" : ""}" data-k=${p.id}><span class="disc ${p.step ? "on" : ""}">${icon(p.step === "done" ? "check" : p.step === "wifi" ? "wifi" : p.step ? "phone" : "person")}</span><span class="t"><b>${p.name}</b>${keyed(p.step, html`<small class="swap">${t(this.step(p))}</small>`)}</span></div>`) : nothing}</div>`;
  }

  // ------------------------------------------------------------------ a visit

  private look(v: Visit): string {
    const { t } = this.ctx;
    if (v.dead) return t("guests.dead");
    return [t(v.light.on ? "guests.light.on" : "guests.light.off", percent(v.light.level)), v.off.on && v.light.on ? t("guests.off", v.off.at) : "", v.wake.on ? t("guests.wake", v.wake.again ?? v.wake.at) : ""].filter(Boolean).join(" · ");
  }
  private care(v: Visit): TemplateResult {
    const { t, lang, told } = this.ctx, change = (what: object) => void this.ask({ type: "tars/guests/change", visit: v.id, ...what }), last = today(v);
    // a day that is over can't become the last one
    const less = v.days > 1 && Date.parse(v.until) - 86400_000 > Date.parse(v.now);
    return html`<button class="r their" @click=${() => this.go("view")}><span class="disc ${v.light.on ? "on" : ""}">${v.dead ? icon("alert") : roomIcon(v.room.icon, 20)}</span><span class="t"><b>${t("guests.view")}</b><small class="num">${this.look(v)}</small></span>${icon("chevron", 18)}</button>
      <section><h3 class="lab">${t("guests.visit")}</h3><div class="stack">${repeat(v.people, (p) => p.id, (p) => { const drop = `drop ${p.id}`, sure = this._sure === drop;
        return html`<div class="r who" data-k=${p.id}><span class="disc ${p.phones ? "on" : ""}">${icon(p.phones ? "phone" : "person")}</span><span class="t"><b>${p.name}</b><small>${p.phones ? `${t(p.phones === 1 ? "guests.phones.1" : "guests.phones.n", p.phones)}${p.step && p.step !== "done" ? ` · ${t(this.step(p))}` : ""}` : t("guests.phones.0")}</small></span>
          ${p.phones ? sure ? html`<button class="btn small red" @click=${() => this.sure(drop, async () => { if (await this.did({ type: "tars/guests/drop", visit: v.id, person: p.id })) told(t("guests.dropped", p.name)); })}>${t("guests.drop.sure")}</button>` : html`<button class="round" aria-label=${t("guests.drop", p.name)} @click=${() => this.sure(drop, () => {})}>${icon("close", 18)}</button>` : nothing}</div>`; })}
        <button class="btn" ?disabled=${this._busy} @click=${this.code}>${icon("code", 18)}${t("guests.another")}</button></div></section>
      <section><h3 class="lab">${t("guests.stay")}</h3><div class="r days"><button class="round" aria-label=${t("guests.stay.less")} ?disabled=${!less || this._busy} @click=${() => change({ days: v.days - 1 })}>${icon("minus")}</button>
        <span class="t" role="status">${keyed(v.until, html`<b class="swap">${last ? t("guests.stay.last") : t("guests.stay.until", weekdayOf(v.until, lang))}</b>`)}<small class="num">${t(v.days === 1 ? "guests.nights.1" : "guests.nights.n", v.days)}</small></span>
        <button class="round" aria-label=${t("guests.stay.more")} ?disabled=${v.days >= NIGHTS.length || this._busy} @click=${() => change({ days: v.days + 1 })}>${icon("plus")}</button></div></section>
      ${this.visits.shared.some((r) => r.id !== v.room.id) ? html`<section><h3 class="lab">${t("guests.shared")}</h3><div class="chips">${this.visits.shared.filter((r) => r.id !== v.room.id).map((r) => html`<button class="chip" aria-pressed=${v.shared.includes(r.id)} @click=${() => change({ shared: v.shared.includes(r.id) ? v.shared.filter((x) => x !== r.id) : [...v.shared, r.id] })}>${roomIcon(r.icon, 16)}${r.name}</button>`)}</div></section>` : nothing}
      ${v.rest && v.rest !== "off" ? html`<div class="r"><span class="disc">${icon("night")}</span><span class="t"><b>${t("guests.rest")}</b><small>${t(v.rest === "on" ? "guests.rest.on" : "guests.rest.waits")}</small></span><button class="btn small" ?disabled=${this._busy} @click=${() => void this.ask({ type: "tars/guests/do", visit: v.id, what: "rest", value: false })}>${t("guests.rest.end")}</button></div>` : nothing}
      <section class="last"><button class="btn ${this._sure === "end" ? "red" : "line"}" ?disabled=${this._busy} @click=${() => this.sure("end", async () => { if (await this.did({ type: "tars/guests/end", visit: v.id })) { told(t("guests.ended")); this.shut(); } })}>${icon("leave", 18)}${t(this._sure === "end" ? "guests.end.sure" : "guests.end")}</button><p class="note">${t("guests.end.sub")}</p></section>`;
  }
  private list(): TemplateResult {
    const { t, lang } = this.ctx, v = this.visits, free = v.rooms.some((r) => !v.visits.some((x) => x.room.id === r.id));
    return html`<div class="stack">${repeat(v.visits, (x) => x.id, (x) => html`<button class="r" data-k=${x.id} @click=${() => { this._id = x.id; this.go("visit"); }}><span class="disc on">${roomIcon(x.room.icon, 20)}</span><span class="t"><b>${listOf(x.people.map((p) => p.name), lang)}</b><small>${t("guests.until", x.room.name, today(x) ? "18:00" : weekdayOf(x.until, lang))}</small></span>${icon("chevron", 18)}</button>`)}</div>
      ${free ? html`<button class="btn" @click=${() => this.go("new")}>${icon("plus", 18)}${t("guests.invite")}</button>` : nothing}`;
  }
  private missing(): TemplateResult {
    const { t, settings } = this.ctx;
    return html`<div class="ask"><span class="big" aria-hidden="true"><span class="disc">${icon("bridge", 31)}</span></span><h3>${t("guests.address.title")}</h3><p class="note">${t("guests.address.lead")}</p>${settings ? html`<button class="btn pri" @click=${settings}>${t("guests.settings")}</button>` : nothing}</div>`;
  }

  render() {
    const { t, lang } = this.ctx, v = this.visit, page = this._page === "new" && this.visits.why === "address" ? "address" : ["visit", "view", "code"].includes(this._page) && !v ? "wait" : this._page, names = v ? listOf(v.people.map((p) => p.name), lang) : "";
    const heading = page === "code" ? t("guests.code.title") : page === "visit" || page === "view" ? names : page === "all" ? t("guests.all") : t("guests.invite"), sub = page === "visit" || page === "view" ? v!.room.name : page === "new" && this.visits.rooms.length === 1 ? this.visits.rooms[0].name : "";
    const from: Page | undefined = page === "view" || page === "code" ? "visit" : (page === "visit" || page === "new") && this.visits.visits.length > (page === "visit" ? 1 : 0) && !this.at.room && !this.at.visit ? "all" : undefined;
    return html`<tars-sheet class=${page} .heading=${heading} .sub=${sub} .label=${t("nav.close")} .back=${from ? t("nav.back") : ""} @back=${() => from && this.go(from)} @leaving=${() => this.dispatchEvent(new Event("leaving"))} @close=${() => this.dispatchEvent(new Event("close"))}>
      ${keyed(page, html`<div class="page cascade ${page}">${page === "address" ? this.missing() : page === "new" ? this.formNew() : page === "away" ? this.back() : page === "code" ? this.picture() : page === "visit" ? this.care(v!) : page === "view" ? html`<tars-guest-room host .stay=${v} .lang=${lang} @act=${this.act}></tars-guest-room>` : page === "all" ? this.list() : html`<div class="wait"><i class="spin"></i></div>`}</div>`)}
      ${page === "new" || page === "code" ? html`<div slot="foot" class="foot">${this.foot(page)}</div>` : nothing}</tars-sheet>`;
  }
  static styles = [style, motion, css`
    :host { position: fixed; inset: 0; z-index: 30; display: block; } .page { display: grid; gap: 26px; } .swap { display: inline-block; animation: focus .45s var(--out); } section > .lab { margin-bottom: 10px; }
    .top2 { display: flex; align-items: center; justify-content: space-between; margin: -10px 0 0; } .top2 .lab { margin: 0; } .more { min-height: 40px; padding: 0 4px; font-size: 13.5px; color: var(--dim); }
    .enter { position: relative; } .enter .field { padding-right: 60px; } .add { position: absolute; right: 5px; top: 5px; background: none; opacity: .45; } .add.on { opacity: 1; background: var(--text); color: var(--ink); }
    .names { margin-top: 10px; } .chip[aria-pressed="true"] { background: var(--warm-bg); color: var(--text); box-shadow: inset 0 0 0 1px rgba(255, 197, 143, .35); } .chip[aria-pressed="true"] svg { color: var(--warm); } .chip.gone svg { color: var(--red); }
    .where { display: grid; grid-template-columns: repeat(auto-fill, minmax(128px, 1fr)); gap: 8px; } .tile { display: grid; gap: 10px; align-content: space-between; min-height: 84px; padding: 14px; border-radius: 20px; background: var(--row); transition: transform .5s var(--spring), background-color .3s, box-shadow .3s; } .tile b { font-weight: 500; line-height: 1.25; overflow-wrap: anywhere; } .tile small { font-size: 12px; color: var(--dim); } .tile svg { color: var(--dim); transition: color .3s; } .tile:active { transform: scale(.97); } .tile[aria-checked="true"] { background: var(--warm-bg); box-shadow: inset 0 0 0 1.5px rgba(255, 197, 143, .55); } .tile[aria-checked="true"] svg { color: var(--warm); } .tile:disabled { opacity: .45; cursor: default; transform: none; }
    .ends { margin-top: 10px; }
    .foot { position: relative; padding: 0 20px calc(18px + env(safe-area-inset-bottom)); } .foot::before { content: ""; position: absolute; left: 0; right: 14px; bottom: 100%; height: 26px; background: linear-gradient(transparent, var(--sheet)); pointer-events: none; }
    /* a code is read best dark on light, but it need not be glaring */
    .paper { position: relative; justify-self: center; width: min(100%, 330px, max(230px, 34dvh)); aspect-ratio: 1; border-radius: 30px; background: #f4ece1; box-shadow: 0 0 70px rgba(255, 190, 122, .16); overflow: hidden; animation: paper .7s var(--spring) backwards; } @keyframes paper { from { opacity: 0; transform: scale(.9); } } .qr { width: 100%; height: 100%; fill: #1d1a16; animation: focus .5s var(--out); transition: opacity .4s, filter .4s; } .over .qr, .joined .qr { opacity: .1; filter: blur(5px); }
    .over2 { position: absolute; inset: 0; display: grid; align-content: center; justify-items: center; gap: 14px; padding: 24px; text-align: center; color: #1d1a16; font-size: 17px; animation: focus .4s var(--out); } .over2 b { font-weight: 500; } .over2 .btn { background: #1d1a16; color: #f4ece1; } .over2 .disc { width: 68px; height: 68px; background: #2f7a53; color: #fff; animation: pop .7s var(--spring) backwards; } @keyframes pop { from { transform: scale(.3); opacity: 0; } }
    .mid { text-align: center; margin-top: -12px; } .who small { transition: color .3s; } .days { padding: 8px; } .days .t { text-align: center; } .days .round { background: var(--row-hi); } .their { min-height: 68px; background: var(--card); box-shadow: var(--edge); border-radius: 22px; } .their > svg { color: var(--dim); }
    .red { background: var(--red-bg); color: var(--red); } .last { display: grid; gap: 10px; padding-top: 8px; } .last .note { font-size: 12.5px; } .wait { display: grid; place-items: center; min-height: 200px; }
    .ask { display: grid; gap: 14px; justify-items: center; text-align: center; padding: 18px 0 10px; } .ask h3 { font-size: 23px; font-weight: 450; letter-spacing: -.025em; line-height: 1.2; } .ask .note { max-width: 30em; } .ask .stack, .ask .btn { width: 100%; margin-top: 6px; } .ask .stack .btn { margin: 0; }
    .big { position: relative; display: grid; place-items: center; width: 104px; height: 104px; } .big .disc { width: 76px; height: 76px; background: rgba(127, 214, 164, .14); color: var(--green); transition: background-color .6s, color .6s, transform .7s var(--spring); } .big i { --joy: rgb(255, 178, 104); position: absolute; inset: -90px; background: ${glow("--joy")}; opacity: 0; pointer-events: none; } .big .disc { position: relative; } .done .big .disc { background: var(--warm-bg); color: var(--warm); transform: scale(1.08); } /* light that comes on and settles, without an edge */ .done .big i { animation: glad 1.7s var(--out) both; } @keyframes glad { from { opacity: 0; transform: scale(.5); } 35% { opacity: .62; } to { opacity: .3; transform: none; } }
    .then { display: grid; gap: 10px; width: 100%; text-align: left; padding: 16px; border-radius: 20px; background: var(--card); box-shadow: var(--edge); transition: opacity .4s; } .then li { display: flex; gap: 12px; align-items: center; line-height: 1.35; } .then svg { color: var(--dim); } .done .then, .done .note { opacity: .4; }
    @media (min-width: 900px) { .foot { padding: 0 26px 24px; } }
  `];
}
if (!customElements.get("tars-visits")) customElements.define("tars-visits", TarsVisits);
declare global { interface HTMLElementTagNameMap { "tars-visits": TarsVisits } }
