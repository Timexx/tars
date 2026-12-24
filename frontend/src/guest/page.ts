// <tars-guest>: the whole page of a guest. It asks for the state, sends what they do, and shows what fits: setting up, the
// room (<tars-guest-room>), or one calm sentence when there is no visit.
import { mdiCameraOutline, mdiCheck, mdiDotsHorizontal, mdiDotsVertical, mdiExportVariant, mdiMenu, mdiPlusBoxOutline, mdiWifi } from "@mdi/js";
import { LitElement, css, html, nothing, svg } from "lit";
import { roomy, style } from "../ui/style";
import { deviceOf, wayOf, type Device, type Way } from "./device";
import { post, type Answer, type Server } from "./net";
import { buzz, wifiCard, wifiStyles } from "./parts";
import { pictureStyles, roomPicture } from "./picture";
import "./room";
import type { Act, Guest } from "./types";
import { lastDay, weekday } from "./time";
import { langOf, named, words, type Lang, type Word } from "./words";

/** How often the state is asked for, while the page can be seen. */
const OFTEN = 2500, SELDOM = 20_000;
/** A home that restarts answers 404 for a while. Longer, and this phone is not wanted any more. */
const RESTART = 120_000;

/** `gone`: not connected any more. `lost`: nothing was heard yet. */
type Phase = "wait" | "active" | "resting" | "over" | "gone" | "lost";
interface Install extends Event { prompt(): Promise<void>; userChoice: Promise<{ outcome: "accepted" | "dismissed" }> }

const STEPS: Record<Way, [string, Word][]> = {
  ios26: [[mdiDotsHorizontal, "home.ios26.1"], [mdiExportVariant, "home.ios.share"], [mdiPlusBoxOutline, "home.ios.add"], [mdiCheck, "home.ios.confirm"]],
  ios: [[mdiExportVariant, "home.ios.below"], [mdiPlusBoxOutline, "home.ios.add"], [mdiCheck, "home.ios.confirm"]],
  iosChrome: [[mdiExportVariant, "home.ios.beside"], [mdiPlusBoxOutline, "home.ios.add"], [mdiCheck, "home.ios.confirm"]],
  iosOther: [[mdiExportVariant, "home.ios.share"], [mdiPlusBoxOutline, "home.ios.add"], [mdiCheck, "home.ios.confirm"]],
  samsung: [[mdiMenu, "home.samsung.1"], [mdiPlusBoxOutline, "home.samsung.2"], [mdiCheck, "home.samsung.3"]],
  android: [[mdiDotsVertical, "home.android.1"], [mdiPlusBoxOutline, "home.android.2"], [mdiCheck, "home.android.3"]],
};
const sign = (d: string, size = 22) => html`<svg width=${size} height=${size} viewBox="0 0 24 24" aria-hidden="true">${svg`<path d=${d}></path>`}</svg>`;

export class TarsGuest extends LitElement {
  static properties = {
    fresh: { type: Boolean }, lang: { reflect: true },
    _phase: { state: true }, _guest: { state: true }, _offline: { state: true }, _step: { state: true }, _hello: { state: true }, _lit: { state: true }, _adding: { state: true }, _install: { state: true }, _copied: { state: true },
  };
  /** it has just been connected, so it begins with setting up */
  fresh = false;
  lang: Lang = langOf(globalThis.navigator?.language);
  /** The design preview puts its own home, phone and camera here. */
  server: Server = post;
  device: Device = deviceOf(globalThis.navigator?.userAgent ?? "", globalThis.navigator?.maxTouchPoints);
  standalone = globalThis.matchMedia?.("(display-mode: standalone)").matches || (globalThis.navigator as { standalone?: boolean } | undefined)?.standalone === true;
  scan?: () => Promise<string | null>;

  private _phase: Phase = "wait";
  private _guest?: Guest;
  private _offline = false;
  private _step: "home" | "wifi" | null = null;
  /** the first thing they see of their room: the light goes on. `again`: a new visit of somebody who has been here */
  private _hello: "first" | "again" | null = null;
  private _lit = false;
  private name = "";
  /** the instructions for the home screen, opened again from the help */
  private _adding = false;
  private _install?: Install;
  private _copied = false;

  private timer = 0;
  private busy = false;
  /** counts what was done, so that an older answer does not undo a newer one */
  private round = 0;
  private since = 0;
  private begun = false;

  private get t() { return words(this.lang); }
  private get named() { return named(this.lang); }
  /** the real address of the page, not a preview of it */
  private get real() { return location.pathname === "/guest"; }

  private seen = () => { if (!document.hidden) void this.poll(); else clearTimeout(this.timer); };
  private offered = (e: Event) => { e.preventDefault(); this._install = e as Install; };
  private installed = () => { this._install = undefined; if (this._step === "home") this.homeDone(); else this._adding = false; };

  connectedCallback() {
    super.connectedCallback();
    document.addEventListener("visibilitychange", this.seen);
    addEventListener("beforeinstallprompt", this.offered);
    addEventListener("appinstalled", this.installed);
    if (this.real) this.head();
    void this.poll();
  }
  disconnectedCallback() {
    super.disconnectedCallback();
    clearTimeout(this.timer);
    document.removeEventListener("visibilitychange", this.seen);
    removeEventListener("beforeinstallprompt", this.offered);
    removeEventListener("appinstalled", this.installed);
  }

  /** The name under the icon, and on Android the manifest. iOS gets none: it would replace the address with its ticket. */
  private head() {
    document.documentElement.lang = this.lang;
    document.title = this.t("app.title");
    const add = <K extends "meta" | "link">(tag: K, set: Record<string, string>) => {
      const el = document.createElement(tag);
      for (const [name, value] of Object.entries(set)) el.setAttribute(name, value);
      document.head.append(el);
    };
    add("meta", { name: "apple-mobile-web-app-title", content: this.t("app.title") });
    if (this.device.os === "android") add("link", { rel: "manifest", href: `/guest/manifest-${this.lang}`, crossorigin: "use-credentials" });
  }

  // ------------------------------------------------------------------ the server

  private async poll() {
    clearTimeout(this.timer);
    // one question at a time, and none while nobody looks
    if (this.busy || !this.isConnected || document.hidden) return;
    this.busy = true;
    const round = this.round, answer = await this.server("state", {});
    this.busy = false;
    if (round === this.round) this.hear(answer);
    if (!this.isConnected || document.hidden) return;
    const quiet = this._phase === "resting" || this._phase === "over" || this._phase === "gone";
    this.timer = window.setTimeout(() => void this.poll(), quiet ? SELDOM : OFTEN);
  }

  private hear({ status, data }: Answer) {
    if (status === 200 && data.state === "active") {
      this._guest = data as unknown as Guest;
      this.name = this._guest.me;
      if (this._phase === "resting" || this._phase === "over") this.welcome("again");
      this._phase = "active";
      this.since = 0;
      this._offline = false;
      this.setUp();
    } else if (status === 403 && (data.state === "resting" || data.state === "unknown")) {
      this.since = 0;
      this._offline = false;
      if (typeof data.me === "string") this.name = data.me;
      // a visit that ends while the page is open was here until now
      this._phase = data.state === "unknown" ? "gone" : this._phase === "active" || this._phase === "over" ? "over" : "resting";
      this._step = null;
      this._hello = null;
      this._adding = false;
    } else if (status === 404 || status === 0 || status >= 500) {
      this._offline = true;
      if (status === 404) this.since ||= Date.now(); else this.since = 0;
      if (this.since && Date.now() - this.since >= RESTART) this._phase = "gone";
      else if (!this._guest && this._phase === "wait") this._phase = "lost";
    }
  }

  private async send(act: Act) {
    this.round++;
    const answer = await this.server("do", act);
    if (answer.status === 200) { this.round++; this.hear(answer); }
    // refused or not heard: ask how it is
    else if (answer.status !== 429) void this.poll();
  }

  // ------------------------------------------------------------------ setting up

  private setUp() {
    if (this.begun) {
      if (this._step === "wifi" && this._guest!.wifi?.connected) this.go(null);
      return;
    }
    this.begun = true;
    if (!this.fresh) return;
    // the icon on the home screen of an iPhone is connected anew, but they have been welcomed already
    if (this.standalone) this.go("wifi"); else this.welcome("first");
  }
  private welcome(which: "first" | "again") {
    this._hello = which;
    this._lit = false;
    window.setTimeout(() => (this._lit = true), 500);
  }
  private arrived() {
    const first = this._hello === "first";
    this._hello = null;
    if (first) this.go(!this._guest!.home && wayOf(this.device) ? "home" : "wifi");
    else scrollTo(0, 0);
  }
  private go(step: "home" | "wifi" | null) {
    const wifi = this._guest?.wifi;
    if (step === "wifi" && (!wifi || wifi.connected || wifi.was)) step = null;
    this._step = step;
    this._copied = false;
    void this.send({ what: "step", value: step ?? "done" });
    if (step === "home") void this.ticket();
    scrollTo(0, 0);
  }
  /** The icon of an iPhone keeps its own cookies. So the address it is made from carries a ticket, once. */
  private async ticket() {
    if (this.device.os !== "ios" || this.standalone) return;
    const got = await this.server("move", {});
    if (got.status === 200 && typeof got.data.ticket === "string" && this.real) history.replaceState(null, "", `/guest#t=${got.data.ticket}`);
  }
  private homeDone() {
    void this.send({ what: "step", value: "home_done" });
    this.go("wifi");
  }
  private addHome() {
    this._adding = true;
    void this.ticket();
    scrollTo(0, 0);
  }
  private async install() {
    const offer = this._install!;
    await offer.prompt();
    if ((await offer.userChoice).outcome === "accepted") this.installed();
    this._install = undefined;
  }

  private async scanNew() {
    const code = await this.scan!();
    if (!code) return;
    // the neutral part connects, it reads the code from here
    try { sessionStorage.setItem("c", code); } catch { location.assign(`/guest#c=${code}`); }
    location.reload();
  }

  // ------------------------------------------------------------------ what is shown

  private count(step: 2 | 3) {
    // without a Wi-Fi there are only two steps
    return html`<p class="note">${this.t("step.of", step, this._guest?.wifi ? 3 : 2)}</p>`;
  }
  private hello() {
    const t = this.t, g = this._guest!, day = weekday(g.until, this.lang);
    return html`<main class="quiet hello">
      <div class="dark">${roomPicture("hello", { on: this._lit, level: 60, scene: "cosy", colour: null })}</div>
      <h1 class="h">${this.named(this._hello === "again" ? "hello.again" : "hello.first", this.name)}</h1>
      <p class="lead">${lastDay(g) ? t("hello.sub.today", g.room.name) : t("hello.sub", g.room.name, day)}</p>
      <div class="stack foot"><button class="btn pri" @click=${(e: Event) => { buzz(e.currentTarget!); this.arrived(); }}>${t("hello.go")}</button></div>
    </main>`;
  }
  private home() {
    const t = this.t, way = wayOf(this.device) ?? "android", again = this._adding, offer = this._install;
    const leave = () => { if (again) this._adding = false; else this.go("wifi"); };
    return html`<main class="setup">
      ${again ? nothing : this.count(2)}
      <h1 class="h">${t("home.title")}</h1><p class="lead">${t("home.lead")}</p>
      ${offer ? nothing : html`<ol class="stack">${STEPS[way].map(([d, text], i) => html`<li class="r"><span class="disc">${sign(d)}</span><span class="t"><b>${i + 1}. ${t(text)}</b></span></li>`)}</ol>`}
      <div class="stack foot">
        ${offer ? html`<button class="btn pri" @click=${(e: Event) => { buzz(e.currentTarget!); void this.install(); }}>${sign(mdiPlusBoxOutline, 20)}${t("home.install")}</button>`
          : html`<button class="btn pri" @click=${(e: Event) => { buzz(e.currentTarget!); if (again) this._adding = false; else this.homeDone(); }}>${t(again ? "sheet.done" : "home.done")}</button>`}
        ${again && !offer ? nothing : html`<button class="btn line" @click=${leave}>${t(again ? "sheet.close" : "home.skip")}</button>`}
      </div>
    </main>`;
  }
  private net() {
    const t = this.t, wifi = this._guest!.wifi!;
    return html`<main class="setup">
      ${this.count(3)}
      <h1 class="h">${this.named("net.title", this.name)}</h1>
      <div class="camera"><span class="disc on">${sign(mdiCameraOutline, 28)}</span><p class="lead">${t("net.lead")}</p></div>
      <section><h2 class="lab">${t("net.manual")}</h2>${wifiCard(t, wifi, this._copied, () => (this._copied = true))}</section>
      <p class="wait" role="status">${sign(mdiWifi, 20)}<span>${t("net.auto")}</span></p>
      <div class="stack foot"><button class="btn line" @click=${() => this.go(null)}>${t("net.later")}</button></div>
    </main>`;
  }
  private quiet(title: Word, sub: Word, scan: boolean) {
    const t = this.t;
    return html`<main class="quiet">
      <div class="dark">${roomPicture("quiet", { on: false, level: 0, scene: null, colour: null })}</div>
      <h1 class="h" tabindex="-1">${this.named(title, this.name)}</h1><p class="lead">${t(sub)}</p>
      ${scan && this.scan ? html`<div class="stack foot"><button class="btn" @click=${(e: Event) => { buzz(e.currentTarget!); void this.scanNew(); }}>${sign(mdiCameraOutline, 20)}${t("scan")}</button></div>` : nothing}
    </main>`;
  }

  render() {
    const phase = this._phase, g = this._guest;
    if (phase === "wait") return html`<main class="quiet" aria-busy="true"><i class="spin"></i></main>`;
    if (phase === "lost") return this.quiet("lost.title", "lost.sub", false);
    if (phase === "resting") return this.quiet("rest.title", "rest.sub", true);
    if (phase === "over") return this.quiet("over.title", "over.sub", true);
    if (phase === "gone" || !g) return this.quiet("gone.title", "gone.sub", true);
    if (this._hello) return this.hello();
    if (this._step === "home" || this._adding) return this.home();
    if (this._step === "wifi" && g.wifi) return this.net();
    return html`<tars-guest-room .stay=${g} .offline=${this._offline} lang=${this.lang} @act=${(e: CustomEvent<Act>) => void this.send(e.detail)} @home-screen=${() => this.addHome()}></tars-guest-room>`;
  }

  static styles = [style, roomy, pictureStyles, wifiStyles, css`
    :host { display: flex; flex-direction: column; min-height: 100vh; min-height: 100dvh; background: var(--bg); }
    tars-guest-room { flex: 1; }
    main { flex: 1; width: 100%; max-width: 480px; margin: 0 auto; display: flex; flex-direction: column; justify-content: center; gap: 16px; padding: calc(28px + env(safe-area-inset-top)) calc(18px + env(safe-area-inset-right)) calc(28px + env(safe-area-inset-bottom)) calc(18px + env(safe-area-inset-left)); animation: rise .56s var(--out); }
    main > * { flex: none; }
    h1 { overflow-wrap: break-word; hyphens: auto; }
    .foot { margin-top: 8px; }
    .r .t b { font-weight: 450; }
    .camera { display: flex; gap: 16px; align-items: center; } .camera .disc { width: 60px; height: 60px; }
    .wait { display: flex; gap: 12px; align-items: center; font-size: 15px; color: var(--dim); }
    .wait svg { color: var(--warm); animation: breathe 2.2s ease-in-out infinite; } @keyframes breathe { 50% { opacity: .35; } }
    .quiet { align-items: stretch; text-align: center; } .quiet .lead { margin: 0 auto; }
    .dark { height: 190px; border-radius: 22px; overflow: hidden; box-shadow: var(--edge); margin-bottom: 10px; }
    .hello .dark { height: 240px; } .hello h1 { animation: rise .9s .55s var(--out) backwards; } .hello .lead { animation: rise .9s .75s var(--out) backwards; } .hello .foot { animation: rise .9s 1s var(--out) backwards; }
    .spin { margin: 0 auto; }
    @media (prefers-reduced-motion: reduce) { *, *::before, *::after { animation: none !important; transition: none !important; } }
  `];
}
if (!customElements.get("tars-guest")) customElements.define("tars-guest", TarsGuest);
declare global { interface HTMLElementTagNameMap { "tars-guest": TarsGuest } }
