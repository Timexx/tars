// <tars-home>: the everyday page. On the left the large statement, on the right what can be done. On a phone one below the
// other. It only draws what it is given: the home, the states, and where in the page we are.
import { LitElement, css, html, nothing } from "lit";
import { keyed } from "lit/directives/keyed.js";
import { repeat } from "lit/directives/repeat.js";
import type { Cameras } from "../core/camera";
import { Hand, type Call } from "../core/hand";
import { deviceOf, hotOf, lampsOf, modesOf, type Home, type HomeMessage, type HomeRoom, type ModeName } from "../core/home";
import { lampNow, roomNow, type States } from "../core/live";
import { say, type Key } from "../core/texts";
import type { Visits } from "../guest/types";
import type { Listen } from "../ui/live";
import { icon, type IconName } from "../ui/icons";
import "../scenery/scenery";
import { OUTSIDE, lookOf } from "../scenery/look";
import { endOf, upper } from "../core/room-mode";
import { modeOn, switchMode } from "./room-mode";
import type { Engine } from "../extras/engine";
import { dialogOf } from "./extras";
import { Glide, Lasting, colour, glow, grain, haptic, motion, move } from "../ui/motion";
import "../ui/sheet";
import "./evening";
import "./wake";
import { style } from "../ui/style";
import { airHead } from "./air";
import "./climate";
import type { Ctx } from "./ctx";
import { degrees, deviceSub, toldOf } from "./device";
import { hears } from "../core/travel";
import { dismiss, messageCard, messageStyle } from "./messages";
import "../setup/ai";
import { Offers, type Desk } from "./offer";
import "./overview";
import "./reports";
import { dated, hourOf, liveIn } from "../core/clock";
import { began, hm, isLit, lightOff, percent, switchRooms } from "./parts";
import "./room";
import "./rooms";
import "./scenes";
import "./tech";
import { listOf, weekdayOf, type At } from "./visits";

/** "camera" and "camera/<report>": the dialog of the cameras, over whatever page one was on */
const isCamera = (path: string) => path === "camera" || path.startsWith("camera/");
/** "extra/<id>": the dialog of an extra, in the same way */
const isExtra = (path: string) => path === "extra" || path.startsWith("extra/");
/** whose dialog, and what in it */
const extraOf = (path: string) => { const [, id = "", ...rest] = path.split("/"); return { id, rest: rest.join("/") }; };
const isOver = (path: string) => isCamera(path) || isExtra(path);
const TABS = ["", "rooms", "climate", "tech"] as const;
const TAB: Record<(typeof TABS)[number], Key> = { "": "home.tab.start", rooms: "home.tab.rooms", climate: "home.tab.climate", tech: "home.tab.tech" };
const MODE: Record<ModeName | "normal", IconName> = { normal: "home", holiday: "holiday", away: "away", guests: "guests", party: "party" };
colour(["--glow-a", "--glow-b", "--sky-a", "--sky-b"], "rgb(120 74 40)");
/** Behind the statement when no light is on: the light outside at this time of the day. */
const SKY: Record<string, [string, string]> = { early: ["#5d4a78", "#3d4a78"], waking: ["#b0705a", "#6a5a8c"], active: ["#a87c52", "#56749a"], day: ["#58789f", "#4b8791"], evening: ["#a8602f", "#7d4560"], winddown: ["#8a4a34", "#4a3870"], night: ["#33406f", "#262f58"] };

export class TarsHome extends LitElement {
  static properties = { home: { attribute: false }, states: { attribute: false }, visits: { attribute: false }, cameras: { attribute: false }, extras: { attribute: false }, desk: { attribute: false }, path: {}, wide: { state: true }, _sheet: { state: true }, _away: { state: true }, _leave: { state: true }, _told: { state: true }, _now: { state: true } };
  home!: Home;
  states: States = {};
  /** only for those who may invite */
  visits?: Visits;
  /** undefined: not known yet. null: there are none, or somebody may not see them */
  cameras?: Cameras | null;
  listen?: Listen;
  /** what people have built themselves */
  extras?: Engine;
  user?: Ctx["user"];
  /** "" · "rooms" · "climate" · "tech" · "room/<id>" · "camera" · "camera/<report>" */
  path = "";
  /** the page behind the dialog of the cameras, and the camera whose picture was tapped to open it */
  private under = "";
  private eye = "";
  /** the page that was in sight before, if another one has come */
  private turnedFrom?: string;
  call!: Call;
  ask!: Ctx["ask"];
  settings?: (page?: string) => void;
  /** opens the sidebar of Home Assistant, where it is hidden */
  menu?: () => void;
  wide = false;
  private _sheet: { is: "device"; id: string; from?: string } | { is: "air"; room: string; from?: string } | { is: "mode" } | { is: "messages" } | { is: "wake" } | { is: "evening" } | { is: "scenes"; room: string } | { is: "visits"; at: At } | { is: "offer" } | undefined;
  /** the sheet is on its way out */
  private _away = false;
  /** "Away" was chosen while guests are there: first the question whether they have left */
  private _leave = false;
  private _told?: { text: string; back?: () => unknown; going?: boolean };
  private _now = new Date();
  /** for administrators: fetches what a proposal of an AI is about */
  desk?: () => Promise<Desk>;
  private offers = new Offers(() => this.requestUpdate());
  private timer = 0;
  private minute = 0;
  private broad = matchMedia("(min-width: 900px)");
  private at = new Map<string, number>();
  private tab: (typeof TABS)[number] = "";
  private hand = new Hand((...a) => this.call(...a), () => this.requestUpdate(), () => { haptic(this, "failure"); this.tell(this.t("home.failed")); });
  private glide = new Glide(this);
  private news = new Lasting<HomeMessage>(this, 0);
  /** where the page that comes was touched, and in which direction it lies */
  private from?: DOMRect;
  private way = "";
  private pill?: DOMRect;
  private get t() { return say(this.home.language); }

  connectedCallback() {
    super.connectedCallback();
    this.wide = this.broad.matches; this.broad.addEventListener("change", this.turned);
    const tick = () => { this._now = new Date(); this.minute = window.setTimeout(tick, 60_050 - (Date.now() % 60_000)); };
    tick();
    this.addEventListener("click", this.felt); this.addEventListener("redraw", this.redraw);
  }
  private redraw = () => this.requestUpdate();
  private known?: Engine;
  /** the title of a dialog belongs to the extra as well */
  private redrawn = () => { if (isExtra(this.path)) this.requestUpdate(); };
  disconnectedCallback() { super.disconnectedCallback(); this.offers.leave(); this.meets(undefined); clearTimeout(this.minute); clearTimeout(this.timer); this.removeEventListener("click", this.felt); this.removeEventListener("redraw", this.redraw); this.broad.removeEventListener("change", this.turned); }
  private meets(engine?: Engine) {
    if (this.known === engine) return;
    this.known?.removeEventListener("change", this.redraw); this.known?.removeEventListener("draw", this.redrawn);
    this.known = engine;
    engine?.addEventListener("change", this.redraw); engine?.addEventListener("draw", this.redrawn);
  }
  private turned = () => { this.wide = this.broad.matches; };
  /** Whatever is pressed is felt: a switch a little more than a choice. */
  private felt = (e: Event) => {
    const on = e.composedPath().find((x): x is HTMLElement => x instanceof HTMLElement && x.matches("button"));
    if (on) haptic(this, on.matches('[role="switch"], .pw, .tone, .pri') ? "light" : "selection");
  };
  private tell(text: string, back?: () => unknown) {
    clearTimeout(this.timer);
    this._told = { text, back };
    this.timer = window.setTimeout(() => this.hush(), back ? 7000 : 4000);
  }
  private hush() {
    clearTimeout(this.timer);
    if (this._told) this._told = { ...this._told, going: true };
    this.timer = window.setTimeout(() => (this._told = undefined), 260);
  }
  private go(path: string, from?: Element) {
    // an extra closes its dialog
    if (path === "extra") path = this.page;
    if (path === this.path) return;
    if (!isOver(path)) this.from = from?.getBoundingClientRect() ?? this.from;
    this.at.set(this.page, this.scroller()?.scrollTop ?? 0);
    this.dispatchEvent(new CustomEvent<string>("go", { detail: path }));
  }
  private scroller() { return this.renderRoot.querySelector<HTMLElement>(this.wide ? ".right" : ".page"); }
  willUpdate(changed: Map<string, unknown>) {
    if (changed.has("home")) {
      liveIn(this.home.zone);
      for (const d of this.home.devices) if (d.kind === "cover") hears(d.entities.main, this.home.blinds[d.id], toldOf(this.states[d.entities.main]) ?? 0);
    }
    this.meets(this.extras);
    this.offers.follow(this.home.offer === "proposal", this.desk);
    // it was answered, here or by somebody else: nothing is left to read
    if (this._sheet?.is === "offer" && !this.offers.now?.store.proposal) { if (this.offers.answered === "no") { this.tell(this.t("review.declined")); this.offers.drop(); } if (this.offers.answered !== "yes") this.shut(); }
    if (changed.has("path")) {
      const last = changed.get("path") as string | undefined, at = (p: string) => (TABS as readonly string[]).indexOf(p);
      this._away = false;
      // the dialog of the cameras lies over a page: that one stays
      if (isOver(this.path)) { if (last !== undefined && !isOver(last)) this.under = last; this._sheet = undefined; } else this.eye = "";
      const was = last !== undefined && isOver(last) ? this.under : last, page = this.page;
      this.turnedFrom = was === page ? undefined : was;
      if (was !== page) {
        // the tabs lie beside each other, a room lies behind the card that leads to it
        this.way = was === undefined ? "" : at(was) >= 0 && at(page) >= 0 ? (at(page) > at(was) ? "ahead" : "behind") : at(was) >= 0 ? "in" : "out";
        this.pill = this.renderRoot.querySelector(".tabs [aria-selected=true] i")?.getBoundingClientRect();
        if (at(page) >= 0) this.tab = page as typeof this.tab;
      }
    }
    this.glide.expect(this._sheet?.is === "messages" ? this.home.messages.map((m) => `msg:${m.id}`) : []);
  }
  updated(changed: Map<string, unknown>) {
    const pill = this.renderRoot.querySelector<HTMLElement>(".tabs [aria-selected=true] i"), now = pill?.getBoundingClientRect(), old = this.pill;
    this.pill = undefined;
    if (pill && now && old && Math.abs(old.left - now.left) > 1) move(pill, [{ left: `${old.left - now.left}px`, width: `${old.width}px` }, { left: "0", width: `${now.width}px` }], { duration: 460 });
    // somebody may not see the cameras, or there are none: the address leads nowhere
    if ((this.cameras === null && isCamera(this.path)) || this.path === "extra") this.go("");
    const was = this.turnedFrom, page = this.page;
    this.turnedFrom = undefined;
    if (!changed.has("path") || was === undefined) return;
    // forward begins at the top, back is where one left off. Between the tabs of a phone the bar stays where it is.
    const tabs = (p: string) => (TABS as readonly string[]).includes(p), el = this.scroller();
    if (!el) return;
    if (tabs(was) && tabs(page)) { const bar = this.renderRoot.querySelector<HTMLElement>(".tabs"); if (!this.wide && bar) el.scrollTop = Math.min(el.scrollTop, bar.offsetTop - 8); else el.scrollTop = 0; }
    else el.scrollTop = tabs(page) ? (this.at.get(page) ?? 0) : 0;
    if (!tabs(page) || !tabs(was)) this.renderRoot.querySelector<HTMLElement>("h1")?.focus({ preventScroll: true });
  }
  private get page() { return isOver(this.path) ? this.under : this.path; }

  // ------------------------------------------------------------------ left

  private top(ctx: Ctx, room?: HomeRoom) {
    const { t, home, now, lang } = ctx, n = home.messages.length, day = dated(now, lang, { weekday: "long", day: "numeric", month: "long" });
    return html`<header>${room ? html`<button class="chip back" aria-label=${t("room.back")} @click=${() => this.go(this.tab)}>${icon("back", 18)}${t(TAB[this.tab])}</button>`
      : html`${this.menu ? html`<button class="round" aria-label=${t("home.menu")} @click=${this.menu}>${icon("menu")}</button>` : nothing}<span class="brand">TARS</span>`}
      <span class="when">${this.wide ? day : ""}${this.wide && home.day ? html`<br>${t(`phase.${home.day.phase}`)}` : nothing}</span>
      ${n ? html`<button class="round bell ${hotOf(home) ? "hot" : ""}" aria-label=${t(n === 1 ? "msg.1" : "msg.n", n)} @click=${() => (this._sheet = { is: "messages" })}>${icon("bell")}<i class="num">${n}</i></button>` : nothing}</header>`;
  }
  private mode(): ModeName | "normal" { const m = this.home.modes; return m.away?.on ? "away" : m.holiday?.on ? "holiday" : "normal"; }
  private statement(ctx: Ctx) {
    const { home, states, t, now, lang } = ctx, lit = home.rooms.map((r) => ({ r, n: roomNow(home, states, r).on })).filter((x) => x.n), n = lit.reduce((a, x) => a + x.n, 0), [h] = hourOf(now), mode = this.mode();
    const hot = hotOf(home);
    const count = t(n === 1 ? "home.light.1" : n ? "home.light.n" : "home.light.0", n), light = lit.length === 1 ? t("home.light.room", count, lit[0].r.name) : lit.length ? t("home.light.rooms", count, lit.length) : count;
    // what extras have to say: something urgent instead of the greeting, everything else below it
    const said = this.extras?.data.status ?? [], urgent = said.find((x) => x.urgent), calm = said.filter((x) => x !== urgent).map((x) => x.text);
    const empty = states["zone.home"]?.state === "0", say = hot ? hot.title || hot.message : urgent ? urgent.text : mode === "away" ? t("home.away") : t(h < 5 || h >= 22 ? "home.night" : h < 11 ? "home.morning" : h < 17 ? "home.day" : "home.evening");
    const line = hot?.title ? hot.message : mode === "away" && !n ? t(home.guard ? "home.away.sub" : "home.away.bye") : [light, ...(empty ? [t("home.nobody")] : []), ...calm].join(" · ");
    const day = dated(now, lang, { weekday: "long", day: "numeric", month: "long" }), modes = Object.keys(home.modes).length > 0 || !!home.day?.turned || !!home.day?.may, extra = (["guests", "party"] as const).filter((m) => home.modes[m]?.on);
    const lamps = home.rooms.flatMap((r) => lampsOf(home, r.id));
    return html`<div class="lead2 cascade"><p class="eye num">${this.wide ? hm(now, lang) : day}</p><h1 class=${say.length > 42 ? "long" : ""} tabindex="-1">${this.swap(say)}</h1><p class="line">${this.swap(line)}</p>
      <div class="acts ${hot ? "many" : ""}">${hot ? html`<button class="btn pri" @click=${() => (hot.report ? this.go(`camera/${hot.report}`) : (this._sheet = { is: "messages" }))}>${t("home.look")}</button>` : nothing}
        ${modes ? html`<button class="btn" aria-label=${t("mode.button", t(`mode.${mode}`))} @click=${() => (this._sheet = { is: "mode" })}>${icon(MODE[extra[0] && mode === "normal" ? extra[0] : mode], 18)}${t(`mode.${extra[0] && mode === "normal" ? extra[0] : mode}`)}</button>` : nothing}
        ${n ? html`<button class="btn ${hot ? "" : "pri"}" @click=${() => lightOff(ctx, lamps, t("home.alloff.done", count))}>${t("home.alloff")}</button>` : nothing}</div></div>`;
  }
  /** Words that change come into focus. */
  private swap(text: string) { return keyed(text, html`<span class="swap">${text}</span>`); }
  private roomLead(ctx: Ctx, room: HomeRoom) {
    const { t, home, states } = ctx, now = roomNow(home, states, room), lamps = lampsOf(home, room.id);
    const stay = home.guests?.find((g) => g.room === room.id), host = ctx.visits?.rooms.some((r) => r.id === room.id) ? html`<button class="btn" @click=${() => ctx.host!({ room: room.id })}>${icon("guests", 18)}${t(stay ? "guests.visit" : "guests.invite")}</button>` : nothing;
    const air = [now.temperature !== undefined ? degrees(ctx.lang, now.temperature) : "", now.humidity !== undefined ? percent(Math.round(now.humidity)) : "", stay ? t("guests.line", weekdayOf(stay.until, ctx.lang)) : ""].filter(Boolean);
    const mode = modesOf(home, room.id).find(modeOn);
    if (mode) return html`<div class="lead2 cascade"><p class="eye">${room.name}</p><h1 tabindex="-1">${this.swap(`${mode.name}.`)}</h1><p class="line num">${this.swap(`${upper(endOf(mode, t))}. ${t(mode.motion === "ignore" ? "rmode.still" : "rmode.comes")}`)}</p><div class="acts"><button class="btn pri" @click=${() => void switchMode(ctx, mode, false, this.redraw)}>${icon("check", 18)}${t("rmode.end", mode.name)}</button></div></div>`;
    return html`<div class="lead2 cascade"><p class="eye">${room.name}</p><h1 tabindex="-1">${this.swap(!lamps.length ? t("room.say.none") : now.on === 0 ? t("room.say.off") : t(now.on === 1 ? "room.say.1" : "room.say.n", now.on))}</h1>
      ${now.temperature !== undefined || now.humidity !== undefined ? html`<button class="line num to" aria-label=${`${t("home.tab.climate")}: ${air.join(", ")}`} @click=${() => ctx.air(room.id)}>${air.join(" · ")}${icon("chevron", 16)}</button>` : html`<p class="line num">${air.length ? air.join(" · ") : now.on && now.dims ? percent(now.level) : "\u00a0"}</p>`}
      ${now.reach ? html`<div class="acts">${lamps.some((d) => isLit(ctx, d)) ? html`<button class="btn" @click=${() => lightOff(ctx, lamps, t("room.off.done", room.name))}>${icon("power", 18)}${t("room.turnoff")}</button>` : html`<button class="btn pri" @click=${() => void switchRooms(ctx, lamps, true)}>${icon("power", 18)}${t("room.turnon")}</button>`}${host}</div>` : host === nothing ? nothing : html`<div class="acts">${host}</div>`}</div>`;
  }
  private next(ctx: Ctx) {
    // what extras bring along is always there, the day fills up what is left of four
    const own = (this.extras?.data.next ?? []).filter((x) => Date.parse(x.at) > ctx.now.getTime()).sort((a, b) => Date.parse(a.at) - Date.parse(b.at)).slice(0, 2), day = (ctx.home.day?.next ?? []).slice(0, 4 - own.length).map((x) => ({ at: x.at, text: ctx.t(`phase.${x.phase}`) }));
    const list = [...own, ...day].sort((a, b) => Date.parse(a.at) - Date.parse(b.at));
    return list.length ? html`<div class="next"><h2 class="lab">${ctx.t("home.next")}</h2><ol>${list.map((x) => html`<li><b class="num">${hm(x.at, ctx.lang)}</b><span>${x.text}</span></li>`)}</ol></div>` : nothing;
  }

  // ------------------------------------------------------------------ sheets

  private modes(ctx: Ctx) {
    const { t, home, hand } = ctx, now = this.mode(), set = (m: ModeName, on: boolean) => (home.modes[m] && home.modes[m]!.on !== on ? hand.do(`switch.turn_${on ? "on" : "off"}`, [home.modes[m]!.entity]) : undefined), main = (["holiday", "away"] as const).filter((m) => home.modes[m]), also = (["guests", "party"] as const).filter((m) => home.modes[m]);
    const visit = !!home.guests?.length, gone = !!home.modes.away?.on, choose = async (m: typeof now, sure = false) => { this._leave = m === "away" && now !== "away" && visit && !sure; if (this._leave) { haptic(this, "selection"); return; } for (const x of main) if (x !== m) await set(x, false); if (m !== "normal") await set(m, true); };
    return html`<tars-sheet .heading=${t("mode.sheet")} .sub=${t("mode.sheet.sub")} .label=${t("nav.close")} @leaving=${this.leaving} @close=${this.shut}><div class="stack">
      ${main.length ? html`<div class="stack" role="radiogroup">${(["normal", ...main] as const).map((m) => html`<button class="r pick" role="radio" aria-checked=${now === m} @click=${() => void choose(m)}><span class="disc">${icon(MODE[m])}</span><span class="t"><b>${t(`mode.${m}`)}</b><small>${t(`mode.${m}.sub`)}</small></span></button>`)}</div>` : nothing}
      ${this._leave ? html`<section class="card leave" role="alert"><p><b>${t("leave.title")}</b><small>${t("leave.sub")}</small></p><div class="acts"><button class="btn" @click=${() => (this._leave = false)}>${t("leave.no")}</button><button class="btn pri" @click=${() => void choose("away", true)}>${t("leave.yes")}</button></div></section>` : nothing}
      ${also.length ? html`${main.length ? html`<h3 class="lab gap">${t("mode.also")}</h3>` : nothing}${also.map((m) => html`<button class="r" role="switch" aria-checked=${home.modes[m]!.on} ?disabled=${m === "guests" && gone} @click=${() => void set(m, !home.modes[m]!.on)}><span class="disc ${home.modes[m]!.on ? "on" : ""}">${icon(MODE[m])}</span><span class="t"><b>${t(`mode.${m}`)}</b><small>${t(m === "guests" && gone ? "mode.guests.away" : `mode.${m}.sub`)}</small></span><i class="sw"></i></button>`)}` : nothing}
      ${this.turning(ctx)}${ctx.visits ? this.inviting(ctx, ctx.visits) : nothing}</div></tars-sheet>`;
  }
  /** The night, or the day, begins before its time. Only today, and with the same tap it goes on as planned. */
  private turning({ t, home, ask, told }: Ctx) {
    const { turned, may } = home.day ?? {}, to = turned ?? may;
    if (!to) return nothing;
    return html`<h3 class="lab gap">${t("turn.today")}</h3><button class="r" role="switch" aria-checked=${!!turned} @click=${() => { haptic(this, "selection"); void ask({ type: "tars/home/day", to: turned ? "plan" : to }).catch(() => told(t("home.failed"))); }}><span class="disc ${turned ? "on" : ""}">${icon(to === "night" ? "night" : "active")}</span><span class="t"><b>${t(turned ? `turn.${to}.on` : `turn.${to}`)}</b><small>${t(turned ? `turn.${to}.back` : `turn.${to}.sub`)}</small></span><i class="sw"></i></button>`;
  }
  private inviting(ctx: Ctx, v: Visits) {
    const { t, lang } = ctx, names = v.visits.flatMap((x) => x.people.map((p) => p.name));
    return html`<button class="r" @click=${() => ctx.host?.({})}><span class="disc ${names.length ? "on" : ""}">${icon("code")}</span><span class="t"><b>${names.length ? t(names.length === 1 ? "guests.here" : "guests.here.n", listOf(names, lang)) : t("guests.invite")}</b><small>${t(names.length ? "feature.guests" : "guests.invite.sub")}</small></span>${icon("chevron", 18)}</button>`;
  }
  private messages(ctx: Ctx) {
    const { t, home } = ctx, all = this.news.of(home.messages).sort((a, b) => Date.parse(b.item.at) - Date.parse(a.item.at));
    return html`<tars-sheet .heading=${t("msg.title")} .label=${t("nav.close")} @leaving=${this.leaving} @close=${this.shut}><div class="stack">${all.length ? repeat(all, (x) => x.item.id, ({ item: m, going }) => messageCard(ctx, m, going, () => void dismiss(ctx, [m.id]))) : html`<p class="note">${t("msg.none")}</p>`}
      ${home.messages.length > 1 ? html`<button class="btn" @click=${() => void dismiss(ctx, home.messages.map((m) => m.id))}>${t("msg.all")}</button>` : nothing}</div></tars-sheet>`;
  }
  private accepted = () => { this.tell(this.t("review.done"), this.offers.undoable()); };
  private leaving = () => { this._away = true; };
  private shut = () => { this._sheet = undefined; this._away = this._leave = false; };
  /** A camera has no switches: whoever taps it looks. */
  private show(id: string) {
    const d = deviceOf(this.home, id), camera = d && this.cameras?.cameras.find((c) => c.id === d.id || c.entity === d.entities.main);
    if (camera) { this.look(camera.id); return; }
    this._sheet = { is: "device", id, ...(this._sheet?.is === "air" ? { from: this._sheet.room } : {}) };
  }
  private look(camera: string) { this.eye = camera; this.go("camera"); }
  private cameraDialog(ctx: Ctx) {
    if (!isCamera(this.path) || !this.cameras) return nothing;
    return html`<tars-reports .ctx=${ctx} .report=${this.path.slice(7)} .eye=${this.eye} @leaving=${this.leaving} @close=${() => this.go(this.under)}></tars-reports>`;
  }
  private extraDialog(ctx: Ctx) {
    const { id, rest } = extraOf(this.path), d = isExtra(this.path) ? dialogOf(ctx, id, rest) : undefined;
    return d ? html`<tars-sheet ?wide=${d.wide} .heading=${d.title} .sub=${d.sub} .label=${ctx.t("nav.close")} @leaving=${this.leaving} @close=${() => this.go(this.under)}>${d.side ? html`<tars-extra slot="side" .ctx=${ctx} .extra=${id} .path=${rest} place="side"></tars-extra>` : nothing}<tars-extra .ctx=${ctx} .extra=${id} .path=${rest} place="dialog"></tars-extra></tars-sheet>` : nothing;
  }
  private sheet(ctx: Ctx) {
    const s = this._sheet;
    if (!s) return nothing;
    if (s.is === "mode") return this.modes(ctx);
    if (s.is === "messages") return this.messages(ctx);
    if (s.is === "offer") return ctx.desk ? html`<tars-sheet .heading=${ctx.t("review.title")} .label=${ctx.t("nav.close")} @leaving=${this.leaving} @close=${this.shut}><tars-ai sheet .store=${ctx.desk.store} .ai=${ctx.desk.ai} @next=${() => { this.accepted(); this.shut(); }}></tars-ai></tars-sheet>` : nothing;
    if (s.is === "wake") return ctx.home.wake ? html`<tars-sheet .heading=${ctx.t("wake.title")} .sub=${ctx.home.rooms.find((r) => r.id === ctx.home.wake!.room)?.name ?? ""} .label=${ctx.t("nav.close")} @leaving=${this.leaving} @close=${this.shut}><tars-wake .ctx=${ctx}></tars-wake></tars-sheet>` : nothing;
    if (s.is === "evening") return ctx.home.evening?.length ? html`<tars-sheet .heading=${ctx.t("eve.title")} .label=${ctx.t("nav.close")} @leaving=${this.leaving} @close=${this.shut}><tars-evening .ctx=${ctx}></tars-evening></tars-sheet>` : nothing;
    if (s.is === "scenes") return html`<tars-scenes .ctx=${ctx} .room=${s.room} @leaving=${this.leaving} @close=${this.shut}></tars-scenes>`;
    if (s.is === "visits") return ctx.visits ? html`<tars-visits .ctx=${ctx} .at=${s.at} @leaving=${this.leaving} @close=${this.shut}></tars-visits>` : nothing;
    // from the air of a room to outside or to a sensor, and back again
    if (s.is === "air") { const [heading, sub] = airHead(ctx, s.room); return html`<tars-sheet .heading=${heading} .sub=${sub} .label=${ctx.t("nav.close")} .back=${s.from === undefined ? "" : ctx.t("nav.back")} @back=${() => (this._sheet = { is: "air", room: s.from! })} @leaving=${this.leaving} @close=${this.shut}><tars-air .ctx=${ctx} .room=${s.room}></tars-air></tars-sheet>`; }
    const d = deviceOf(ctx.home, s.id);
    return d ? html`<tars-sheet .heading=${d.name} .sub=${d.kind === "cover" ? ctx.home.rooms.find((r) => r.id === d.room)?.name ?? "" : deviceSub(ctx, d.id)} .label=${ctx.t("nav.close")} .back=${s.from === undefined ? "" : ctx.t("nav.back")} @back=${() => (this._sheet = { is: "air", room: s.from! })} @leaving=${this.leaving} @close=${this.shut}><tars-device .ctx=${ctx} .device=${d.id}></tars-device></tars-sheet>` : nothing;
  }

  render() {
    // the line of a running moment begins when the page first hears of it, not when the room is opened
    for (const m of this.home.moments) if (m.until) began(m);
    const home = this.home, states = this.hand.over(this.states), t = this.t, page = this.page, room = page.startsWith("room/") ? home.rooms.find((r) => r.id === page.slice(5)) : undefined, dialog = (isCamera(this.path) && !!this.cameras) || (isExtra(this.path) && !!this.extras?.one(extraOf(this.path).id)?.dialog);
    const ctx: Ctx = { home, states, hand: this.hand, t, lang: home.language, now: this._now, go: (p, from) => this.go(p, from), show: (id) => this.show(id), today: (is) => (this._sheet = { is }), desk: this.offers.now, offer: () => (this._sheet = { is: "offer" }), said: this.accepted, scenes: (r) => (this._sheet = { is: "scenes", room: r }), air: (r) => (this._sheet = { is: "air", room: r, ...(this._sheet?.is === "air" ? { from: this._sheet.room } : {}) }), told: (text, back) => this.tell(text, back), ask: this.ask, settings: this.settings, visits: this.visits, host: this.visits ? (at) => (this._sheet = { is: "visits", at }) : undefined, cameras: this.cameras, listen: this.listen, extras: this.extras, user: this.user, look: (camera) => this.look(camera) };
    const lamps = (room ? lampsOf(home, room.id) : home.devices.filter((d) => d.light)).map((d) => lampNow(d, states)).filter((l) => l.on), lit = [...new Set(lamps.flatMap((l) => l.colors))], look = room ? undefined : lookOf(home, states, this._now), sky = look ? OUTSIDE[look.sky] : SKY[home.day?.phase ?? "day"], light = lit.length ? [lit[0], lit[Math.floor(lit.length / 2)] ?? lit[0]] : sky;
    const tabs = TABS.filter((x) => x !== "climate" || home.devices.some((d) => d.kind === "climate" || d.entities.temperature || d.entities.humidity)), told = this._told;
    // the brighter the light in the room, the brighter behind the words
    const bright = lamps.length ? .26 + .34 * (lamps.reduce((a, l) => a + l.level, 0) / lamps.length / 100) : .46, box = this.from && this.renderRoot.querySelector(".right")?.getBoundingClientRect();
    const spot = box ? `--ox:${Math.round(this.from!.left + this.from!.width / 2 - box.left)}px;--oy:${Math.round(this.from!.top + this.from!.height / 2 - Math.max(0, box.top))}px` : "";
    const view = room ? html`<tars-room .ctx=${ctx} .room=${room}></tars-room>` : this.tab === "rooms" ? html`<tars-rooms .ctx=${ctx}></tars-rooms>` : this.tab === "climate" ? html`<tars-climate .ctx=${ctx}></tars-climate>` : this.tab === "tech" ? html`<tars-tech .ctx=${ctx}></tars-tech>` : html`<tars-overview .ctx=${ctx}></tars-overview>`;
    // a lamp is much brighter than a sky at night
    const air = light.map((c) => (lit.length ? `color-mix(in oklab, ${c} 58%, #16120f)` : c));
    return html`<div class="page ${room ? "inroom" : look ? "pic" : ""} ${(this._sheet || dialog) && !this._away ? "recede" : ""}" style="--glow-a:${light[0]};--glow-b:${light[1]};--bright:${bright.toFixed(2)};${look ? `--sky-a:${air[0]};--sky-b:${air[1]};` : ""}${spot}" ?inert=${!!this._sheet || dialog}>
        <aside class="left"><div class="glow" aria-hidden="true"></div>${look ? html`<tars-scenery .look=${look}></tars-scenery>` : nothing}${this.top(ctx, room)}${keyed(room?.id ?? "", room ? this.roomLead(ctx, room) : this.statement(ctx))}${room ? nothing : this.next(ctx)}</aside>
        <main class="right" @lift=${(e: CustomEvent<number>) => this.scroller()?.scrollBy({ top: e.detail, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" })}>${room ? nothing : html`<nav class="tabs" role="tablist" aria-label=${t("home.tab")}>${tabs.map((x) => html`<button role="tab" aria-selected=${this.tab === x} @click=${() => this.go(x)}><i></i>${t(TAB[x])}</button>`)}</nav>`}
          ${keyed(room ? page : this.tab, html`<div class="view ${this.way}">${view}</div>`)}</main></div>
      ${this.sheet(ctx)}${this.cameraDialog(ctx)}${this.extraDialog(ctx)}${repeat(this.extras?.data.extras.filter((e) => e.main) ?? [], (e) => e.id, (e) => html`<tars-extra hidden .ctx=${ctx} .extra=${e.id} place="start"></tars-extra>`)}
      <div class="told" role="status">${told ? html`<p class="${told.back ? "" : "plain"} ${told.going ? "going" : ""}"><span>${told.text}</span>${told.back ? html`<button class="btn small" @click=${() => { void told.back!(); this.hush(); }}>${t("nav.undo")}</button>` : nothing}</p>` : nothing}</div>`;
  }
  static styles = [style, messageStyle, motion, css`
    tars-ai { --bg: var(--sheet); }
    :host { position: absolute; inset: 0; display: block; background: var(--bg); --side: 16px; }
    .page { position: absolute; inset: 0; overflow-y: auto; overflow-x: hidden; display: flex; flex-direction: column; transition: --glow-a 1.4s, --glow-b 1.4s, --sky-a 1.4s, --sky-b 1.4s; } .swap { display: inline-block; animation: focus .5s var(--out); }
    .left { position: relative; padding: calc(10px + env(safe-area-inset-top)) var(--side) 6px; display: grid; gap: 14px; isolation: isolate; }
    /* two lights that fall on the wall from outside. No edge, and nothing that looks like a circle */
    .glow { position: absolute; z-index: -1; inset: 0 0 -90px; overflow: hidden; pointer-events: none; mask: linear-gradient(#000 35%, transparent); } .glow::before, .glow::after { content: ""; position: absolute; opacity: var(--bright); transition: opacity 1.4s; animation: drift 23s ease-in-out infinite alternate; will-change: transform; }
    .glow::before { left: -70%; top: -75%; width: 190%; height: 170%; background: ${glow("--glow-a")}; } .glow::after { right: -95%; top: -40%; width: 170%; height: 150%; background: ${glow("--glow-b")}; animation-duration: 31s; animation-direction: alternate-reverse; }
    .left::after { content: ""; position: absolute; z-index: -1; inset: 0; pointer-events: none; opacity: .07; background: ${grain}; }
    @keyframes drift { from { transform: translate(-3%, -2%) scale(.96); } to { transform: translate(6%, 5%) scale(1.08); } }
    /* a cover picture fills the place to its edges and runs out into the page. The words stand below it, the way back above */
    .pic { container-type: inline-size; } tars-scenery { position: absolute; z-index: -1; left: 0; right: 0; top: 0; }
    header { display: flex; align-items: center; gap: 10px; min-height: 44px; } .brand { font-weight: 500; letter-spacing: .14em; } header .round, .back { background: rgba(255, 255, 255, .1); } .when { flex: 1; text-align: right; font-size: 12.5px; line-height: 1.35; color: var(--dim); } .back { padding: 0 18px 0 12px; }
    .bell { position: relative; } .bell i { position: absolute; top: -3px; right: -3px; min-width: 20px; height: 20px; padding: 0 5px; border-radius: 10px; background: var(--text); color: var(--ink); font: 600 12px/20px "Geist Variable", sans-serif; text-align: center; } .bell.hot i { background: var(--amber); }
    .lead2 { display: grid; gap: 6px; padding: 10px 4px 4px; } .eye { color: var(--dim); font-size: 14.5px; } h1 { font-size: clamp(38px, 4.2vw, 60px); font-weight: 420; letter-spacing: -.045em; line-height: 1.03; text-wrap: balance; overflow-wrap: break-word; outline: none !important; } h1.long { font-size: clamp(27px, 2.8vw, 38px); letter-spacing: -.03em; line-height: 1.12; } .line { font-size: 15.5px; color: var(--dim); text-wrap: pretty; } .line.to { position: relative; justify-self: start; display: inline-flex; align-items: center; gap: 4px; text-align: left; } .line.to::after { content: ""; position: absolute; inset: -11px -10px; }
    .acts { display: flex; gap: 8px; margin: 12px -4px 0; } .acts .btn { flex: 1; min-height: 46px; padding: 0 12px; font-size: 14.5px; line-height: 1.15; } .many { flex-wrap: wrap; } .many .btn { font-size: 13.5px; padding: 0 10px; gap: 7px; white-space: nowrap; } .acts .btn:not(.pri) { background: rgba(255, 255, 255, .12); } .acts .btn:only-child { flex: none; width: auto; padding: 0 24px; }
    .next { padding: 6px 4px; } .next .lab { display: none; } .next ol { display: grid; grid-auto-flow: column; grid-auto-columns: auto; gap: 8px; border-top: 1px solid var(--line); padding-top: 12px; } .next b { display: block; font-weight: 500; font-size: 15.5px; line-height: 1.25; } .next span { display: block; font-size: 12.5px; line-height: 1.25; color: var(--dim); overflow-wrap: anywhere; hyphens: auto; }
    .right { flex: 1; display: flex; flex-direction: column; gap: 18px; padding: 12px var(--side) 0; } .view { flex: 1; display: flex; flex-direction: column; transform-origin: var(--ox, 50%) var(--oy, 120px); animation: open .56s var(--out) backwards; } @keyframes open { from { opacity: 0; transform: translateX(var(--dx, 0)) scale(var(--ds, 1)); } } .view.ahead { --dx: 44px; } .view.behind { --dx: -44px; } .view.in { --ds: .9; } .view.out { --ds: 1.05; } .view > * { flex: 1; } .page:not(.inroom) .view { padding-bottom: calc(40px + env(safe-area-inset-bottom)); }
    .tabs { position: sticky; top: calc(8px + env(safe-area-inset-top)); z-index: 4; display: flex; padding: 4px; border-radius: 26px; background: #33312d; box-shadow: var(--edge), 0 8px 24px rgba(0, 0, 0, .28); } .tabs button { flex: 1 1 auto; min-height: 40px; padding: 0 8px; border-radius: 22px; position: relative; z-index: 1; isolation: isolate; text-align: center; font-size: 13.5px; transition: color .3s, transform .5s var(--spring); } .tabs button:active { transform: scale(.95); transition-duration: .3s, .12s; } .tabs i { display: none; position: absolute; z-index: -1; inset: 0 auto 0 0; width: 100%; border-radius: 22px; background: var(--text); } .tabs [aria-selected="true"] i { display: block; } .tabs [aria-selected="true"] { color: var(--ink); font-weight: 500; z-index: 0; }
    @media (max-width: 350px) { .tabs button { padding: 0 5px; font-size: 12.5px; } }
    .pick[aria-checked="true"] { background: var(--text); color: var(--ink); } .pick[aria-checked="true"] small { color: rgba(20, 19, 17, .7); } .pick[aria-checked="true"] .disc { background: rgba(20, 19, 17, .1); } .gap { margin: 14px 0 2px; } .leave { display: grid; gap: 14px; padding: 18px; border-radius: 22px; background: var(--amber-bg); animation: pop .5s var(--spring) backwards; } .leave b { display: block; font-weight: 500; font-size: 16px; } .leave small { display: block; margin-top: 4px; font-size: 13.5px; line-height: 1.4; color: var(--dim); } .leave .acts { margin: 0; } .r:disabled { opacity: .5; }
    .told { position: absolute; z-index: 40; left: 0; right: 0; bottom: calc(18px + env(safe-area-inset-bottom)); display: grid; justify-items: center; padding: 0 16px; pointer-events: none; } .told p { pointer-events: auto; display: flex; align-items: center; gap: 14px; max-width: 520px; padding: 8px 8px 8px 20px; border-radius: 28px; background: #45423c; box-shadow: var(--edge), 0 14px 40px rgba(0, 0, 0, .5); line-height: 1.3; animation: pop .55s var(--spring) backwards; transition: opacity .24s, transform .26s; } .told p.going { opacity: 0; transform: translateY(14px) scale(.97); } @keyframes pop { from { opacity: 0; transform: translateY(26px) scale(.94); } } .told p.plain { padding: 14px 22px; } .told .btn { background: rgba(255, 255, 255, .14); flex: none; }
    @media (max-width: 899px) { .page { transition: --glow-a 1.4s, --glow-b 1.4s, --sky-a 1.4s, --sky-b 1.4s, transform .56s var(--out), border-radius .56s; transform-origin: 50% 30%; } .page.recede { transform: scale(.955); border-radius: 26px; }
      .inroom ~ .told { bottom: calc(206px + env(safe-area-inset-bottom)); }
      .pic .left { --tall: min(66cqw, 46dvh); } .pic .glow { display: none; } .pic tars-scenery { height: var(--tall); } .pic .lead2 { margin-top: calc(var(--tall) * .84 - 82px); } .pic .right { position: relative; z-index: 1; }
      @container (min-width: 560px) { .pic .left { --tall: min(42cqw, 46dvh); } .pic .lead2 { margin-top: calc(var(--tall) * .86 - 88px); } } }
    @media (min-width: 900px) {
      :host { --side: 32px; --ground: #232120; } .page { display: grid; grid-template-columns: max(clamp(340px, 34%, 520px), min(27%, 660px)) minmax(0, 1fr); overflow: hidden; }
      .left { grid-template-rows: auto 1fr auto; padding: 28px 32px 34px 38px; overflow: hidden auto; } .glow { inset: 0; mask: linear-gradient(90deg, #000 35%, rgba(0, 0, 0, .82) 62%, rgba(0, 0, 0, .4)); } .glow::before { left: -120%; top: -78%; width: 330%; height: 150%; } .glow::after { right: auto; left: -190%; top: auto; bottom: -72%; width: 340%; height: 130%; }
      .lead2 { align-self: center; gap: 12px; padding: 0 0 5vh; } .eye { font-size: 16px; } .line { font-size: 16px; } .many .btn { font-size: 14.5px; } .acts { flex-wrap: wrap; gap: 10px; margin: 16px 0 0; } .acts .btn { flex: none; width: auto; min-height: 50px; padding: 0 22px; }
      .next { padding: 0; } .next .lab { display: block; } .next ol { border: 0; padding: 0; }
      .right { background: var(--ground); overflow: hidden auto; padding: 28px 36px 0; gap: 22px; --side: 36px; } .tabs { top: 0; align-self: flex-start; } .tabs button { padding: 0 20px; } .told { left: 34%; } .inroom ~ .told { bottom: 122px; }
    }
    @media (min-width: 900px) { .pic .left { grid-template-rows: auto minmax(min-content, 1fr) minmax(0, 36%) auto; gap: 0; } .pic .lead2 { padding: 0; } .pic .next { grid-row: 4; } .pic tars-scenery { bottom: 0; } }
    @media (min-width: 900px) and (max-height: 640px) { .next { display: none; } }
  `];
}
if (!customElements.get("tars-home")) customElements.define("tars-home", TarsHome);
