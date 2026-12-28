// All cover pictures beside each other, to look at while drawing: /?view=scenery&format=phone&sky=dark&snow=now&light=off
//   format: tall · phone · wide · tile     only: one or more pictures, with commas     w: how wide each is
//   at: the flow at this second, several with commas
//   sky: day · dusk · dark, several with commas     snow: now · soon     light: on · colour · off     away, animals=off, rest
import { LitElement, css, html } from "lit";
import { PICTURES, type Picture } from "../src/core/model";
import "../src/scenery/scenery";
import type { Look } from "../src/scenery/scenery";
import type { View } from "../src/scenery/light";
import { SHAPE, type Light } from "../src/scenery/scenes";

const LAMPS: Record<string, string[]> = {
  on: ["rgb(240 163 94)", "rgb(233 143 74)", "", "", "rgb(255 191 128)", "", "", ""], colour: ["rgb(224 105 154)", "rgb(95 143 224)", "rgb(240 163 94)", "", "", "rgb(88 184 154)", "", ""], off: ["", "", "", "", "", "", "", ""],
};
const GLOW: Record<string, string> = { on: "#9a5f33,#83492f", colour: "#a04a72,#3f64a8", day: "#58789f,#4b8791", dusk: "#7a4a36,#553a58", dark: "#33406f,#262f58" };
export const look = (picture: Picture, sky: Light, light = "on", more: Partial<Look> = {}): Look => ({
  picture, sky, animals: true, snow: null, away: false, rooms: LAMPS[light],
  way: sky === "dark" ? { up: false, k: .34, marks: [[.42, "#8f9ae8"], [.95, "#ffc58f"]] } : { up: true, k: sky === "day" ? .56 : .93, marks: sky === "day" ? [[.87, "#ffb067"]] : [] }, ...more,
});

class Scenery extends LitElement {
  render() {
    const q = new URLSearchParams(location.search), format = (q.get("format") ?? "phone") as View, w = +(q.get("w") ?? (format === "tall" ? 300 : format === "wide" ? 620 : 400)), light = q.get("light") ?? "on";
    const only = q.get("only")?.split(",") ?? PICTURES.filter((p) => p !== "none"), skies = (q.get("sky") ?? "dark").split(",") as Light[], lamps = light.split(",");
    return html`${only.flatMap((p) => skies.flatMap((sky) => Array.from({ length: q.get("at")?.split(",").length ?? 1 }, () => lamps).flat().map((l) => { const [a, b] = GLOW[l === "off" ? sky : l].split(","); return html`<tars-scenery ?tile=${format === "tile"} ?awake=${!q.has("rest")} style="width:${w}px;height:${Math.round(w * SHAPE[format])}px;--sky-a:${a};--sky-b:${b}" .look=${look(p as Picture, sky, l, { snow: (q.get("snow") as Look["snow"]) ?? null, away: q.has("away"), animals: q.get("animals") !== "off" })}></tars-scenery>`; })))}`;
  }
  updated() {
    // the flow at chosen moments, to see what it does without waiting
    const at = new URLSearchParams(location.search).get("at")?.split(",").map(Number);
    if (at) setTimeout(() => [...this.renderRoot.querySelectorAll("tars-scenery")].forEach((el, i) => { Object.assign(el, { clock: at[i % at.length] }); el.requestUpdate(); }), 200);
  }
  static styles = css`:host { display: flex; flex-wrap: wrap; gap: 6px; padding: 6px; background: #1b1a18; min-height: 100dvh; box-sizing: border-box; align-content: flex-start; } tars-scenery { position: relative; background: #1b1a18; }`;
}
customElements.define("tars-scenery-preview", Scenery);
