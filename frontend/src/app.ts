// <tars-app>: the home inside Home Assistant, for everybody who is signed in. Home Assistant hands over `hass` with every
// change of any device, so this decides what is worth drawing, and turns addresses into places on the page.
import { LitElement, css, html, nothing } from "lit";
import type { Cameras } from "./core/camera";
import type { Home } from "./core/home";
import { watched, type States } from "./core/live";
import type { Lang } from "./core/model";
import { tendBar, type Bar } from "./core/sidebar";
import type { Connection } from "./core/sync";
import type { Visits } from "./guest/types";
import { say } from "./core/texts";
import "./home/home";
import { loadFont } from "./ui/font";
import { style } from "./ui/style";

interface Hass extends Bar {
  connection: Connection;
  language: string;
  states: States;
  callService(domain: string, service: string, data: object, target: { entity_id: string[] }, tellOnError: boolean): Promise<unknown>;
}
export const navigate = (to: string, replace = false) => { history[replace ? "replaceState" : "pushState"](null, "", to); window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace } })); };

export class TarsApp extends LitElement {
  static properties = { hass: { attribute: false }, narrow: { type: Boolean }, route: { attribute: false }, _home: { state: true }, _visits: { state: true }, _cameras: { state: true }, _lost: { state: true } };
  hass?: Hass;
  narrow = false;
  route?: { path: string };
  private _home?: Home;
  /** only for administrators, and only while guest access is on */
  private _visits?: Visits;
  /** null: there are none, or somebody may not see them */
  private _cameras?: Cameras | null;
  private films?: Promise<() => Promise<void>>;
  /** the cameras were opened from a page here: closing them goes back to it */
  private deeper = false;
  private _lost = false;
  private eyes: string[] = [];
  private stop?: Promise<() => Promise<void>>;
  private link?: Connection;
  private guests?: Promise<() => Promise<void>>;

  connectedCallback() { super.connectedCallback(); loadFont(); this.open(); }
  disconnectedCallback() { super.disconnectedCallback(); void this.stop?.then((s) => s()).catch(() => {}); this.stop = undefined; this.link?.removeEventListener("ready", this.again); this.link = undefined; this.unhost(); this.unfilm(); }
  private open() {
    const link = this.hass?.connection;
    if (!link || this.stop || !this.isConnected) return;
    this.link = link;
    link.addEventListener("ready", this.again);
    this.stop = link.subscribeMessage<Home>((home) => { const back = this._lost; this._home = home; this._lost = false; this.look(); this.host(home); if (back) this.again(); }, { type: "tars/home" });
    // TARS is just being restarted or updated: try again, the page keeps what it has
    this.stop.catch(() => { if (this.link !== link) return; this.stop = undefined; this._lost = true; setTimeout(() => this.open(), 3000); });
  }
  private look() { this.eyes = this._home ? [...watched(this._home), ...(this._cameras?.cameras.map((c) => c.entity) ?? [])] : []; }
  /** What may be seen of the cameras, asked once for the page. Where the question is not known or refused, there are none. */
  private film() {
    const link = this.link;
    if (!link || this.films) return;
    const mine = (this.films = link.subscribeMessage<Cameras | null>((c) => { if (this.films === mine) { this._cameras = c; this.look(); } }, { type: "tars/camera" }));
    mine.catch(() => { if (this.films === mine) { this._cameras = null; this.look(); } });
  }
  private unfilm() { void this.films?.then((s) => s()).catch(() => {}); this.films = undefined; }
  /** After a new start of Home Assistant or of TARS: there may be cameras now. */
  private again = () => { if (this._cameras === null) { this.films = undefined; this._cameras = undefined; this.film(); } };
  /** Who is staying here is only for those who may invite. Home Assistant would refuse it to anybody else. */
  private host(home: Home) {
    if (!home.admin || !home.guests) { this.unhost(); return; }
    if (this.guests || !this.link) return;
    const mine = (this.guests = this.link.subscribeMessage<Visits>((v) => { if (this.guests === mine) this._visits = v; }, { type: "tars/guests/subscribe" }));
    mine.catch(() => { if (this.guests === mine) setTimeout(() => { if (this.guests === mine) { this.guests = undefined; if (this._home) this.host(this._home); } }, 3000); });
  }
  private unhost() { void this.guests?.then((s) => s()).catch(() => {}); this.guests = undefined; this._visits = undefined; }
  shouldUpdate(changed: Map<string, unknown>) {
    tendBar(this, this.hass, this.narrow);
    if (changed.size !== 1 || !changed.has("hass")) return true;
    const old = changed.get("hass") as Hass | undefined;
    return !old || !this.hass || old.connection !== this.hass.connection || this.eyes.some((id) => old.states[id] !== this.hass!.states[id]);
  }
  willUpdate(changed: Map<string, unknown>) {
    this.open(); this.film();
    // somebody came here from elsewhere: there is no page of ours to go back to
    if (changed.has("route") && !this.route?.path.startsWith("/camera")) this.deeper = false;
  }
  private goTo(path: string) {
    const to = path ? `/tars/${path}` : "/tars", here = (this.route?.path ?? "").replace(/^\/|\/$/g, ""), camera = (p: string) => p === "camera" || p.startsWith("camera/");
    if (camera(path) && !camera(here)) { this.deeper = true; navigate(to); }
    // closing the cameras is going back, also for the button of the phone that goes back
    else if (camera(here) && !camera(path)) { if (this.deeper) { this.deeper = false; history.back(); } else navigate(to, true); }
    else navigate(to);
  }

  render() {
    const home = this._home, hass = this.hass, lang: Lang = home?.language ?? (hass?.language?.startsWith("de") ? "de" : "en"), t = say(lang);
    if (!home || !hass) return html`<div class="mid" role="status">${this._lost ? html`<h1 class="h">${t("home.lost")}</h1><p class="lead">${t("home.lost.sub")}</p>` : html`<i class="spin"></i><p>${t("home.wait")}</p>`}</div>`;
    if (!home.started) return html`<div class="mid"><h1 class="h">${t("home.unready")}</h1>${home.admin ? html`<button class="btn pri" @click=${() => navigate("/tars-settings")}>${t("home.setup")}</button>` : html`<p class="lead">${t("home.unready.sub")}</p>`}</div>`;
    return html`<tars-home .home=${home} .visits=${this._visits} .cameras=${this._cameras} .states=${hass.states} .path=${(this.route?.path ?? "").replace(/^\/|\/$/g, "")}
      .listen=${(callback: (event: unknown) => void, m: { type: string }) => this.hass!.connection.subscribeMessage(callback, m, { resubscribe: false })}
      .call=${(domain: string, service: string, data: object, ids: string[]) => this.hass!.callService(domain, service, data, { entity_id: ids }, false)}
      .ask=${(m: { type: string }) => this.hass!.connection.sendMessagePromise(m)} .settings=${home.admin ? (page = "") => navigate(`/tars-settings${page && `/${page}`}`) : undefined}
      .menu=${this.narrow ? () => this.dispatchEvent(new Event("hass-toggle-menu", { bubbles: true, composed: true })) : undefined}
      @go=${(e: CustomEvent<string>) => this.goTo(e.detail)}></tars-home>${nothing}`;
  }
  static styles = [style, css`
    :host { display: block; position: relative; height: 100%; min-height: 100dvh; background: var(--bg); overflow: hidden; }
    .mid { position: absolute; inset: 0; display: grid; align-content: center; justify-items: center; gap: 18px; padding: 24px; text-align: center; } .mid .btn { width: auto; min-width: 220px; }
  `];
}
if (!customElements.get("tars-app")) customElements.define("tars-app", TarsApp);
