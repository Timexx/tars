// Design preview: the real assistant and settings with a played Home Assistant around them.
import type { Paired } from "../src/core/bridge";
import { calm, playAi, proposed, spare } from "./ai";
import { played } from "./report";
import "@fontsource-variable/geist/wght.css";
import { LitElement, css, html, nothing } from "lit";
import { fitting } from "../src/core/compose";
import { PICTURES, knownRooms, suggest, type Lang, type Settings } from "../src/core/model";
import { Store } from "../src/core/store";
import { say } from "../src/core/texts";
import "../src/setup/setup";
import "../src/setup/settings";
import type { Actions } from "../src/setup/page";
import { icon, type IconName } from "../src/ui/icons";
import { style } from "../src/ui/style";
import "../src/home/home";
import "./scenery";
import "./guest";
import type { Wish } from "./cameras";
import { inventory, type HomeId } from "./homes";
import { engineOf, load } from "./extras";
import { extraActions } from "../src/extras/viewer";
import type { Engine } from "../src/extras/engine";
import { World, furnish } from "./world";

type View = "start" | "setup" | "ha" | "home" | "settings" | "guest";
const W = {
  title: ["Setting up TARS", "TARS einrichten"], sub: ["Draft 1, to click through", "Entwurf 1 zum Durchklicken"],
  lead: ["Everything here is invented: homes, names and devices. Nothing is really switched.", "Alles hier ist erfunden: Wohnungen, Namen und Geräte. Es wird nichts wirklich geschaltet."],
  flat: ["Small flat", "Kleine Wohnung"], flatSub: ["5 rooms, 19 devices, one automation that gets in the way", "5 Räume, 19 Geräte, eine Automation funkt dazwischen"],
  house: ["House with garden", "Haus mit Garten"], houseSub: ["9 rooms on two floors, 40 devices", "9 Räume auf zwei Etagen, 40 Geräte"],
  empty: ["Home without rooms", "Zuhause ohne Räume"], emptySub: ["Home Assistant is brand new, everything is created here", "Home Assistant ist ganz neu, alles wird hier angelegt"],
  live: ["Straight into the home", "Direkt ins Zuhause"], liveSub: ["The everyday page, after the setup", "Die Seite für jeden Tag, nach der Einrichtung"],
  settings: ["Straight to the settings", "Direkt zu den Einstellungen"], settingsSub: ["The way back later, without AI", "Der Weg für später, ohne KI"],
  guest: ["The phone of a guest", "Das Handy eines Gastes"], guestSub: ["Arriving, evening, waking and goodbye", "Ankommen, Abend, Wecken und Abschied"],
  overview: ["Overview", "Übersicht"], energy: ["Energy", "Energie"], hasettings: ["Settings", "Einstellungen"], store: ["Apps", "Apps"], setup: ["Set up TARS", "TARS einrichten"], notice: ["Continue setting up TARS", "Einrichtung von TARS fortsetzen"], played: ["This is a played Home Assistant page.", "Das ist eine nachgestellte Seite von Home Assistant."],
} as const;

class Preview extends LitElement {
  static properties = { view: { state: true }, lang: { state: true } };
  view: View = "start";
  lang: Lang = navigator.language.startsWith("en") ? "en" : "de";
  private store!: Store;
  private home: HomeId | "empty" = "flat";
  private bridge = false;
  private world?: World;
  private engine?: Engine;
  private path = "";
  private playing() { return new World(this.home === "empty" ? "flat" : this.home, this.lang, this.store.s, (new URLSearchParams(location.search).get("cameras") ?? "") as Wish, new URLSearchParams(location.search).get("extras") === "own"); }
  /** The home as it was set up, with devices that answer. */
  private enter(trouble = false) {
    this.world?.stop();
    const q = new URLSearchParams(location.search), picture = PICTURES.find((p) => p === q.get("picture"));
    if (picture) this.store.s.look = { picture, animals: q.get("animals") !== "off" };
    this.world = this.playing();
    // ?extras: what people have built themselves, one of them with a mistake. ?extras=own: what you are building right now
    this.engine = q.has("extras") ? engineOf(this.world.shelf) : undefined;
    if (trouble) this.world.trouble();
    if (q.has("scenes")) this.world.many(Number(q.get("scenes")));
    this.world.addEventListener("change", () => this.requestUpdate()); this.world.play();
    // ?guests: somebody is here already
    const spare = this.store.s.options.guests.rooms[0];
    if (spare && q.has("guests")) this.world.hosts.begin(spare, ["Robin", "Kim"]);
    // ?away: nobody is at home, TARS is watching
    if (q.has("away")) this.world.away();
    this.view = "home"; this.requestUpdate();
  }
  private w(k: keyof typeof W) { return W[k][(this.store && this.view !== "start" && this.view !== "guest" ? this.store.s.language : this.lang) === "de" ? 1 : 0]; }

  private begin(home: HomeId | "empty", view: View = "setup") {
    this.home = home;
    this.bridge = false;
    const inv = inventory(home, this.lang);
    const s = suggest(inv, this.lang);
    // straight into the home: with everything it can do by itself
    if (view === "home" || view === "settings") for (const f of ["evening", "follow", "wake", "simulation", "guard", "choreo", "camera"] as const) s.features[f] = true;
    const spare = s.rooms.find((r) => /study|arbeits|gäste|guest/i.test(`${r.id} ${r.name}`));
    if (view === "home" && spare) { s.features.guests = true; s.options.guests.rooms = [spare.id]; s.options.guests.shared = s.rooms.filter((r) => r !== spare && /living|kitchen|wohn|küche/i.test(`${r.id} ${r.name}`)).map((r) => r.id); }
    if (view === "settings" && home !== "empty") furnish(home, inv, s, this.lang);
    this.store = new Store(inv, s, { page: "language", done: false }, (x) => this.saved(x));
    this.store.front = { on: false, asked: view === "settings" };
    this.store.hears(null, { entrance: "closed", ours: false });
    if (view === "home") this.enter(); else this.view = view;
    this.requestUpdate();
  }
  /** The invented names follow the language, as they would in Home Assistant itself. */
  private saved(s: Settings) {
    if (this.world?.eyes.now?.keep) this.world.ask({ type: "tars/camera/keep", months: s.options.camera.months });
    if (s.language === this.lang) return;
    const old = inventory(this.home, this.lang, this.bridge), fresh = inventory(this.home, s.language, this.bridge), rooms = (x: typeof old) => knownRooms(x);
    this.lang = s.language;
    const put = (list: { id: string; name: string }[], a: { id: string; name: string }[], b: { id: string; name: string }[]) => { for (const x of list) { const i = a.findIndex((y) => y.id === x.id); if (i >= 0 && x.name === a[i].name) x.name = b[i].name; } };
    put(this.store.inv.devices, old.devices, fresh.devices); this.store.inv.found = fresh.found; this.store.inv.learned = fresh.learned;
    put(this.store.inv.groups, old.groups, fresh.groups); put(s.rooms, rooms(old), rooms(fresh)); put(s.floors, old.floors, fresh.floors);
    for (const r of s.rooms) for (const g of r.groups) { const i = old.groups.findIndex((x) => g.id.startsWith(x.id)); if (i >= 0 && g.name === old.groups[i].name) g.name = fresh.groups[i].name; }
  }
  private act: Actions = {
    blink: () => {},
    ai: playAi(() => this.store),
    pairBridge: (left) => {
      let end!: (how: Paired) => void, seconds = 30;
      const done = new Promise<Paired>((r) => (end = r)), clock = setInterval(() => { if (--seconds > 0) left(seconds); else stop("late"); }, 1000), stop = (how: Paired) => { clearInterval(clock); end(how); };
      return { done, cancel: () => stop("off"), press: () => {
        // the invented bridge brings its lamps and rooms along
        if (!this.store.inv.hue) { this.bridge = true; Object.assign(this.store.inv, inventory(this.home, this.store.s.language, true)); }
        stop("paired");
      } };
    },
    unpairBridge: async () => true,
    front: async (on) => { this.store.opens({ on, asked: true }); return true; },
    live: {
      play: async () => true, back: async () => true,
      look: async (lamps) => Object.fromEntries(lamps.map((l, i) => { const can = this.store.inv.devices.find((d) => d.id === l)?.can; return [l, fitting(i % 3 === 0 ? { bri: 45, rgb: [255, 140, 58] } : { bri: 30 + i * 6, kelvin: 2400 }, can)]; })),
    },
    mode: { play: async () => true, back: async () => true },
    extras: extraActions(() => ({
      sendMessagePromise: (m: { type: string }) => (this.world ??= this.playing()).ask(m),
      subscribeMessage: (heard: (x: never) => void, m: { type: string }) => { const w = (this.world ??= this.playing()); if (m.type === "tars/home") { heard(w.home as never); return Promise.resolve(() => Promise.resolve()); } return w.listen(heard, m); },
    }) as never, () => (this.world ??= this.playing()).states, () => ({ name: "Robin", admin: true }), () => this.store.s.language, load),
    report: async () => played(this.store),
    lux: (entity) => (entity.includes("kitchen") ? 120 : 38) + Math.round(5 * Math.sin(Date.now() / 9000)),
    // &lost: the sound of a camera can't be taken out
    space: async () => { const { now } = (this.world ??= this.playing()).eyes; if (!now?.keep) throw new Error("Unknown command"); return { ...now.keep, lost: new URLSearchParams(location.search).has("lost") ? now.cameras.slice(0, 1).map((c) => c.name) : [] }; },
    older: async (months) => (await (this.world ??= this.playing()).ask<{ count: number }>({ type: "tars/camera/older", months })).count,
    tryCameras: () => new Promise((r) => setTimeout(r, 500)),
    testMessage: () => new Promise((r) => setTimeout(() => r(true), 500)),
    open: () => { this.view = "ha"; },
    leave: () => { this.view = "ha"; },
  };

  /** For looking at one place directly: ?home=house&lang=en&path=room/kitchen&trouble
   *  and with cameras: &path=camera or camera/report_1, &away, &cameras=empty|many|one|none|viewer */
  connectedCallback() {
    super.connectedCallback();
    const q = new URLSearchParams(location.search), home = q.get("home") as HomeId | null;
    if (q.get("lang")) this.lang = q.get("lang") as Lang;
    if (!home) return;
    this.path = q.get("path") ?? "";
    this.begin(home, q.get("view") === "settings" ? "settings" : "home"); if (q.has("trouble")) this.enter(true);
    // &page=moments&moment=arrive_living_room opens a page of the settings
    // &picture=forest&animals=off&sky=dark&snow=now: a cover picture, see world.ts for the sky
    // &proposal: an AI has suggested something already, &proposal=small something that needs no second look
    // &whole: it may also see and set people, guests and cameras
    if (q.has("whole")) this.store.hears(this.store.proposal, { ...this.store.ai, whole: true });
    if (q.has("proposal")) { spare(this.store.s); this.store.hears(q.get("proposal") === "small" ? calm(this.store, this.lang) : proposed(this.store, "mcp", this.lang)); this.world?.waits(true); this.store.addEventListener("change", () => this.world?.waits(!!this.store.proposal)); }
    const page = q.get("page");
    if (page) this.shows(page, q.get("moment") ?? "");
    // &path=room/living_room&open=scenes&scenes=40: all scenes of a room, and so many more of them
    // &open=wake, &open=evening or &open=living_blind: a sheet. &at=2027-01-07T20:40 is another time of the day, see index.html
    const open = q.get("open");
    if (open) void this.updateComplete.then(() => { const el = this.renderRoot.querySelector("tars-home") as unknown as { _sheet: unknown; updateComplete: Promise<unknown> } | null; void el?.updateComplete.then(() => (el._sheet = open === "wake" || open === "evening" ? { is: open } : open === "scenes" ? { is: "scenes", room: this.path.slice(5) } : { is: "device", id: open })); });
  }
  private shows(page: string, moment = "") { void this.updateComplete.then(() => this.renderRoot.querySelector("tars-settings")?.dispatchEvent(new CustomEvent("show", { detail: { page, moment } }))); }
  private opens(page?: string) { this.view = "settings"; const [name = "", moment] = (page ?? "").split("/"); if (name) this.shows(name, moment); }
  private start() {
    const card = (home: HomeId | "empty", i: IconName, title: string, sub: string, view: View = "setup") => html`<button class="r" @click=${() => this.begin(home, view)}><span class="disc on">${icon(i)}</span><span class="t"><b>${title}</b><small>${sub}</small></span>${icon("chevron")}</button>`;
    return html`<div class="start"><div><p class="note">${this.w("sub")}</p><h1 class="h">${this.w("title")}</h1><p class="lead">${this.w("lead")}</p>
      <div class="stack">${card("house", "home", this.w("house"), this.w("houseSub"))}${card("flat", "bulb", this.w("flat"), this.w("flatSub"))}${card("empty", "plus", this.w("empty"), this.w("emptySub"))}${card("house", "blink", this.w("live"), this.w("liveSub"), "home")}${card("house", "cog", this.w("settings"), this.w("settingsSub"), "settings")}<button class="r" @click=${() => (this.view = "guest")}><span class="disc on">${icon("phone")}</span><span class="t"><b>${this.w("guest")}</b><small>${this.w("guestSub")}</small></span>${icon("chevron")}</button></div>
      <div class="seg">${(["de", "en"] as const).map((l) => html`<button role="radio" aria-checked=${this.lang === l} @click=${() => (this.lang = l)}>${l === "de" ? "Deutsch" : "English"}</button>`)}</div></div></div>`;
  }
  /** Home Assistant with its sidebar: this is how people find their way back. */
  private ha() {
    const t = say(this.store.s.language), item = (i: IconName, text: string, on = false) => html`<span class="it ${on ? "on" : ""}">${icon(i)}${text}</span>`;
    return html`<div class="ha"><aside><b>Home Assistant</b>${item("dashboard", this.w("overview"), true)}${item("flash", this.w("energy"))}<button class="it tars" @click=${() => (this.view = "setup")}>${icon("home")}${this.w("setup")}</button>${item("cog", this.w("hasettings"))}</aside>
      <section><div class="card"><h2>${t("pause.title")}</h2><p class="note">${t("pause.text")}</p><button class="btn pri" @click=${() => (this.view = "setup")}>${t("pause.resume")}</button></div>
      <button class="notice" @click=${() => (this.view = "setup")}>${icon("bell")}<span>${this.w("notice")}</span></button></section></div>`;
  }
  private desk = async () => ({ store: this.store, ai: playAi(() => this.store), settled: async () => {}, close: () => {} });
  private live() {
    const w = this.world!;
    return html`<tars-home .home=${w.home} .visits=${w.home.guests ? w.hosts.now : undefined} .states=${w.states} .path=${this.path} .call=${w.call} .ask=${w.ask} .settings=${(page?: string) => this.opens(page)} .desk=${this.desk} .cameras=${w.eyes.now} .listen=${w.listen} .extras=${this.engine} .user=${{ name: "Robin", admin: true }} @go=${(e: CustomEvent<string>) => { this.path = e.detail; this.requestUpdate(); }}></tars-home>`;
  }
  render() {
    const v = this.view;
    return html`${v === "start" ? this.start() : v === "setup" ? html`<tars-setup .store=${this.store} .act=${this.act} @back=${() => (this.view = "start")} @finished=${() => this.enter()}></tars-setup>` : v === "ha" ? this.ha() : v === "home" && this.world ? this.live() : nothing}
      ${v === "guest" ? html`<tars-guest-preview bar .lang=${this.lang} .show=${"setup"}></tars-guest-preview>` : nothing}
      ${v === "settings" ? html`<tars-settings .store=${this.store} .act=${this.act} @close=${() => this.enter()}></tars-settings>` : nothing}
      ${v === "start" ? nothing : html`<button class="out" aria-label=${this.w("sub")} title=${this.w("sub")} @click=${() => (this.view = "start")}>${icon("grid", 18)}</button>`}`;
  }
  static styles = [style, css`
    :host { display: block; }
    .start { position: absolute; inset: 0; overflow-y: auto; background: radial-gradient(90% 60% at 80% 0, rgba(255, 150, 70, .26), transparent 70%), var(--bg); } .start > div { min-height: 100%; max-width: 560px; margin: 0 auto; padding: 32px 20px; display: flex; flex-direction: column; justify-content: center; gap: 18px; } .start .lead { margin-bottom: 8px; } .start .seg { margin-top: 10px; }
    .ha { position: absolute; inset: 0; display: grid; grid-template-columns: 220px minmax(0, 1fr); background: #111; font-family: Roboto, system-ui, sans-serif; } .ha aside { background: #1c1c1c; padding: 18px 10px; display: flex; flex-direction: column; gap: 4px; border-right: 1px solid #2c2c2c; } .ha aside > b { font-weight: 500; padding: 4px 12px 16px; font-size: 18px; } .it { display: flex; align-items: center; gap: 14px; min-height: 46px; padding: 0 12px; border-radius: 8px; font-size: 15px; color: #cfcfcf; } .it.on { background: rgba(3, 169, 244, .16); color: #6fd0ff; } .it.tars { background: var(--warm-bg); color: var(--warm); animation: nudge 2.4s ease-in-out infinite; } @keyframes nudge { 50% { box-shadow: 0 0 0 5px rgba(255, 170, 90, .14); } }
    .ha section { position: relative; display: grid; place-items: center; padding: 20px; } .ha .card { background: #1c1c1c; max-width: 420px; display: grid; gap: 14px; padding: 24px; } .ha h2 { font-size: 24px; font-weight: 450; } .notice { position: absolute; top: 16px; right: 16px; display: flex; gap: 10px; align-items: center; padding: 12px 16px; border-radius: 12px; background: #262626; font-size: 15px; } .notice svg { color: var(--amber); }
    @media (max-width: 600px) { .ha { grid-template-columns: 176px minmax(0, 1fr); } .ha section { padding: 90px 10px 10px; } .notice { left: 10px; right: 10px; } .ha .card { padding: 16px; } .it { gap: 9px; padding: 0 8px; font-size: 14px; } }
    .out { position: absolute; z-index: 20; left: 0; top: 50%; width: 26px; height: 48px; border-radius: 0 14px 14px 0; display: grid; place-items: center; background: rgba(20, 16, 12, .6); color: #fff; opacity: .7; } .out:hover { opacity: 1; }
  `];
}
customElements.define("tars-preview", Preview);
// ?view=guest is the page for guests, see guest.ts
if (new URLSearchParams(location.search).get("view") === "guest") document.querySelector("tars-preview")?.replaceWith(document.createElement("tars-guest-preview"));
// ?view=scenery shows all cover pictures, see scenery.ts
if (new URLSearchParams(location.search).get("view") === "scenery") document.querySelector("tars-preview")?.replaceWith(document.createElement("tars-scenery-preview"));
