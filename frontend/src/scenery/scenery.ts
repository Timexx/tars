// <tars-scenery>: the picture behind the large statement. It measures its own place and shows what fits there: high beside the
// page of a computer, flat on a phone, wide on an upright tablet, small in the settings. It never stands still, and what
// changes in the home changes in the picture without drawing it anew: colours, windows, bulbs.
import { LitElement, css, html, nothing, unsafeCSS } from "lit";
import { NATURE, type Picture } from "../core/model";
import { still } from "../ui/motion";
import { aurora, stream, type Rgb3, type View } from "./light";
import { penguinStyle } from "./penguin";
import { f, rnd } from "./shapes";
import { boxOf, layersOf, tones, type Light, type Scene } from "./scenes";

/** What the picture has to know about the home. */
export interface Look {
  picture: Picture;
  animals: boolean;
  sky: Light;
  snow: "now" | "soon" | null;
  away: boolean;
  /** for each room with lamps the colour of its light, as `rgb(…)`, or "" while it is dark */
  rooms: string[];
  /** see `Scene.way` */
  way: Scene["way"];
}

/** Without any light the pictures of light take their colours from the time of day. */
const REST: Record<Light, string[]> = { day: ["rgb(159 180 226)", "rgb(111 140 196)", "rgb(143 134 216)", "rgb(120 170 196)"], dusk: ["rgb(150 92 76)", "rgb(112 82 128)", "rgb(128 72 60)", "rgb(98 88 140)"], dark: ["rgb(127 143 208)", "rgb(95 119 184)", "rgb(154 143 200)", "rgb(111 140 196)"] };
const FEWEST = 6, MOST = 12, FADE = 1400, FRAME = 30, BEGIN = 40;
/** The northern lights are soft and need no more dots than this from side to side. */
const AURORA = 900;
/** On the string of lights hangs at least a handful of bulbs. In a small home a room has several, in a large one several share one. */
export const bulbsFor = (rooms: number) => Math.min(MOST, Math.max(FEWEST, rooms));
export const roomsOf = (bulb: number, bulbs: number, rooms: number) => (rooms <= bulbs ? (rooms ? [bulb % rooms] : []) : Array.from({ length: rooms }, (_, r) => r).filter((r) => r % bulbs === bulb));
export const viewOf = (width: number, height: number): View => { const k = height / Math.max(1, width); return k > 1 ? "tall" : k < .52 ? "wide" : "phone"; };
const numbers = (c: string): Rgb3 => { const n = (c.match(/[\d.]+/g) ?? []).map(Number); return n.length >= 3 ? [n[0], n[1], n[2]] : [255, 190, 122]; };
const mixed = (a: Rgb3, b: Rgb3, k: number) => a.map((x, i) => x + (b[i] - x) * k) as Rgb3;

/** Snow in three depths, each a sheet of flakes that repeats: how wide and high the sheet is, how long it falls and how long it
 *  sways to one side. Then how many flakes, how small and how large, and how clear. */
const SNOWFALL = [[410, 330, 44, 9, 26, .5, .9, .5], [680, 470, 38, 7, 26, .9, 1.4, .7], [760, 610, 32, 6, 16, 1.5, 2.2, .8]];
const flakes = unsafeCSS(SNOWFALL.map(([w, h, , , n, small, large, clear], i) => { const r = rnd(7 + i * 5); return `.s${i} b{opacity:${clear};background-image:${Array.from({ length: n }, () => { const s = small + r() * (large - small); return `radial-gradient(circle at ${Math.round(r() * w)}px ${Math.round(r() * h)}px, var(--fl) ${f(s)}px, transparent ${f(s + .7)}px)`; }).join(",")}}`; }).join("\n"));

export class TarsScenery extends LitElement {
  static properties = { look: { attribute: false }, tile: { type: Boolean, reflect: true }, _view: { state: true } };
  look!: Look;
  /** one of many in the settings: it does not move */
  tile = false;
  private _view?: View;
  private key = "";
  private frame = 0;
  private last = 0;
  private clock = BEGIN;
  private cost = 0;
  /** dots of the screen for each px */
  private dots = 1;
  /** the colours of the flow glide from those that were to those that are */
  private from: Rgb3[] = [];
  private to: Rgb3[] = [];
  private turned = 0;
  private size = new ResizeObserver(() => this.measure());

  connectedCallback() { super.connectedCallback(); this.size.observe(this); if (this.hasUpdated) this.run(); }
  disconnectedCallback() { super.disconnectedCallback(); this.size.disconnect(); cancelAnimationFrame(this.frame); this.frame = 0; }
  private measure() {
    const { width, height } = this.getBoundingClientRect();
    if (width && height) this._view = this.tile ? "tile" : viewOf(width, height);
    this.fit();
  }
  /** What is painted has a dot for every dot of the screen, also after the place has become larger or the window has moved to a finer screen. */
  private fit() {
    const { width, height } = this.getBoundingClientRect();
    if (!width || !height || !this._view) return;
    this.dots = devicePixelRatio;
    for (const c of this.renderRoot.querySelectorAll("canvas")) {
      const [, , w, h] = boxOf(this.look.picture, this._view), k = Math.max((width + 2) / w, (height + 2) / h) * this.dots, fine = c.dataset.of === "aurora" ? Math.min(1, AURORA / (w * k)) : 1;
      const x = Math.round(w * k * fine), y = Math.round(h * k * fine);
      if (c.width !== x || c.height !== y) { c.width = x; c.height = y; }
    }
  }
  private get lit() { return this.look.rooms.filter(Boolean); }
  private scene(view: View): Scene {
    const { picture, sky, snow, away, animals, rooms, way } = this.look;
    const nature = (NATURE as readonly string[]).includes(picture);
    return { view, sky, snow: nature && snow === "now", cold: nature && snow !== null, away, animals, dim: !this.lit.length, bulbs: bulbsFor(rooms.length), way };
  }
  updated() {
    if (!this._view) { this.measure(); if (!this._view) return; }
    const { picture } = this.look, s = this.scene(this._view), nature = (NATURE as readonly string[]).includes(picture);
    // only what is drawn differently counts, so a lamp that changes does not begin the picture anew
    const key = JSON.stringify([picture, s.view, s.sky, s.animals, ...(nature ? [s.snow, s.cold, s.away] : []), ...(picture === "lights" ? [s.bulbs] : []), ...(picture === "arc" ? [s.way.up, Math.round(s.way.k * 60), s.way.marks] : []), s.dim && s.sky === "dusk"]);
    if (key !== this.key) this.draw(picture, s, !!this.key);
    this.key = key;
    this.shine(s);
    this.run();
  }
  /** The new picture comes up over the old one. */
  private draw(picture: Picture, s: Scene, gently: boolean) {
    const box = this.renderRoot.querySelector<HTMLElement>(".all")!, old = [...box.children], el = document.createElement("div"), view = [...boxOf(picture, s.view)].map((n) => +n.toFixed(1)).join(" ");
    el.className = `cv ${s.view} ${s.sky} ${picture} ${s.snow ? "white" : ""}`;
    el.style.cssText = tones(picture, s.sky, s.dim);
    // the text comes from scenes.ts alone, nothing from the home is in it
    el.innerHTML = layersOf(picture, s).map((l) => typeof l === "string" ? `<canvas data-of="${l}"></canvas>` : `<svg class="${l.moves ? "moves" : ""}" viewBox="${view}" preserveAspectRatio="xMidY${s.view === "tall" ? "Max" : "Mid"} slice">${l.svg}</svg>`).join("") + (s.snow ? SNOWFALL.map(([w, h, t, p], i) => `<div class="snow s${i}"><b style="--w:${w}px;--h:${h}px;--t:${t}s;--p:${p}s"></b></div>`).join("") : "");
    box.append(el);
    this.fit();
    const fade = gently && !this.tile && !still();
    if (fade) el.animate([{ opacity: 0 }, { opacity: 1 }], { duration: FADE, easing: "ease-in-out" });
    for (const x of old) if (fade) setTimeout(() => x.remove(), FADE); else x.remove();
  }
  /** The light of the home: which windows and bulbs shine, and in which colours. */
  private shine(s: Scene) {
    const { rooms, sky } = this.look, lit = this.lit, colors = lit.length ? lit : REST[sky], all = this.renderRoot.querySelector<HTMLElement>(".all")!;
    all.classList.toggle("lit-home", lit.length > 0);
    for (let i = 0; i < 4; i++) all.style.setProperty(`--c${i}`, colors[Math.floor((i * colors.length) / 4)] ?? colors[0]);
    // four windows share all rooms
    for (const el of all.querySelectorAll<SVGElement>("[data-w]")) el.classList.toggle("on", rooms.some((c, r) => c && r % 4 === +el.dataset.w!));
    for (const el of all.querySelectorAll<SVGElement>("[data-b]")) {
      const c = roomsOf(+el.dataset.b!, s.bulbs, rooms.length).map((r) => rooms[r]).find(Boolean);
      el.classList.toggle("on", !!c);
      // one that goes out fades in its own colour
      if (c) el.style.setProperty("--tint", c);
    }
    const to = [0, 1, 2].map((i) => numbers(colors[Math.floor((i * colors.length) / 3)] ?? colors[0]));
    if (JSON.stringify(to) !== JSON.stringify(this.to)) { this.from = this.to.length ? this.colors() : to; this.to = to; this.turned = performance.now(); }
  }
  private colors() { const k = still() ? 1 : Math.min(1, (performance.now() - this.turned) / FADE); return this.to.map((c, i) => mixed(this.from[i] ?? c, c, k)); }

  // ------------------------------------------------------------------ what is painted all the time

  private paint() {
    const view = this._view;
    if (!view) return;
    if (this.dots !== devicePixelRatio) this.fit();
    for (const c of this.renderRoot.querySelectorAll("canvas")) {
      if (c.dataset.of === "aurora") aurora(c, this.clock * 1.9, boxOf("aurora", view));
      else { const dim = !this.lit.length; stream(c, this.clock, view, this.colors(), this.look.sky === "dark" ? .74 : 1, !dim ? 1 : this.look.sky === "dusk" ? .62 : .8, this.dots); }
    }
  }
  private run() {
    cancelAnimationFrame(this.frame); this.frame = 0;
    if (!this.renderRoot.querySelector("canvas")) return;
    this.paint();
    if (this.tile || still()) return;
    this.last = performance.now();
    const tick = (now: number) => {
      this.frame = requestAnimationFrame(tick);
      // a slow device paints less often, so that the page stays quick under the finger
      if (now - this.last < Math.max(FRAME, this.cost * 4)) return;
      this.clock += Math.min(.2, (now - this.last) / 1000);
      this.last = now;
      const seen = this.getBoundingClientRect();
      if (seen.bottom <= 0 || seen.top >= innerHeight) return;
      const begin = performance.now();
      this.paint();
      this.cost = this.cost * .8 + (performance.now() - begin) * .2;
    };
    this.frame = requestAnimationFrame(tick);
  }
  render() { return this.look ? html`<div class="all" aria-hidden="true"></div>` : nothing; }
  static styles = [penguinStyle, flakes, css`
    :host { display: block; overflow: hidden; contain: strict; pointer-events: none; } .all, .cv { position: absolute; inset: 0; } /* a little larger than the place, or the layers shimmer through each other at its edge */ svg, canvas { position: absolute; inset: -1px; width: calc(100% + 2px); height: calc(100% + 2px); display: block; } .cv { isolation: isolate; } canvas { object-fit: cover; } .tall canvas { object-position: 50% 100%; } .moves { will-change: transform; }
    /* flat pictures run out into the page below */
    .phone, .wide { mask: linear-gradient(#000 76%, transparent 98%); }
    canvas[data-of="flow"] { mask: linear-gradient(transparent 34%, #000 52%, #000 84%, transparent 98%); } :is(.phone, .tile, .wide) canvas[data-of="flow"] { mask: linear-gradient(transparent 2%, #000 24%, #000 72%, transparent 98%); }
    .lit { fill: var(--lit); } .cap, .snowy { fill: #c3c6e6; } .cv:not(.white, .mountains) .cap { fill: #6a5460; } :is(.day, .dusk) .snowy { fill: #f3e4d6; } .ice { fill: var(--ice); } .ice1 { fill: var(--ice1); } .ice2 { fill: var(--ice2); } .ice3 { fill: var(--ice3); }
    .white .lit { fill: #eceefa; } .white.dark .lit { fill: #ccd0ee; } .white.mountains .lit { opacity: .72; } .white.mountains.dark .lit { opacity: .6; }
    /* the light of the home */
    .pane { fill: #1d171f; transition: fill 1.2s; } .pane.on { fill: #ffd08a; filter: drop-shadow(0 0 5px #ffb45ecc); } .lamp { fill: #51474e; } .lamp.on { fill: #ffe2ad; } .warm { opacity: 0; transition: opacity 1.2s; } .lit-home .warm { opacity: 1; }
    .shine { opacity: 0; transition: opacity .9s; } .on > .shine { opacity: 1; } .shine path, .shine circle, .shine stop { transition: fill .9s, stop-color .9s; } .party circle { transition: fill 1.4s, stroke 1.4s; } .party { transition: opacity 1.4s; } :not(.lit-home) > .dusk .party { opacity: .72; }
    .snow { position: absolute; inset: -10% 0 0; overflow: hidden; --fl: #fff0de; mask: linear-gradient(transparent, #000 22%, #000 76%, transparent 98%); } .dark .snow { --fl: #dfe2f6; } /* not behind the words */ .tall .snow { mask: linear-gradient(transparent 38%, #000 62%, #000 80%, transparent 88%); }
    .snow b { position: absolute; left: -40px; right: -40px; top: calc(var(--h) * -1); bottom: 0; background-size: var(--w) var(--h); animation: fall var(--t) linear infinite, sway var(--p) ease-in-out infinite alternate; } @keyframes fall { to { transform: translateY(var(--h)); } } @keyframes sway { from { translate: -12px 0; } to { translate: 12px 0; } }
    /* sky */
    .tw { animation: tw 4.5s ease-in-out infinite alternate; animation-delay: calc(var(--i) * -.7s); } @keyframes tw { to { opacity: .12; } } /* always with the wind, never back: one that fades away on the right comes up again on the left */ .cloud { animation: cloud 96s linear infinite; animation-delay: calc(-38s - var(--i) * 29s); } @keyframes cloud { 0% { transform: translateX(-84px); opacity: 0; } 16%, 84% { opacity: 1; } 100% { transform: translateX(84px); opacity: 0; } }
    .shoot { opacity: 0; animation: shoot 17s linear infinite; } @keyframes shoot { 0%, 60% { opacity: 0; transform: translate(120px, -44px); } 61% { opacity: 1; } 65%, 100% { opacity: 0; transform: translate(-40px, 15px); } } .rays path { animation: rays 13s ease-in-out infinite alternate; animation-delay: calc(var(--i) * -4s); } @keyframes rays { to { opacity: .35; } }
    .drift { animation: dr 24s ease-in-out infinite alternate; } .drift.back { animation-duration: 29s; animation-direction: alternate-reverse; } @keyframes dr { from { transform: translateX(-34px); } to { transform: translateX(34px); } } .wisp { opacity: .3; animation: wisp 7.5s linear infinite; animation-delay: calc(var(--i) * -2.5s); } @keyframes wisp { 0% { opacity: 0; transform: translate(-4px, 1px); } 40% { opacity: .5; } 100% { opacity: 0; transform: translate(30px, -5px); } } .sand { stroke-dasharray: 46 200; stroke-dashoffset: 46; opacity: .34; animation: sand 11s linear infinite; animation-delay: calc(var(--i) * -3.7s); } @keyframes sand { to { stroke-dashoffset: -200; } }
    .puff { opacity: 0; animation: puff 9s linear infinite; animation-delay: calc(var(--i) * -1.8s); } @keyframes puff { 0% { opacity: 0; transform: translate(0, 0) scale(.35); } 18% { opacity: .5; } 100% { opacity: 0; transform: translate(17px, -44px) scale(2.5); } }
    .breath { transform-box: fill-box; transform-origin: center; animation: breath 9s ease-in-out infinite alternate; } @keyframes breath { from { opacity: .72; transform: scale(.94); } to { opacity: 1; transform: scale(1.05); } } .ar { animation: ar 9s ease-in-out infinite alternate; animation-delay: calc(var(--i) * .35s - 9s); } @keyframes ar { from { opacity: .86; } }
    /* water and ice */
    .gl { transform-box: fill-box; transform-origin: center; animation: gl 3.4s ease-in-out infinite alternate; animation-delay: calc(var(--i) * -.53s); } @keyframes gl { from { transform: scaleX(.62); opacity: .45; } to { transform: scaleX(1.12); } } .wv { animation: wv 16s linear infinite; } .w2 { animation-duration: 22s; animation-direction: reverse; } .w3 { animation-duration: 27s; } @keyframes wv { to { transform: translateX(var(--len)); } }
    .foam { animation: foam 5s ease-in-out infinite alternate; } @keyframes foam { from { opacity: .24; } to { opacity: .5; } } .beam { animation: beam 11s ease-in-out infinite alternate; } @keyframes beam { from { transform: scaleX(1); } to { transform: scaleX(-1); } }
    .ice-way { transform: translateX(calc(var(--from) + (var(--to) - var(--from)) * var(--at))); animation: ice-way var(--t) linear infinite; animation-delay: calc(var(--at) * var(--t) * -1); } @keyframes ice-way { from { transform: translateX(var(--from)); } to { transform: translateX(var(--to)); } } .ice-bob { animation: bob 7s ease-in-out infinite alternate; animation-delay: calc(var(--i) * -2.3s); } @keyframes bob { from { transform: translateY(-.7px) rotate(-.7deg); } to { transform: translateY(.9px) rotate(.8deg); } }
    .boat { transform: translate(512px, 139px); animation: boat 60s ease-in-out infinite alternate; } @keyframes boat { to { transform: translate(600px, 139px); } } .gulls { animation: gulls 34s ease-in-out infinite alternate; } @keyframes gulls { from { transform: translate(-16px, 4px); } to { transform: translate(26px, -6px); } }
    /* animals */
    .wolf .head { transform-origin: 30px 36px; animation: howl 15s ease-in-out infinite; } .wolf .tail { transform-origin: 54px 33px; animation: tail 7.5s ease-in-out infinite alternate; } @keyframes howl { 0%, 8%, 74%, 100% { transform: rotate(-23deg); } 20%, 60% { transform: none; } 32%, 48% { transform: rotate(3deg); } 40% { transform: rotate(1deg); } } @keyframes tail { from { transform: rotate(-3deg); } to { transform: rotate(6deg); } }
    .whale { transform: translate(var(--x), 172px); } .whale-t { transform: translateY(5px); animation: whale 14s ease-in-out infinite; } @keyframes whale { 0%, 14% { transform: translateY(42px) rotate(-12deg); } 30% { transform: translateY(5px); } 46% { transform: translateY(3px) rotate(4deg); } 64%, 100% { transform: translateY(44px) rotate(12deg); } } .whale-r { animation: ring 14s ease-out infinite; } @keyframes ring { 0%, 16% { opacity: 0; transform: scale(.4); } 30%, 55% { opacity: 1; transform: none; } 80%, 100% { opacity: 0; transform: scale(1.7); } }
    .fly { fill: #ffe08a; animation: fly 9s ease-in-out infinite alternate; animation-delay: calc(var(--i) * -1.3s); } .fly circle { animation: blink 3.2s ease-in-out infinite; animation-delay: calc(var(--i) * -.8s); } @keyframes fly { to { transform: translate(var(--dx), var(--dy)); } } @keyframes blink { 0%, 100% { opacity: .08; } 45% { opacity: 1; } }
    .owl-f { animation: look 11s ease-in-out infinite; } @keyframes look { 0%, 30%, 100% { transform: none; } 36%, 52% { transform: translateX(-2.6px); } 60%, 82% { transform: translateX(2.4px); } } .owl-e { transform-origin: 0 -25px; animation: wink 5.2s linear infinite; } @keyframes wink { 0%, 93%, 100% { transform: none; } 96.5% { transform: scaleY(.08); } }
    .caravan { animation: cara 70s ease-in-out infinite alternate; } @keyframes cara { from { transform: translateX(16px); } to { transform: translateX(-16px); } } .cm-a, .cm-b { transform-origin: 42px -30px; animation: step 1.9s ease-in-out infinite alternate; animation-delay: calc(var(--i) * -.6s); } .cm-b { animation-direction: alternate-reverse; } @keyframes step { from { transform: skewX(-4.5deg); } to { transform: skewX(4.5deg); } } .cm-h { transform-origin: 20px -31px; animation: nod 1.9s ease-in-out infinite alternate; animation-delay: calc(var(--i) * -.6s); } @keyframes nod { from { transform: rotate(-1.5deg); } to { transform: rotate(3deg); } }
    .ms-h { transform-origin: 30px -34px; animation: drink 18s ease-in-out infinite; } @keyframes drink { 0%, 34%, 88%, 100% { transform: none; } 48%, 74% { transform: rotate(-46deg) translate(2px, 2px); } } .cat-t { transform-origin: 8px -4px; animation: cat 4.5s ease-in-out infinite alternate; } @keyframes cat { from { transform: rotate(-7deg); } to { transform: rotate(12deg); } }
    /* the string of lights. A breeze comes from the left: every bulb and every twig feels it a little later than the one before */
    .bk { animation: bk 24s ease-in-out infinite alternate; animation-delay: calc(var(--i) * -4.7s); } @keyframes bk { from { transform: translate(-7px, 3px); } to { transform: translate(8px, -5px); } } .bulb { animation: swing 6.5s ease-in-out infinite alternate; animation-delay: calc(var(--i) * -1.1s); } @keyframes swing { from { transform: rotate(-2.6deg); } to { transform: rotate(2.6deg); } }
    .day .bulb { animation: gust 8.5s ease-in-out infinite; animation-delay: calc(var(--i) * .34s - 17s); } @keyframes gust { 0%, 100% { transform: rotate(-1deg); } 18% { transform: rotate(-9deg); } 30% { transform: rotate(5deg); } 43% { transform: rotate(-5.5deg); } 56% { transform: rotate(3deg); } 70% { transform: rotate(-2.5deg); } 85% { transform: rotate(1.2deg); } }
    .day .rope { animation: rope 8.5s ease-in-out infinite; animation-delay: calc(var(--i) * .9s - 17s); } @keyframes rope { 0%, 100% { transform: none; } 22% { transform: translate(3px, -2.4px) skewX(-1.2deg); } 38% { transform: translate(-1.4px, 1px) skewX(.6deg); } 56% { transform: translate(1.6px, -1px) skewX(-.5deg); } 76% { transform: translate(-.6px, .4px); } }
    .twig { animation: twig 9s ease-in-out infinite alternate; animation-delay: calc(var(--i) * -2.1s); } @keyframes twig { from { transform: rotate(-1deg); } to { transform: rotate(1.2deg); } } .day .twig { animation: twig-gust 8.5s ease-in-out infinite; animation-delay: calc(var(--i) * .5s - 17s); } @keyframes twig-gust { 0%, 100% { transform: none; } 20% { transform: rotate(calc(var(--to) * 4deg)); } 34% { transform: rotate(calc(var(--to) * -2deg)); } 48% { transform: rotate(calc(var(--to) * 2.6deg)); } 66% { transform: rotate(calc(var(--to) * -1deg)); } 82% { transform: rotate(calc(var(--to) * .8deg)); } }
    .leaf-way { opacity: 0; animation: leaf-way 25.5s linear infinite; animation-delay: calc(var(--i) * -8.5s); } @keyframes leaf-way { 0% { transform: translate(0, 0); opacity: 1; } 12% { transform: translate(calc(var(--to) * .34), -14px); } 20% { transform: translate(calc(var(--to) * .5), 10px); } 32% { transform: translate(var(--to), 34px); opacity: 1; } 33%, 100% { transform: translate(var(--to), 34px); opacity: 0; } } .leaf-turn { animation: leaf-turn 3.1s ease-in-out infinite alternate; } @keyframes leaf-turn { from { transform: rotate(-50deg); } to { transform: rotate(70deg) scaleY(.5); } }
    :host([tile]) .cv * { animation: none; } :host([tile]) :is(.puff:nth-child(3), .fly circle) { opacity: .45; }
    @media (prefers-reduced-motion: reduce) { .cv * { animation: none !important; } }
  `];
}
if (!customElements.get("tars-scenery")) customElements.define("tars-scenery", TarsScenery);
declare global { interface HTMLElementTagNameMap { "tars-scenery": TarsScenery } }
