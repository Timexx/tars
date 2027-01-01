// <tars-panel>: setup and settings, for administrators. The home itself is <tars-app> in app.ts, both are in one file.
import { LitElement, css, html, nothing } from "lit";
import { navigate } from "./app";
import { pair } from "./core/bridge";
import type { Space } from "./core/camera";
import type { Lang } from "./core/model";
import { tendBar, type Bar } from "./core/sidebar";
import { Sync, type Connection, type News } from "./core/sync";
import type { Front } from "./core/store";
import { say } from "./core/texts";
import "./setup/settings";
import "./setup/setup";
import { extraActions } from "./extras/viewer";
import type { States } from "./core/live";
import type { Actions } from "./setup/page";
import { loadFont } from "./ui/font";
import { icon } from "./ui/icons";
import { style } from "./ui/style";

interface Hass extends Bar { connection: Connection; language: string; user?: { is_admin: boolean; name?: string }; states?: States }

export class TarsPanel extends LitElement {
  static properties = { hass: { attribute: false }, narrow: { type: Boolean }, route: { attribute: false }, _view: { state: true }, _news: { state: true }, _problem: { state: true } };
  hass?: Hass;
  narrow = false;
  route?: { path: string };
  private _view: "wait" | "setup" | "settings" | "problem" = "wait";
  private _news?: News;
  private timer = 0;
  private sync?: Sync;
  private get tongue(): Lang { return this.sync?.store?.s.language ?? (this.hass?.language?.startsWith("de") ? "de" : "en"); }

  connectedCallback() { super.connectedCallback(); loadFont(); if (this.hass && !this.sync) void this.open(); }
  disconnectedCallback() { super.disconnectedCallback(); clearTimeout(this.timer); this.sync?.close(); this.sync = undefined; this._view = "wait"; }
  willUpdate() { tendBar(this, this.hass, this.narrow); if (this.hass && !this.sync && this.isConnected) void this.open(); }

  private async open() {
    const sync = (this.sync = new Sync(this.hass!.connection, (n) => this.hear(n)));
    try {
      const store = await sync.open(this.tongue);
      if (this.sync !== sync) { sync.close(); return; }
      // "done" stays open until the person has seen that TARS is ready
      // the card about a proposal on the home page leads right to it, whatever else is still open, and so do the reports of the
      // cameras to where they are kept
      const [path = "", ...rest] = (this.route?.path ?? "").split("/").filter(Boolean), asked = path === "ai" || path === "modes" || path === "extras" || (path === "cameras" && store.s.features.camera) ? path : "";
      this._view = store.place.done && (asked || store.place.page !== "done") ? "settings" : "setup";
      if (this._view === "settings" && asked) void this.updateComplete.then(() => this.renderRoot.querySelector("tars-settings")?.dispatchEvent(new CustomEvent("show", { detail: { page: asked, moment: path === "extras" ? rest.join("/") : "" } })));
    } catch { if (this.sync === sync) this._view = "problem"; }
  }
  private hear(n: News) {
    clearTimeout(this.timer);
    this._news = n === "saved" ? undefined : n;
    if (n === "elsewhere" || n === "conflict" || n === "refused") this.timer = window.setTimeout(() => (this._news = undefined), 6000);
  }
  /** To the home, once there is one. Before that to the overview of Home Assistant. */
  private leave() { navigate(this.sync?.store?.place.done ? "/tars" : "/"); }
  private act: Actions = {
    can: { hue: false },
    blink: (device) => { void this.hass!.connection.sendMessagePromise({ type: "tars/blink", devices: [device] }).catch(() => {}); },
    // an AI works on what Home Assistant has, so everything has to be there first
    ai: {
      address: `${location.origin}/api/mcp/tars`,
      text: async (copy) => ((await this.sync!.settled()) ? (await this.hass!.connection.sendMessagePromise<{ text: string }>({ type: "tars/ai", copy })).text : ""),
      open: async () => (await this.sync!.settled()) && this.asks({ type: "tars/ai/open" }),
      close: () => this.asks({ type: "tars/ai/close" }),
      paste: async (text) => { await this.sync!.settled(); return this.hass!.connection.sendMessagePromise({ type: "tars/proposal/paste", text }); },
      accept: (proposal, parts, seal, label) => this.sync!.accept(proposal, parts, seal, label),
      decline: (proposal) => this.asks({ type: "tars/proposal/decline", proposal }),
    },
    pairBridge: (left) => pair(this.hass!.connection, left),
    unpairBridge: () => this.asks({ type: "tars/hue/unpair" }),
    bridge: () => this.hass!.connection.sendMessagePromise({ type: "tars/hue/state" }),
    report: () => this.hass!.connection.sendMessagePromise<{ text: string }>({ type: "tars/report" }).then((r) => r.text),
    testMessage: async () => { await this.sync!.settled(); const r = await this.hass!.connection.sendMessagePromise<{ sent: string[]; failed: string[] }>({ type: "tars/test_message" }).catch(() => ({ sent: [], failed: [] })); return r.sent.length > 0; },
    start: async () => {
      if (!(await this.sync!.settled())) return "failed";
      try { await this.hass!.connection.sendMessagePromise({ type: "tars/start" }); return "ok"; } catch (e) { return (e as { code?: string })?.code === "backup_failed" ? "backup" : "failed"; }
    },
    front: (on) => this.hass!.connection.sendMessagePromise<Front>({ type: "tars/start_page", on }).then((f) => { this.sync!.store.opens(f); return true; }, () => false),
    tryAgain: (found) => this.hass!.connection.sendMessagePromise<{ ok: boolean }>({ type: "tars/replace", found }).then((r) => r.ok, () => false),
    live: {
      play: (moment, on, from, phase) => this.asks({ type: "tars/moment/try", moment, on, from, ...(phase ? { phase } : {}) }),
      back: () => this.asks({ type: "tars/moment/back" }),
      look: (lamps) => this.hass!.connection.sendMessagePromise({ type: "tars/moment/look", lamps }),
    },
    mode: {
      play: (mode) => this.asks({ type: "tars/mode/try", mode }),
      back: () => this.asks({ type: "tars/mode/back" }),
    },
    extras: extraActions(() => this.hass!.connection, () => this.hass!.states ?? {}, () => ({ name: this.hass?.user?.name ?? "", admin: !!this.hass?.user?.is_admin }), () => this.tongue),
    // the address carries a key of Home Assistant that changes every few minutes, so it is read anew each time
    picture: (entity) => this.hass?.states?.[entity]?.attributes.entity_picture,
    space: async () => { await this.sync!.settled(); return this.hass!.connection.sendMessagePromise<Space>({ type: "tars/camera/space" }); },
    older: async (months) => (await this.hass!.connection.sendMessagePromise<{ count: number }>({ type: "tars/camera/older", months })).count,
    tryCameras: async () => {
      if (!(await this.sync!.settled())) throw new Error("not saved");
      await this.hass!.connection.sendMessagePromise({ type: "tars/camera/test" });
    },
    leave: () => this.leave(),
    open: (where) => navigate(where === "network" ? "/config/network" : "/config/integrations/integration/tars"),
  };
  private asks(message: { type: string; [key: string]: unknown }) { return this.hass!.connection.sendMessagePromise(message).then(() => true, () => false); }
  render() {
    const t = say(this.tongue), v = this._view, store = this.sync?.store;
    return html`${v === "wait" ? html`<div class="mid" role="status"><i class="spin"></i><p>${t("panel.wait")}</p></div>` : v === "problem" ? html`<div class="mid"><h1 class="h">${t("panel.problem")}</h1><p class="lead">${t("panel.problem.sub")}</p><button class="btn pri" @click=${() => { this.sync?.close(); this.sync = undefined; this._view = "wait"; }}>${t("panel.again")}</button></div>`
      : v === "setup" ? html`<tars-setup .store=${store} .act=${this.act} @back=${() => this.leave()} @finished=${() => { store!.go({ page: "rooms" }); this.leave(); }}></tars-setup>` : html`<tars-settings .store=${store} .act=${this.act} @close=${() => this.leave()}></tars-settings>`}
      ${this._news && this._news !== "saved" ? html`<p class="news ${this._news}" role="status">${icon(this._news === "elsewhere" ? "check" : "alert", 18)}<span>${t(`panel.${this._news}`)}</span></p>` : nothing}`;
  }
  static styles = [style, css`
    :host { display: block; position: relative; height: 100%; min-height: 100dvh; background: var(--bg); overflow: hidden; }
    .mid { position: absolute; inset: 0; display: grid; align-content: center; justify-items: center; gap: 18px; padding: 24px; text-align: center; } .mid .btn { width: auto; min-width: 220px; }
    .news { position: absolute; z-index: 20; top: calc(12px + env(safe-area-inset-top)); left: 16px; right: 16px; width: fit-content; max-width: calc(100% - 32px); margin: 0 auto; display: flex; gap: 10px; align-items: center; padding: 11px 18px 11px 14px; border-radius: 24px; background: #38352f; box-shadow: var(--edge), 0 10px 30px rgba(0, 0, 0, .45); font-size: 13.5px; line-height: 1.3; } .news svg { color: var(--amber); } .news.elsewhere svg { color: var(--green); }
  `];
}
if (!customElements.get("tars-panel")) customElements.define("tars-panel", TarsPanel);
