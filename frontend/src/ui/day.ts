// <tars-day>: a small home under the sky. The sun carries the time, people drag it and see at once what the light does.
import { LitElement, css, html, svg, type PropertyValues, type TemplateResult } from "lit";
import { CURVE, DAY_START, PHASES, clock, limits, phaseAt, type Curve, type DayPlan, type Phase } from "../core/model";
import { minuteAt, xOf } from "../core/ribbon";
import { tone } from "./curve";

/** Which lamps are on: by the bed, in the kitchen, in the living room and on the floor at night. How bright and how warm comes from the curve. `at` is where life happens. */
const LIGHT: Record<Phase, { bed: number; kitchen: number; living: number; path: number; at: number }> = {
  early: { bed: 0, kitchen: 0.34, living: 0, path: 0.25, at: 0.5 },
  waking: { bed: 0.85, kitchen: 0, living: 0, path: 0, at: 0.17 },
  active: { bed: 0.3, kitchen: 1, living: 0.35, path: 0, at: 0.5 },
  day: { bed: 0, kitchen: 0, living: 0, path: 0, at: 0.5 },
  evening: { bed: 0, kitchen: 0.95, living: 0.75, path: 0, at: 0.6 },
  winddown: { bed: 0, kitchen: 0, living: 0.55, path: 0, at: 0.82 },
  night: { bed: 0, kitchen: 0, living: 0, path: 0.8, at: 0.17 },
};
/** [minute, sky above, sky at the horizon] */
const SKY: [number, string, string][] = [
  [180, "#0e101d", "#191a2c"], [315, "#14172a", "#2c2740"], [375, "#39365a", "#b0675a"], [420, "#6f86a3", "#f0b27c"], [510, "#7fb0c9", "#cfe3e4"], [780, "#6fa9c8", "#bcdde6"],
  [990, "#7eaec6", "#d9dcc6"], [1080, "#6c7d9c", "#f0a566"], [1170, "#43385c", "#c96a4c"], [1260, "#1d1d36", "#4d3044"], [1350, "#11132a", "#1f1d33"], [1620, "#0e101d", "#191a2c"],
];
const rgb = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
const mix = (a: string, b: string, k: number) => `rgb(${rgb(a).map((v, i) => Math.round(v + (rgb(b)[i] - v) * k)).join(" ")})`;
function sky(minute: number): [string, string] {
  const i = Math.max(1, SKY.findIndex((s) => s[0] >= minute)), a = SKY[i - 1], b = SKY[i], k = (minute - a[0]) / (b[0] - a[0]);
  return [mix(a[1], b[1], k), mix(a[2], b[2], k)];
}
const ramp = (x: number, from: number, to: number) => Math.min(1, Math.max(0, (x - from) / (to - from)));
const daylight = (minute: number) => ramp(minute, 375, 510) * (1 - ramp(minute, 1020, 1200));
/** where the sun stands, both 0..1, 0 = left and top */
const place = (minute: number): [number, number] => { const x = xOf(minute); return [x, 1 - Math.sin(Math.PI * (0.06 + x * 0.88))]; };

const SKIN = "#e3ad82", HAIR = "#2b1a12";
const stand = (x: number, shirt: string, arms: TemplateResult<2>) => svg`<g transform="translate(${x} 270)"><path d="M-9-38h8v38h-9zM2-38h8l1 38H3z" fill="#27303d"/><rect x="-13" y="-84" width="26" height="50" rx="11" fill=${shirt}/>${arms}<circle cx="0" cy="-98" r="12" fill=${SKIN}/><path d="M-12.500-99a12.500 12.500 0 0 1 25 0q-6-6-12-5-8 0-13 5z" fill=${HAIR}/></g>`;
const FIGURES = svg`
  <g class="who early waking-other">${stand(446, "#6d8a7a", svg`<path d="M8-74q16 6 18 20" stroke="#6d8a7a" stroke-width="8" stroke-linecap="round" fill="none"/>`)}</g>
  <g class="who sleep"><circle cx="182" cy="204" r="12" fill=${SKIN}/><path d="M169 204a13 13 0 0 1 22-9q-10 0-12 12-5 6-7 6-3-4-3-9z" fill=${HAIR}/><path class="breath" d="M194 214q6-14 26-12l70 6q12 2 12 14v10H192z" fill="#b87b46"/></g>
  <g class="who waking"><path d="M194 220q6-10 26-8l70 4q12 2 12 12v4H192z" fill="#b87b46"/><rect x="186" y="176" width="27" height="48" rx="11" fill="#c9754b"/><g class="stretch" stroke="#c9754b" stroke-width="8" stroke-linecap="round" fill="none"><path d="M190 186q-16-14-14-32"/><path d="M209 186q16-14 14-32"/></g><circle cx="199.500" cy="163" r="12" fill=${SKIN}/><path d="M187 162a12.500 12.500 0 0 1 25 0q-6-6-12-5-8 0-13 5z" fill=${HAIR}/></g>
  <g class="who active">${stand(444, "#c9754b", svg`<path d="M9-74q15 2 14-10" stroke="#c9754b" stroke-width="8" stroke-linecap="round" fill="none"/><path d="M17-94h11v9q0 3-3 3h-5q-3 0-3-3z" fill="#efe2cc"/>`)}</g>
  <g class="who day"><g transform="translate(436 270)"><rect x="-14" y="-88" width="27" height="50" rx="11" fill="#c9754b"/><path d="M-10-44h32q6 0 6 6v38h-10v-32h-28z" fill="#27303d"/><path d="M4-76q12 14 30 13" stroke="#c9754b" stroke-width="8" stroke-linecap="round" fill="none"/><circle cx="0" cy="-101" r="12" fill=${SKIN}/><path d="M-12.500-102a12.500 12.500 0 0 1 25 0q-6-6-12-5-8 0-13 5z" fill=${HAIR}/></g><path d="M474 206h34l8-22h-3l-7 20h-32z" fill="#cfd6d8"/></g>
  <g class="who evening">${stand(528, "#c9754b", svg`<path d="M9-74q12 10 22 4" stroke="#c9754b" stroke-width="8" stroke-linecap="round" fill="none"/>`)}<g transform="translate(748 252)"><rect x="-13" y="-72" width="27" height="50" rx="11" fill="#6d8a7a"/><path d="M-12-32h34q7 0 7 7v43h-10v-34h-31z" fill="#27303d"/><circle cx="0" cy="-86" r="12" fill=${SKIN}/><path d="M-12.500-87a12.500 12.500 0 0 1 25 0q-6-6-12-5-8 0-13 5z" fill="#6b4326"/></g></g>
  <g class="who winddown"><g transform="translate(792 252)"><rect x="-13" y="-68" width="27" height="48" rx="11" fill="#c9754b"/><path d="M-12-30h38q7 0 7 7v41h-10v-32h-35z" fill="#27303d"/><path d="M6-54q10 14 20 12" stroke="#c9754b" stroke-width="8" stroke-linecap="round" fill="none"/><path d="M18-54l16-5v18l-16 5z" fill="#efe2cc"/><circle cx="1" cy="-81" r="12" fill=${SKIN}/><path d="M-11.500-82a12.500 12.500 0 0 1 25 0q-6-6-12-5-8 0-13 5z" fill=${HAIR}/></g></g>`;

const F = "#1a110b"; // furniture
const window_ = (x: number, y: number, w: number, h: number) => svg`<rect class="pane" x=${x} y=${y} width=${w} height=${h}/><path class="frame" d="M${x} ${y}h${w}v${h}h-${w}zM${x + w / 2} ${y}v${h}"/><path class="beam" d="M${x} ${y + h}h${w}l${w * 0.7} ${270 - y - h}h-${w}z"/>`;
const room = (name: string, x: number, w: number, cx: number, cy: number, r: number) => svg`<radialGradient id="g-${name}" gradientUnits="userSpaceOnUse" cx=${cx} cy=${cy} r=${r}><stop class="hot" offset="0"/><stop class="hot" offset=".45" stop-opacity=".62"/><stop class="hot" offset="1" stop-opacity=".12"/></radialGradient><rect class="lamp ${name}" x=${x} y="24" width=${w} height="246" fill="url(#g-${name})"/>`;

export class TarsDay extends LitElement {
  static properties = { plan: { attribute: false }, skip: { attribute: false }, curve: { attribute: false }, look: { type: String }, label: { type: String }, _minute: { state: true }, _playing: { state: true }, _hint: { state: true } };
  plan!: DayPlan;
  skip: Phase[] = [];
  /** how bright and how warm it is at each time */
  curve: Curve = CURVE;
  look: Phase = "waking";
  label = "";
  private _minute = -1;
  private _playing = false;
  private _hint = false;
  private frame = 0;
  private held = false;
  private timer = 0;
  private static shown = false;

  connectedCallback() {
    super.connectedCallback();
    const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (!TarsDay.shown && !calm) this.timer = window.setTimeout(() => { TarsDay.shown = true; this.play(true); }, 900);
  }
  disconnectedCallback() { super.disconnectedCallback(); this.stop(); }
  willUpdate(c: PropertyValues) {
    if (this._minute < 0) this._minute = this.plan[this.look];
    else if ((c.has("plan") || c.has("look")) && !this._playing) { if (this.held) this._minute = this.plan[this.look]; else this.glide(this.plan[this.look]); }
  }
  /** the light that is on right now */
  private get now(): Phase { return this._playing || this.skip.includes(this.look) ? phaseAt(this.plan, this._minute, this.skip) : this.look; }
  private halt() { cancelAnimationFrame(this.frame); clearTimeout(this.timer); }
  private glide(to: number) {
    this.halt();
    const from = xOf(this._minute), way = xOf(to) - from, begin = performance.now();
    if (Math.abs(way) < 0.004) { this._minute = to; return; }
    const step = (t: number) => { const k = Math.min(1, (t - begin) / 650), e = 1 - (1 - k) ** 3; this._minute = k < 1 ? minuteAt(from + way * e) : to; if (k < 1) this.frame = requestAnimationFrame(step); };
    this.frame = requestAnimationFrame(step);
  }
  /** Lets one day pass, in about ten seconds. */
  play(first = false) {
    this.halt();
    this._playing = true; this._hint = false;
    const from = xOf(Math.max(DAY_START, this.plan.early - 40)), begin = performance.now(), long = 10000;
    const step = (t: number) => {
      const k = (t - begin) / long;
      if (k >= 1) { this.stop(); this._hint = first; return; }
      this._minute = minuteAt(from + (0.985 - from) * k);
      const p = this.now;
      if (p !== this.told) { this.told = p; this.dispatchEvent(new CustomEvent<Phase>("pass", { detail: p })); }
      this.frame = requestAnimationFrame(step);
    };
    this.frame = requestAnimationFrame(step);
    addEventListener("pointerdown", this.stop, { capture: true }); addEventListener("keydown", this.stop, { capture: true });
  }
  private told?: Phase;
  stop = () => {
    this.halt();
    removeEventListener("pointerdown", this.stop, { capture: true }); removeEventListener("keydown", this.stop, { capture: true });
    if (!this._playing) return;
    this._playing = false; this.told = undefined;
    this.dispatchEvent(new CustomEvent<Phase | undefined>("pass", { detail: undefined }));
    this.glide(this.plan[this.look]);
  };
  private move(minute: number) { this._hint = false; this.dispatchEvent(new CustomEvent("move", { detail: minute })); }
  private grab(e: PointerEvent) {
    if (e.button || this.skip.includes(this.look)) return;
    e.preventDefault();
    const el = e.currentTarget as HTMLElement, sky = this.renderRoot.querySelector(".way")!.getBoundingClientRect(), box = el.getBoundingClientRect(), grip = e.clientX - (box.left + box.width / 2);
    this.halt(); this.held = true;
    el.setPointerCapture(e.pointerId); el.focus({ preventScroll: true });
    const drag = (m: PointerEvent) => this.move(minuteAt((m.clientX - grip - sky.left) / sky.width));
    const end = () => { this.held = false; el.removeEventListener("pointermove", drag); el.removeEventListener("pointerup", end); el.removeEventListener("pointercancel", end); };
    el.addEventListener("pointermove", drag); el.addEventListener("pointerup", end); el.addEventListener("pointercancel", end);
  }
  private keys(e: KeyboardEvent) {
    const d = { ArrowLeft: -5, ArrowDown: -5, ArrowRight: 5, ArrowUp: 5, PageUp: 30, PageDown: -30 }[e.key];
    if (d && !this.skip.includes(this.look)) { e.preventDefault(); this.move(this.plan[this.look] + d); }
  }
  render() {
    const m = this._minute, now = this.now, l = LIGHT[now], glow = this.curve[now], dim = (v: number) => Math.min(1, v * Math.min(1.5, 0.2 + (0.8 * glow.level) / CURVE[now].level)).toFixed(3), [high, low] = sky(m), sun = daylight(m), [x, y] = place(m), night = 1 - ramp(m, 345, 400) * (1 - ramp(m, 1185, 1240)), [from, to] = limits(this.look);
    const way = Array.from({ length: 41 }, (_, i) => { const [a, b] = place(minuteAt(i / 40)); return `${(a * 100).toFixed(1)},${(b * 100).toFixed(1)}`; }).join(" ");
    return html`<div class="scene ${now} ${this._playing ? "playing" : ""}" style="--high:${high};--low:${low};--sun:${sun};--night:${night};--tone:${tone(glow.kelvin)};--bed:${dim(l.bed)};--kitchen:${dim(l.kitchen)};--living:${dim(l.living)};--path:${dim(l.path)};--f:${l.at}">
      <div class="stars">${[[6, 30], [14, 62], [23, 18], [35, 44], [47, 14], [58, 50], [69, 22], [78, 58], [88, 28], [95, 60]].map(([a, b]) => html`<i style="left:${a}%;top:${b}%"></i>`)}</div>
      <div class="way"><svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><polyline points=${way}/></svg>
        ${PHASES.filter((p) => !this.skip.includes(p)).map((p) => { const [a, b] = place(this.plan[p]); return html`<i class="dot ${p === now ? "on" : ""}" style="left:${a * 100}%;top:${b * 100}%"></i>`; })}
        <button class="sun ${this._hint ? "hint" : ""} ${!this._playing && this.skip.includes(this.look) ? "off" : ""}" role="slider" aria-disabled=${this.skip.includes(this.look)} aria-label=${this.label} aria-valuemin=${from} aria-valuemax=${to} aria-valuenow=${this.plan[this.look]} aria-valuetext=${clock(this.plan[this.look])} style="left:${x * 100}%;top:${y * 100}%" @pointerdown=${this.grab} @keydown=${this.keys}><b>${clock(this._playing ? Math.round(m / 5) * 5 : m)}</b></button></div>
      <div class="ground"></div>
      <svg class="home" viewBox="0 0 960 284" aria-hidden="true">
        <rect x="24" y="24" width="912" height="246" class="dark"/><rect x="24" y="24" width="912" height="246" class="light"/>
        ${window_(52, 62, 66, 62)}${window_(350, 58, 74, 66)}${window_(654, 56, 104, 72)}
        ${room("bed", 24, 296, 178, 122, 210)}${room("kitchen", 320, 300, 476, 116, 220)}${room("living", 620, 316, 868, 134, 250)}
        <ellipse class="path" cx="330" cy="268" rx="120" ry="16"/><ellipse class="path" cx="470" cy="268" rx="90" ry="12"/>
        <g fill=${F}><path d="M178 24v0M172 118h12l8 20h-28z"/><path d="M476 24v64" stroke=${F} stroke-width="3"/><path d="M448 112a28 24 0 0 1 56 0z"/><path d="M868 124v144M850 268h36" stroke=${F} stroke-width="4"/><path d="M850 98h36l12 34h-60z"/>
          <rect x="142" y="176" width="9" height="94" rx="4"/><rect x="148" y="230" width="160" height="24" rx="7"/><path d="M296 250h8v20h-8z"/><path d="M92 226h40v44H92z"/>
          <path d="M398 206h128v8H398zM406 214h6v56h-6zM512 214h6v56h-6z"/><path d="M556 190h64v80h-64zM322 60"/>
          <rect x="690" y="186" width="160" height="50" rx="12"/><rect x="684" y="222" width="172" height="36" rx="9"/><rect x="676" y="206" width="22" height="54" rx="9"/><rect x="842" y="206" width="22" height="54" rx="9"/><path d="M694 258h8v12h-8zM838 258h8v12h-8z"/>
          <path d="M906 236h22l-3 34h-16z"/><path d="M917 238q-16-18-12-38 13 8 13 26 1-20 13-26 3 22-13 38z"/></g>
        <rect x="156" y="212" width="44" height="19" rx="8" fill="#d9cbb4"/><rect x="95" y="208" width="34" height="18" rx="4" fill="#0f0a07"/><text x="112" y="221" class="alarm">${clock(m)}</text>
        <g class="bulb bed"><ellipse cx="178" cy="139" rx="12" ry="3"/></g><g class="bulb kitchen"><ellipse cx="476" cy="113" rx="22" ry="4"/></g><g class="bulb living"><path d="M850 98h36l12 34h-60z"/></g>
        <g class="pot"><path d="M568 172h34v14q0 4-4 4h-26q-4 0-4-4z" fill="#8d8172"/><path d="M564 174h42" stroke="#8d8172" stroke-width="3"/><g class="steam" fill="none" stroke="#fff3dc" stroke-width="2.500" stroke-linecap="round"><path d="M578 164q-5-7 0-13t0-13"/><path d="M592 164q-5-7 0-13t0-13"/></g></g>
        ${FIGURES}
        <path d="M318 24v164M620 24v164" class="wall thin"/><path d="M24 270V24h912v246" class="wall"/><path d="M8 24h944" class="wall roof"/><rect y="268" width="960" height="16" class="floor"/>
      </svg></div>`;
  }
  static styles = css`
    :host { display: block; container-type: inline-size; user-select: none; -webkit-user-select: none; }
    .scene { --w: clamp(600px, 80cqw, 840px); --h: calc(var(--w) * .2958); position: relative; overflow: hidden; height: calc(var(--h) + 114px); background: linear-gradient(var(--high), var(--low) 88%); }
    .stars { position: absolute; inset: 0 0 auto; height: 150px; opacity: var(--night); } .stars i { position: absolute; width: 2.5px; height: 2.5px; border-radius: 50%; background: #fff; opacity: .7; }
    .way { position: absolute; left: 44px; right: 44px; top: 42px; height: 56px; } .way svg { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; } polyline { fill: none; stroke: #fff; stroke-opacity: .34; stroke-width: 1.5; stroke-dasharray: 2 6; stroke-linecap: round; vector-effect: non-scaling-stroke; }
    .dot { position: absolute; width: 9px; height: 9px; margin: -4.5px; border-radius: 50%; background: #fff; opacity: .55; transition: opacity .3s, transform .3s; } .dot.on { opacity: 1; }
    .sun { position: absolute; width: 64px; height: 64px; margin: -32px; padding: 0; border: 0; border-radius: 50%; background: none; cursor: grab; touch-action: none; font: inherit; color: #2a1a0a; -webkit-tap-highlight-color: transparent; } .sun:active { cursor: grabbing; } .sun.off { opacity: .35; cursor: default; }
    .sun::before, .sun::after { content: ""; position: absolute; inset: 4px; border-radius: 50%; } .sun::before { background: #ffd98f; box-shadow: 0 0 34px 8px rgba(255, 200, 110, .55), 0 2px 10px rgba(0, 0, 0, .25); opacity: calc(1 - var(--night)); } .sun::after { background: #e9e6dc; box-shadow: 0 0 24px 2px rgba(220, 225, 255, .35), 0 2px 10px rgba(0, 0, 0, .35); opacity: var(--night); }
    .sun b { position: absolute; inset: 0; z-index: 1; display: grid; place-items: center; font-weight: 600; font-size: 14.5px; letter-spacing: -.02em; font-variant-numeric: tabular-nums; } .sun:focus-visible { outline: 2px solid #fff; outline-offset: 1px; }
    .sun.hint { animation: nudge 1.5s ease-in-out 3; } @keyframes nudge { 30% { transform: translate(16px, -4px); } 65% { transform: translate(-12px, 4px); } }
    .ground { position: absolute; left: 0; right: 0; bottom: 0; height: calc(var(--h) * .06); background: #17110c; }
    .home { position: absolute; bottom: 0; left: max(0px, (100cqw - var(--w)) / 2); width: var(--w); height: var(--h); display: block; transform: translateX(calc(-1 * clamp(0px, var(--f) * var(--w) - 50cqw, max(0px, var(--w) - 100cqw)))); transition: transform .9s cubic-bezier(.3, 0, .2, 1); }
    .dark { fill: #2a211c; } .light { fill: color-mix(in oklab, var(--low), #f3ead8 45%); opacity: calc(var(--sun) * .52); } .pane { fill: var(--low); } .frame { fill: none; stroke: #e3d6bf; stroke-width: 3; } .beam { fill: #fff6dc; opacity: calc(var(--sun) * .2); }
    .hot { stop-color: var(--tone); transition: stop-color .6s; } .lamp { transition: opacity .7s; } .lamp.bed { opacity: var(--bed); } .lamp.kitchen { opacity: var(--kitchen); } .lamp.living { opacity: var(--living); }
    .bulb { fill: #fff4dc; transition: opacity .7s; } .bulb.bed { opacity: var(--bed); } .bulb.kitchen { opacity: var(--kitchen); } .bulb.living { fill: var(--tone); opacity: var(--living); } .path { fill: #ff8a42; opacity: calc(var(--path) * .75); filter: blur(6px); transition: opacity .7s; }
    .waking .lamp.bed, .waking .bulb.bed { animation: dawn 4.5s ease-in-out infinite alternate; } @keyframes dawn { from { opacity: .3; } to { opacity: .95; } }
    .alarm { fill: #ffb765; font: 600 11.5px/1 ui-monospace, Menlo, monospace; text-anchor: middle; }
    .wall { fill: none; stroke: #e3d6bf; stroke-width: 6; } .wall.thin { stroke-width: 4; } .wall.roof { stroke-width: 9; stroke-linecap: round; } .floor { fill: #17110c; }
    .who { opacity: 0; transition: opacity .5s; } .early .who.early, .early .who.sleep, .waking .who.waking, .active .who.active, .day .who.day, .evening .who.evening, .winddown .who.winddown, .night .who.sleep { opacity: 1; }
    .breath { animation: breath 3.6s ease-in-out infinite alternate; transform-box: fill-box; transform-origin: 50% 100%; } @keyframes breath { to { transform: scaleY(1.08); } }
    .stretch { animation: stretch 2.2s ease-in-out infinite alternate; transform-box: fill-box; transform-origin: 50% 100%; } @keyframes stretch { from { transform: scaleY(.7); } }
    .pot { opacity: 0; transition: opacity .5s; } .evening .pot { opacity: 1; } .steam { animation: steam 2s ease-in-out infinite; } @keyframes steam { 50% { transform: translateY(-4px); opacity: .5; } }
    @media (max-width: 600px) { .way { left: 36px; right: 36px; } }
    @media (prefers-reduced-motion: reduce) { * { animation: none !important; transition: none !important; } }
  `;
}
if (!customElements.get("tars-day")) customElements.define("tars-day", TarsDay);
