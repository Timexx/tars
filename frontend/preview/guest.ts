// The page for guests in a phone, with an invented home that plays along. `?view=guest&lang=de|en&state=…`
// states: room, off, morning, last, dead, setup, wifi, resting, again, over, gone. `&bare` without the phone around it, `&host` as
// those who live here see it, `&phone=android` for the instructions of an Android phone.
import { LitElement, css, html, nothing, type PropertyValues } from "lit";
import { keyed } from "lit/directives/keyed.js";
import { deviceOf } from "../src/guest/device";
import type { Server } from "../src/guest/net";
import "../src/guest/page";
import { SCENE_COLOUR, SCENE_LEVEL } from "../src/guest/picture";
import { clockOf, shift } from "../src/guest/time";
import type { Act, Guest } from "../src/guest/types";
import { langOf, type Lang } from "../src/guest/words";

const AGENTS = {
  ios: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Mobile/15E148 Safari/604.1",
  android: "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140 Mobile Safari/537.36",
};
const OFFSET = 3_600_000;

function home(lang: Lang, state: string): Guest {
  const de = lang === "de", morning = state === "morning", off = state === "off";
  return {
    state: "active", me: "Robin",
    room: { id: "guest", name: de ? "Gästezimmer" : "Guest room", icon: "mdi:bed" },
    now: morning ? "2026-03-07T08:14:00+01:00" : "2026-03-06T22:40:00+01:00",
    until: state === "last" ? "2026-03-06T23:00:00+01:00" : "2026-03-08T18:00:00+01:00",
    light: morning ? { on: true, level: 30, scene: null, colour: "#ff9a52" } : { on: !off, level: off ? 0 : 45, scene: off ? null : "cosy", colour: off ? null : SCENE_COLOUR.cosy },
    off: { on: true, at: "01:00", once: false, by: "" },
    wake: { on: true, at: "08:30", once: true, by: "Robin", kind: "bright", lead: 20, lasts: { bright: 60, begin: 45 }, again: null, skip: false },
    waking: morning, waking_until: morning ? "09:10" : null, rising: morning,
    rooms: [{ id: "kitchen", name: de ? "Küche" : "Kitchen", icon: "mdi:pot-steam-outline", on: true }, { id: "hall", name: de ? "Flur" : "Hallway", icon: "mdi:door", on: false }],
    helped: false, rest: morning ? "on" : "waits", dead: state === "dead", blind: "up",
    wifi: { name: "Guest-WiFi", password: "invented-password-42", connected: state !== "setup" && state !== "wifi", was: state !== "setup" && state !== "wifi" },
    home: state !== "setup",
  };
}

/** Answers like the server, and time goes on. Somebody else changes a time after a while. */
function play(lang: Lang, state: string): Server {
  const g = home(lang, state), started = Date.now(), base = Date.parse(g.now);
  let asked = 0, kim = false, wifiSince = 0, deadSince = started, again = 0;
  const now = () => new Date(base + Date.now() - started + OFFSET).toISOString().slice(0, 19) + "+01:00";
  const light = (on: boolean, more: Partial<Guest["light"]> = {}) => {
    g.light = { ...g.light, on, ...more };
    if (on && !g.light.level) g.light.level = 60;
    if (on && !g.light.colour) g.light.colour = SCENE_COLOUR[g.light.scene ?? "read"];
  };
  const act = ({ what, value }: Act) => {
    if (what === "light") light(value);
    else if (what === "level") light(true, { level: value, scene: null });
    else if (what === "scene") light(true, { scene: value, level: SCENE_LEVEL[value], colour: SCENE_COLOUR[value] });
    else if (what === "off") g.off = { ...g.off, ...value, by: g.me };
    else if (what === "wake") g.wake = { ...g.wake, ...value, by: g.me, again: null, skip: false };
    else if (what === "waking") {
      g.waking = false; g.waking_until = null; g.rising = false;
      again = value === "later" ? Date.now() + 25_000 : 0;
      g.wake.again = value === "later" ? shift(clockOf(now()), 10) : null;
      if (value === "up") light(true, { level: 70, scene: null });
    } else if (what === "blind") g.blind = value;
    else if (what === "rest") g.rest = value ? "on" : "off";
    else if (what === "room") g.rooms = g.rooms.map((r) => (r.id === value.id ? { ...r, on: value.on } : r));
    else if (what === "step" && value === "wifi") wifiSince = Date.now();
  };
  return async (what, body) => {
    await new Promise((r) => setTimeout(r, 140));
    g.now = now();
    if (state === "gone") return { status: 403, data: { state: "unknown" } };
    if (state === "resting" || (state === "over" && asked++ > 0) || (state === "again" && Date.now() - started < 4000)) return { status: 403, data: { state: "resting", me: g.me } };
    if (what === "move") return { status: 200, data: { ok: true, ticket: "x".repeat(43) } };
    if (what === "do") act(body as Act);
    else {
      asked++;
      if (!kim && state === "room" && Date.now() - started > 20_000) { kim = true; g.off = { ...g.off, on: true, at: "23:30", by: "Kim" }; }
      if (wifiSince && Date.now() - wifiSince > 9000 && g.wifi) g.wifi = { ...g.wifi, connected: true, was: true };
      if (g.dead && Date.now() - deadSince > 9000) g.dead = false;
      if (again && Date.now() > again) { again = 0; g.waking = true; g.wake.again = null; }
    }
    return { status: 200, data: structuredClone(g) as unknown as Record<string, unknown> };
  };
}

/** What can be looked at without an address: the moments of a visit. */
const MOMENTS = [["setup", "Arriving", "Ankommen"], ["room", "Evening", "Abend"], ["off", "Good night", "Gute Nacht"], ["morning", "Waking", "Wecken"], ["over", "Goodbye", "Abschied"]] as const;

class GuestPreview extends LitElement {
  static properties = { lang: {}, show: { state: true }, bar: { type: Boolean } };
  private readonly q = new URLSearchParams(location.search);
  lang: Lang = langOf(this.q.get("lang") ?? navigator.language);
  show = this.q.get("state") ?? "room";
  /** the moments to choose from, above the phone */
  bar = false;
  private server!: Server;
  private hosted!: Guest;
  private readonly phone = deviceOf(this.q.get("phone") === "android" ? AGENTS.android : AGENTS.ios);

  willUpdate(changed: PropertyValues) {
    if (!changed.has("show") && !changed.has("lang")) return;
    this.server = play(this.lang, this.show);
    this.hosted = home(this.lang, this.show);
  }
  private async hostAct(e: CustomEvent<Act>) {
    this.hosted = (await this.server("do", e.detail)).data as unknown as Guest;
    this.requestUpdate();
  }
  render() {
    const page = this.q.has("host")
      ? html`<tars-guest-room host .stay=${this.hosted} lang=${this.lang} @act=${this.hostAct}></tars-guest-room>`
      : html`<tars-guest .server=${this.server} .device=${this.phone} .standalone=${false} .scan=${async () => null} ?fresh=${this.show === "setup" || this.show === "wifi"} lang=${this.lang}></tars-guest>`;
    return html`${this.bar ? html`<nav>${MOMENTS.map(([state, en, de]) => html`<button aria-pressed=${this.show === state} @click=${() => (this.show = state)}>${this.lang === "de" ? de : en}</button>`)}</nav>` : nothing}
      <div class="${this.q.has("bare") ? "bare" : "phone"}"><div class="scroll">${keyed(`${this.show} ${this.lang}`, page)}</div></div>`;
  }
  static styles = css`
    :host { position: fixed; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; overflow: hidden; background: #0d0c0b; }
    nav { flex: none; display: flex; gap: 6px; max-width: 100%; overflow-x: auto; scrollbar-width: none; padding: 12px; box-sizing: border-box; }
    nav button { flex: none; min-height: 40px; padding: 0 16px; border: 0; border-radius: 20px; background: #2b2925; color: #f2efe9; font: 500 14px "Geist Variable", system-ui, sans-serif; cursor: pointer; transition: background-color .24s, color .24s; } nav button[aria-pressed="true"] { background: #f2efe9; color: #141311; }
    /* the transform keeps what is fixed to the screen inside the phone */
    .phone, .bare { transform: translateZ(0); background: #1b1a18; overflow: hidden; }
    .phone { width: min(390px, 100vw); flex: 0 1 844px; min-height: 0; margin: 0 0 16px; border-radius: 44px; box-shadow: 0 0 0 10px #25231f, 0 30px 80px rgba(0, 0, 0, .6); }
    .bare { width: 100%; flex: 1; min-height: 0; }
    .scroll { height: 100%; overflow-y: auto; }
    tars-guest, tars-guest-room { min-height: 100%; }
    @media (max-width: 500px) { .phone { width: 100%; flex: 1; margin: 0; border-radius: 0; box-shadow: none; } }
  `;
}
customElements.define("tars-guest-preview", GuestPreview);
