// <tars-panel>: TARS inside Home Assistant. Home Assistant hands over `hass`, everything about the home comes over its connection.
import { LitElement, css, html, nothing } from "lit";
import font from "@fontsource-variable/geist/files/geist-latin-wght-normal.woff2?url";
import fontExt from "@fontsource-variable/geist/files/geist-latin-ext-wght-normal.woff2?url";
import { aiText, readAnswer } from "./core/ai";
import type { Lang } from "./core/model";
import { Sync, type Connection, type News } from "./core/sync";
import { say } from "./core/texts";
import "./setup/settings";
import "./setup/setup";
import type { Actions } from "./setup/page";
import { icon } from "./ui/icons";
import { style } from "./ui/style";

interface Hass { connection: Connection; language: string; user?: { is_admin: boolean } }

const faces = [[font, "U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD"], [fontExt, "U+0100-02BA, U+02BD-02C5, U+02C7-02CC, U+02CE-02D7, U+02DD-02FF, U+1D00-1DBF, U+1E00-1E9F, U+1EF2-1EFF, U+2020, U+20A0-20AB, U+20AD-20C0, U+2113, U+2C60-2C7F, U+A720-A7FF"]];
/** Fonts only work from the page itself, not from inside an element. */
function loadFont() {
  if (document.getElementById("tars-font")) return;
  const el = Object.assign(document.createElement("style"), { id: "tars-font" });
  el.textContent = faces.map(([src, range]) => `@font-face{font-family:"Geist Variable";font-weight:100 900;font-display:swap;src:url(${src}) format("woff2-variations");unicode-range:${range}}`).join("");
  document.head.append(el);
}

export class TarsPanel extends LitElement {
  static properties = { hass: { attribute: false }, _view: { state: true }, _news: { state: true }, _problem: { state: true } };
  hass?: Hass;
  private _view: "wait" | "setup" | "settings" | "problem" = "wait";
  private _news?: News;
  private timer = 0;
  private sync?: Sync;
  private get tongue(): Lang { return this.sync?.store?.s.language ?? (this.hass?.language?.startsWith("de") ? "de" : "en"); }

  connectedCallback() { super.connectedCallback(); loadFont(); if (this.hass && !this.sync) void this.open(); }
  disconnectedCallback() { super.disconnectedCallback(); clearTimeout(this.timer); this.sync?.close(); this.sync = undefined; this._view = "wait"; }
  willUpdate() { if (this.hass && !this.sync && this.isConnected) void this.open(); }

  private async open() {
    const sync = (this.sync = new Sync(this.hass!.connection, (n) => this.hear(n)));
    try {
      const store = await sync.open(this.tongue);
      if (this.sync !== sync) { sync.close(); return; }
      // "done" stays open until the person has seen that TARS is ready
      this._view = store.place.done && store.place.page !== "done" ? "settings" : "setup";
    } catch { if (this.sync === sync) this._view = "problem"; }
  }
  private hear(n: News) {
    clearTimeout(this.timer);
    this._news = n === "saved" ? undefined : n;
    if (n === "elsewhere" || n === "conflict" || n === "refused") this.timer = window.setTimeout(() => (this._news = undefined), 6000);
  }
  /** To the overview of Home Assistant. */
  private leave() { history.pushState(null, "", "/"); window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } })); }
  private act: Actions = {
    aiAccess: false,
    can: { hue: false, mcp: false },
    blink: (device) => { void this.hass!.connection.sendMessagePromise({ type: "tars/blink", devices: [device] }).catch(() => {}); },
    openAiAccess: async () => false,
    aiText: (copy) => aiText(this.sync!.store.inv, this.sync!.store.s, copy),
    readAnswer: (text) => readAnswer(this.sync!.store.inv, this.sync!.store.s, text),
    pairBridge: () => ({ pressed: Promise.resolve(false), cancel: () => {} }),
    testMessage: async () => { await this.sync!.settled(); const r = await this.hass!.connection.sendMessagePromise<{ sent: string[]; failed: string[] }>({ type: "tars/test_message" }).catch(() => ({ sent: [], failed: [] })); return r.sent.length > 0; },
    start: async () => {
      if (!(await this.sync!.settled())) return "failed";
      try { await this.hass!.connection.sendMessagePromise({ type: "tars/start" }); return "ok"; } catch (e) { return (e as { code?: string })?.code === "backup_failed" ? "backup" : "failed"; }
    },
    tryAgain: (found) => this.hass!.connection.sendMessagePromise<{ ok: boolean }>({ type: "tars/replace", found }).then((r) => r.ok, () => false),
    leave: () => this.leave(),
  };
  render() {
    const t = say(this.tongue), v = this._view, store = this.sync?.store;
    return html`${v === "wait" ? html`<div class="mid" role="status"><i class="spin"></i><p>${t("panel.wait")}</p></div>` : v === "problem" ? html`<div class="mid"><h1 class="h">${t("panel.problem")}</h1><p class="lead">${t("panel.problem.sub")}</p><button class="btn pri" @click=${() => { this.sync?.close(); this.sync = undefined; this._view = "wait"; }}>${t("panel.again")}</button></div>`
      : v === "setup" ? html`<tars-setup .store=${store} .act=${this.act} @back=${() => this.leave()} @finished=${() => { store!.go({ page: "rooms" }); this._view = "settings"; }}></tars-setup>` : html`<tars-settings .store=${store} .act=${this.act} @close=${() => this.leave()}></tars-settings>`}
      ${this._news && this._news !== "saved" ? html`<p class="news ${this._news}" role="status">${icon(this._news === "elsewhere" ? "check" : "alert", 20)}<span>${t(`panel.${this._news}`)}</span></p>` : nothing}`;
  }
  static styles = [style, css`
    :host { display: block; position: relative; height: 100%; min-height: 100dvh; background: var(--bg); overflow: hidden; }
    .mid { position: absolute; inset: 0; display: grid; align-content: center; justify-items: center; gap: 18px; padding: 24px; text-align: center; } .mid .btn { width: auto; min-width: 220px; }
    .news { position: absolute; z-index: 20; top: calc(12px + env(safe-area-inset-top)); left: 16px; right: 16px; width: fit-content; max-width: calc(100% - 32px); margin: 0 auto; display: flex; gap: 10px; align-items: center; padding: 11px 18px 11px 14px; border-radius: 24px; background: #38352f; box-shadow: var(--edge), 0 10px 30px rgba(0, 0, 0, .45); font-size: 15px; line-height: 1.3; } .news svg { color: var(--amber); } .news.elsewhere svg { color: var(--green); }
  `];
}
if (!customElements.get("tars-panel")) customElements.define("tars-panel", TarsPanel);
