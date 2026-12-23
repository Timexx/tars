// Design preview: the real assistant and settings with a played Home Assistant around them.
import "@fontsource-variable/geist/wght.css";
import { LitElement, css, html, nothing } from "lit";
import { knownRooms, suggest, type Lang, type Settings } from "../src/core/model";
import { Store } from "../src/core/store";
import { say } from "../src/core/texts";
import "../src/setup/setup";
import "../src/setup/settings";
import type { Actions } from "../src/setup/page";
import { icon, type IconName } from "../src/ui/icons";
import { style } from "../src/ui/style";
import { inventory, type HomeId } from "./homes";

type View = "start" | "setup" | "ha" | "tech" | "settings";
const W = {
  title: ["Setting up TARS", "TARS einrichten"], sub: ["Draft 1, to click through", "Entwurf 1 zum Durchklicken"],
  lead: ["Everything here is invented: homes, names and devices. Nothing is really switched.", "Alles hier ist erfunden: Wohnungen, Namen und Geräte. Es wird nichts wirklich geschaltet."],
  flat: ["Small flat", "Kleine Wohnung"], flatSub: ["5 rooms, 19 devices, one automation that gets in the way", "5 Räume, 19 Geräte, eine Automation funkt dazwischen"],
  house: ["House with garden", "Haus mit Garten"], houseSub: ["9 rooms on two floors, 38 devices", "9 Räume auf zwei Etagen, 38 Geräte"],
  empty: ["Home without rooms", "Zuhause ohne Räume"], emptySub: ["Home Assistant is brand new, everything is created here", "Home Assistant ist ganz neu, alles wird hier angelegt"],
  settings: ["Straight to the settings", "Direkt zu den Einstellungen"], settingsSub: ["The way back later, without AI", "Der Weg für später, ohne KI"],
  overview: ["Overview", "Übersicht"], energy: ["Energy", "Energie"], hasettings: ["Settings", "Einstellungen"], store: ["Apps", "Apps"], setup: ["Set up TARS", "TARS einrichten"], notice: ["Continue setting up TARS", "Einrichtung von TARS fortsetzen"], played: ["This is a played Home Assistant page.", "Das ist eine nachgestellte Seite von Home Assistant."],
} as const;

class Preview extends LitElement {
  static properties = { view: { state: true }, lang: { state: true } };
  view: View = "start";
  lang: Lang = navigator.language.startsWith("en") ? "en" : "de";
  private store!: Store;
  private home: HomeId | "empty" = "flat";
  private bridge = false;
  private from: "pause" | "samba" = "pause";
  private w(k: keyof typeof W) { return W[k][(this.store && this.view !== "start" ? this.store.s.language : this.lang) === "de" ? 1 : 0]; }

  private begin(home: HomeId | "empty", view: View = "setup") {
    this.home = home;
    this.bridge = false;
    const inv = inventory(home, this.lang);
    const s = suggest(inv, this.lang);
    this.store = new Store(inv, s, { page: "language", done: false }, (x) => this.saved(x));
    this.view = view;
    this.requestUpdate();
  }
  /** The invented names follow the language, as they would in Home Assistant itself. */
  private saved(s: Settings) {
    if (s.language === this.lang) return;
    const old = inventory(this.home, this.lang, this.bridge), fresh = inventory(this.home, s.language, this.bridge), rooms = (x: typeof old) => knownRooms(x);
    this.lang = s.language;
    const put = (list: { id: string; name: string }[], a: { id: string; name: string }[], b: { id: string; name: string }[]) => { for (const x of list) { const i = a.findIndex((y) => y.id === x.id); if (i >= 0 && x.name === a[i].name) x.name = b[i].name; } };
    put(this.store.inv.devices, old.devices, fresh.devices); this.store.inv.found = fresh.found; this.store.inv.learned = fresh.learned;
    put(this.store.inv.groups, old.groups, fresh.groups); put(s.rooms, rooms(old), rooms(fresh)); put(s.floors, old.floors, fresh.floors);
    for (const r of s.rooms) for (const g of r.groups) { const i = old.groups.findIndex((x) => g.id.startsWith(x.id)); if (i >= 0 && g.name === old.groups[i].name) g.name = fresh.groups[i].name; }
  }
  private act: Actions = {
    aiAccess: false,
    blink: () => {},
    openAiAccess: async () => { await new Promise((r) => setTimeout(r, 1700)); return (this.act.aiAccess = true); },
    aiText: (copy) => {
      const de = this.store.s.language === "de", { inv } = this.store;
      const how = copy
        ? `\n${de ? "Antworte zum Schluss nur mit diesem Block" : "At the end, answer with this block only"}:\ntars: 1\n${de ? "Raum" : "Room"} = id, id\nend\n\n${de ? "Meine Geräte" : "My devices"}:\n${inv.devices.map((d) => `${d.id} · ${d.name} · ${d.kind}`).join("\n")}`
        : `\n${de ? "Adresse" : "Address"}: http://homeassistant.local:8123/api/mcp/tars`;
      return (de ? "Hilf mir, TARS für mein Zuhause einzurichten.\nFrag mich der Reihe nach, immer nur eine Sache: Räume, Geräte, Tagesablauf, Meldungen, Funktionen.\nMach Vorschläge aus dem, was du siehst. Schalte nichts und frag nie nach Passwörtern."
        : "Help me set up TARS for my home.\nAsk me one thing at a time: rooms, devices, daily routine, messages, features.\nMake suggestions from what you see. Switch nothing and never ask for passwords.") + how;
    },
    readAnswer: (text) => {
      const lines = text.trim().split("\n").map((l) => l.trim()).filter(Boolean);
      if (!/^tars:\s*1$/.test(lines[0] ?? "") || lines.at(-1) !== "end") return undefined;
      const s = structuredClone(this.store.s), known = suggest(this.store.inv, s.language).rooms;
      s.rooms = []; for (const d of Object.values(s.devices)) delete d.room;
      for (const line of lines.slice(1, -1)) {
        const [name, ids] = line.split("=").map((x) => x.trim());
        if (!name || ids === undefined) return undefined;
        const same = known.find((r) => r.name === name), id = same?.id ?? `r${s.rooms.length}`;
        s.rooms.push({ ...(same ?? { icon: "mdi:home-outline", floor: s.floors.at(-1)?.id }), id, name, groups: same?.groups ?? [] });
        for (const x of ids.split(",").map((y) => y.trim())) if (s.devices[x]) s.devices[x].room = id;
      }
      return s;
    },
    example: () => {
      const s = suggest(this.store.inv, this.store.s.language), rooms = s.rooms.length ? s.rooms : [{ id: "x", name: say(s.language)("type.living") }];
      return `tars: 1\n${rooms.map((r, i) => `${r.name} = ${[...this.store.inv.devices.filter((d) => (r.id === "x" ? d.kind === "light" : s.devices[d.id].room === r.id)), ...(i === 0 ? this.store.inv.devices.filter((d) => !s.devices[d.id].room && r.id !== "x") : [])].map((d) => d.id).join(", ")}`).join("\n")}\nend`;
    },
    pairBridge: () => { let done!: (ok: boolean) => void; const pressed = new Promise<boolean>((r) => (done = r)); return { pressed, cancel: () => done(false), press: () => {
      // the invented bridge brings its lamps and rooms along
      if (!this.store.inv.hue) { this.bridge = true; Object.assign(this.store.inv, inventory(this.home, this.store.s.language, true)); }
      done(true);
    } }; },
    testMessage: () => new Promise((r) => setTimeout(r, 500)),
    leave: () => { this.from = this.store.place.page === "ai" ? "samba" : "pause"; this.view = "ha"; },
  };

  private start() {
    const card = (home: HomeId | "empty", i: IconName, title: string, sub: string, view: View = "setup") => html`<button class="r" @click=${() => this.begin(home, view)}><span class="disc on">${icon(i)}</span><span class="t"><b>${title}</b><small>${sub}</small></span>${icon("chevron")}</button>`;
    return html`<div class="start"><div><p class="note">${this.w("sub")}</p><h1 class="h">${this.w("title")}</h1><p class="lead">${this.w("lead")}</p>
      <div class="stack">${card("house", "home", this.w("house"), this.w("houseSub"))}${card("flat", "bulb", this.w("flat"), this.w("flatSub"))}${card("empty", "plus", this.w("empty"), this.w("emptySub"))}${card("house", "cog", this.w("settings"), this.w("settingsSub"), "tech")}</div>
      <div class="seg">${(["de", "en"] as const).map((l) => html`<button role="radio" aria-checked=${this.lang === l} @click=${() => (this.lang = l)}>${l === "de" ? "Deutsch" : "English"}</button>`)}</div></div></div>`;
  }
  /** Home Assistant with its sidebar: this is how people find their way back. */
  private ha() {
    const t = say(this.store.s.language), item = (i: IconName, text: string, on = false) => html`<span class="it ${on ? "on" : ""}">${icon(i)}${text}</span>`;
    return html`<div class="ha"><aside><b>Home Assistant</b>${item("dashboard", this.w("overview"), this.from === "pause")}${item("flash", this.w("energy"))}<button class="it tars" @click=${() => (this.view = "setup")}>${icon("home")}${this.w("setup")}</button>${item("cog", this.w("hasettings"), this.from === "samba")}</aside>
      <section><div class="card"><h2>${this.from === "samba" ? "Samba share" : t("pause.title")}</h2><p class="note">${this.from === "samba" ? this.w("played") : t("pause.text")}</p><button class="btn pri" @click=${() => (this.view = "setup")}>${t("pause.resume")}</button></div>
      <button class="notice" @click=${() => (this.view = "setup")}>${icon("bell")}<span>${this.w("notice")}</span></button></section></div>`;
  }
  private tech() {
    const t = say(this.store.s.language);
    return html`<div class="tech"><div><p class="note">${t("tech.title")}</p><h1 class="h">${t("tech.lead")}</h1><div class="cards">
      <button class="card go" @click=${() => (this.view = "settings")}><span class="disc on">${icon("cog")}</span><span class="t"><b>${t("settings.title")}</b><small>${t("settings.sub")}</small></span>${icon("chevron")}</button>
      <div class="card go"><span class="disc">${icon("bridge")}</span><span class="t"><b>${t("tech.reach")}</b><small>${t("tech.reach.ok")}</small></span></div>
      <div class="card go"><span class="disc">${icon("battery")}</span><span class="t"><b>${t("tech.battery")}</b><small class="num">14 %</small></span></div></div></div></div>`;
  }
  render() {
    const v = this.view;
    return html`${v === "start" ? this.start() : v === "setup" ? html`<tars-setup .store=${this.store} .act=${this.act} @back=${() => (this.view = "start")} @finished=${() => (this.view = "tech")}></tars-setup>` : v === "ha" ? this.ha() : this.tech()}
      ${v === "settings" ? html`<tars-settings .store=${this.store} .act=${this.act} @close=${() => (this.view = "tech")}></tars-settings>` : nothing}
      ${v === "start" ? nothing : html`<button class="out" aria-label=${this.w("sub")} title=${this.w("sub")} @click=${() => (this.view = "start")}>${icon("grid", 18)}</button>`}`;
  }
  static styles = [style, css`
    :host { display: block; }
    .start, .tech { position: absolute; inset: 0; overflow-y: auto; background: radial-gradient(90% 60% at 80% 0, rgba(255, 150, 70, .26), transparent 70%), var(--bg); } .start > div { min-height: 100%; max-width: 560px; margin: 0 auto; padding: 32px 20px; display: flex; flex-direction: column; justify-content: center; gap: 18px; } .start .lead { margin-bottom: 8px; } .start .seg { margin-top: 10px; }
    .tech > div { max-width: 1100px; margin: 0 auto; padding: 60px 24px; } .cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 300px), 1fr)); gap: 12px; margin-top: 28px; } .go { display: flex; align-items: center; gap: 14px; min-height: 92px; } .go .t { flex: 1; line-height: 1.35; } .go b { display: block; font-weight: 500; font-size: 18px; } .go small { font-size: 15px; color: var(--dim); }
    .ha { position: absolute; inset: 0; display: grid; grid-template-columns: 220px minmax(0, 1fr); background: #111; font-family: Roboto, system-ui, sans-serif; } .ha aside { background: #1c1c1c; padding: 18px 10px; display: flex; flex-direction: column; gap: 4px; border-right: 1px solid #2c2c2c; } .ha aside > b { font-weight: 500; padding: 4px 12px 16px; font-size: 18px; } .it { display: flex; align-items: center; gap: 14px; min-height: 46px; padding: 0 12px; border-radius: 8px; font-size: 15px; color: #cfcfcf; } .it.on { background: rgba(3, 169, 244, .16); color: #6fd0ff; } .it.tars { background: var(--warm-bg); color: var(--warm); animation: nudge 2.4s ease-in-out infinite; } @keyframes nudge { 50% { box-shadow: 0 0 0 5px rgba(255, 170, 90, .14); } }
    .ha section { position: relative; display: grid; place-items: center; padding: 20px; } .ha .card { background: #1c1c1c; max-width: 420px; display: grid; gap: 14px; padding: 24px; } .ha h2 { font-size: 24px; font-weight: 450; } .notice { position: absolute; top: 16px; right: 16px; display: flex; gap: 10px; align-items: center; padding: 12px 16px; border-radius: 12px; background: #262626; font-size: 15px; } .notice svg { color: var(--amber); }
    @media (max-width: 600px) { .ha { grid-template-columns: 176px minmax(0, 1fr); } .ha section { padding: 90px 10px 10px; } .notice { left: 10px; right: 10px; } .ha .card { padding: 16px; } .it { gap: 9px; padding: 0 8px; font-size: 14px; } }
    .out { position: absolute; z-index: 20; left: 0; top: 50%; width: 26px; height: 48px; border-radius: 0 14px 14px 0; display: grid; place-items: center; background: rgba(20, 16, 12, .6); color: #fff; opacity: .7; } .out:hover { opacity: 1; }
  `];
}
customElements.define("tars-preview", Preview);
