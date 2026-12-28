// <tars-look>: choose the picture behind the large statement. The chosen one is shown large, as it is by day, in the evening,
// at night and with snow, all the others small beside each other.
import { LitElement, css, html, nothing } from "lit";
import { hourOf } from "../core/clock";
import { Follow } from "../core/follow";
import { NATURE, PICTURES, type Picture } from "../core/model";
import type { Store } from "../core/store";
import { say, type Key } from "../core/texts";
import { wayOf } from "../scenery/look";
import "../scenery/scenery";
import type { Look } from "../scenery/scenery";
import type { Light } from "../scenery/scenes";
import { glow, motion } from "../ui/motion";
import { style } from "../ui/style";

type Shown = Light | "snow";
const LIGHT: Picture[] = [PICTURES[0], "door", "flow", "arc", "lights"];
/** Some lamps of an invented home, so that one sees how the light goes with the picture. */
const LAMPS = ["rgb(240 163 94)", "", "rgb(255 191 128)", "rgb(233 143 74)", "", "", "rgb(240 163 94)", ""];
const nature = (p: Picture) => (NATURE as readonly string[]).includes(p);

export class TarsLook extends LitElement {
  static properties = { store: { attribute: false }, _shown: { state: true } };
  store!: Store;
  /** at first the way it is outside right now */
  private _shown: Shown = ((h) => (h >= 9 && h < 16 ? "day" : h >= 7 && h < 20 ? "dusk" : "dark"))(hourOf(new Date())[0]);
  protected follow = new Follow(this, () => this.store, () => this.requestUpdate());

  private look(picture: Picture, shown = this._shown): Look {
    const snow = shown === "snow", sky: Light = shown === "snow" ? "dark" : shown, up = sky !== "dark", now = new Date(), hour = 3_600_000;
    // the sun where it belongs at this time of the day
    const from = new Date(now.getTime() - ({ day: 5.4, dusk: 11.2, dark: 4 }[sky]) * hour).toISOString(), until = new Date(Date.parse(from) + 12 * hour).toISOString(), at = (h: number) => new Date(Date.parse(from) + h * hour).toISOString();
    return { picture, sky, snow: snow && nature(picture) ? "now" : null, animals: this.store.s.look.animals, away: false, rooms: LAMPS, way: wayOf({ up, from, until }, up ? [{ phase: "evening", at: at(10.4) }] : [{ phase: "night", at: at(5) }, { phase: "waking", at: at(11.5) }], now) };
  }
  private pick(picture: Picture) {
    // northern lights are only there at night, so that is how one gets to know them
    if (picture === "aurora" && this._shown !== "snow") this._shown = "dark";
    this.store.change((s) => (s.look.picture = picture));
  }

  render() {
    const t = say(this.store.s.language), { picture, animals } = this.store.s.look, name = (p: Picture) => t(`look.${p}`), feel = (p: Picture) => t(`look.${p}.feel`);
    const skies: Shown[] = ["day", "dusk", "dark", ...(nature(picture) ? (["snow"] as const) : [])], shown = skies.includes(this._shown) ? this._shown : "dark";
    const tile = (p: Picture) => html`<button class="tile" role="radio" aria-checked=${picture === p} @click=${() => this.pick(p)}><span class="im">${p === "none" ? html`<i class="light"></i>` : html`<tars-scenery tile .look=${this.look(p, p === "aurora" && this._shown !== "snow" ? "dark" : this._shown)}></tars-scenery>`}</span><span class="tx"><span><b>${name(p)}</b><small>${feel(p)}</small></span><i class="dot"></i></span></button>`;
    const group = (label: string, list: readonly Picture[]) => html`<section><h2 class="lab">${label}</h2><div class="tiles">${list.map(tile)}</div></section>`;
    return html`<div class="stage">${picture === "none" ? html`<i class="light"></i>` : html`<tars-scenery .look=${this.look(picture)}></tars-scenery>`}<div class="say" aria-live="polite"><p>${feel(picture)}</p><h2>${name(picture)}</h2><small>${t(`look.${picture}.say` as Key)}</small></div></div>
      ${picture === "none" ? nothing : html`<div class="under"><div class="seg" role="radiogroup" aria-label=${t("look.when")}>${skies.map((x) => html`<button role="radio" aria-checked=${shown === x} @click=${() => (this._shown = x)}>${t(`look.${x}`)}</button>`)}</div>
        ${nature(picture) || picture === "door" ? html`<button class="r" role="switch" aria-checked=${animals} @click=${() => this.store.change((s) => (s.look.animals = !animals))}><span class="t"><b>${t("look.animals")}</b><small>${t("look.animals.sub")}</small></span><i class="sw"></i></button>` : nothing}</div>
        ${shown === "snow" ? html`<p class="note">${t("look.snow.note")}</p>` : nothing}`}
      <div class="all" role="radiogroup" aria-label=${t("look.pick")}>${group(t("look.nature"), NATURE)}${group(t("look.abstract"), LIGHT)}</div>`;
  }
  static styles = [style, motion, css`
    /* the light of the lamps above */
    :host { display: grid; gap: 18px; container-type: inline-size; --glow-a: #9a5f33; --glow-b: #83492f; --sky-a: var(--glow-a); --sky-b: var(--glow-b); }
    .stage { position: relative; isolation: isolate; overflow: hidden; border-radius: 26px; height: clamp(236px, 40cqw, 430px); background: var(--bg); box-shadow: 0 0 0 1px rgba(255, 255, 255, .09); } .stage tars-scenery { position: absolute; z-index: -1; inset: 0 0 26px; }
    .stage::after { content: ""; position: absolute; z-index: -1; inset: 30% 30% 0 0; background: radial-gradient(farthest-side at 0 100%, rgba(20, 18, 16, .82), rgba(20, 18, 16, .5) 45%, transparent); }
    .say { position: absolute; left: 22px; right: 22px; bottom: 18px; display: grid; gap: 2px; } .say p { color: var(--warm); font-size: 15px; } .say h2 { font-size: clamp(27px, 4.6cqw, 40px); font-weight: 420; letter-spacing: -.04em; line-height: 1.08; } .say small { font-size: 14.5px; line-height: 1.4; color: var(--dim); text-wrap: pretty; }
    .light { position: absolute; inset: 0; overflow: hidden; z-index: -1; display: block; } .light::before, .light::after { content: ""; position: absolute; } .light::before { left: -40%; top: -90%; width: 130%; height: 220%; opacity: .7; background: ${glow("--glow-a")}; } .light::after { right: -50%; top: -60%; width: 130%; height: 200%; opacity: .6; background: ${glow("--glow-b")}; }
    .under { display: grid; gap: 12px; align-items: center; } .under .r { padding: 10px 16px 10px 20px; } .all { display: grid; gap: 20px; margin-top: 8px; }
    .tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(148px, 1fr)); gap: 12px; }
    .tile { display: grid; grid-template-rows: auto 1fr; padding: 5px; border-radius: 24px; background: var(--card); box-shadow: var(--edge); transition: transform .5s var(--spring), background-color .3s, color .3s; } .tile:active { transform: scale(.98); transition-duration: .12s; } .im { position: relative; display: block; aspect-ratio: 1 / .66; overflow: hidden; border-radius: 19px; background: var(--bg); isolation: isolate; } .im tars-scenery { position: absolute; inset: 0; }
    .tx { display: flex; align-items: center; gap: 10px; padding: 11px 9px 10px 11px; line-height: 1.3; } .tx > span { flex: 1; } .tx b { display: block; font-weight: 500; font-size: 15.5px; } .tx small { display: block; font-size: 13px; color: var(--dim); } .dot { flex: none; width: 22px; height: 22px; border-radius: 50%; box-shadow: inset 0 0 0 1.5px rgba(242, 239, 233, .35); transition: box-shadow .5s var(--spring); }
    .tile[aria-checked="true"] { background: var(--text); color: var(--ink); } .tile[aria-checked="true"] small { color: rgba(20, 19, 17, .7); } .tile[aria-checked="true"] .dot { box-shadow: inset 0 0 0 7px var(--ink); }
    @container (min-width: 640px) { .under { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); } .tiles { grid-template-columns: repeat(auto-fill, minmax(196px, 1fr)); } .stage tars-scenery { inset: 0; } .say { left: 30px; bottom: 26px; } }
    @container (min-width: 860px) { .tiles { grid-template-columns: repeat(5, minmax(0, 1fr)); } }
  `];
}
if (!customElements.get("tars-look")) customElements.define("tars-look", TarsLook);
