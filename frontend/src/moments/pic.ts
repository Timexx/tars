// <tars-moment-pic>: a light moment as a picture. The lamps of the room, seen from the sofa: some above, some below, each with
// the light it has at this point in time. It plays by itself, or somebody moves through it.
import { LitElement, css, html, svg, type PropertyValues } from "lit";
import { heightAt, spots, type Height } from "../core/compose";
import { nameOf, type Glow, type Inventory, type Moment, type Phase, type Settings } from "../core/model";
import { lengthOf, resolve, value, type Cue, type Shine } from "../core/moment";
import { cssOf, rgbOf } from "../core/tone";
import { glow, still } from "../ui/motion";
import { style } from "../ui/style";

/** Longer ones are shown faster, or nobody would wait for the end. */
const LONGEST = 12_000, FAST = 9000, REST = 1600, DARK = 700;
/** How long it takes on the screen, and in the room when it is only tried out. */
export const shownFor = (length: number) => (length > LONGEST ? FAST : length);
export const colourOf = (s: Shine) => cssOf(s.rgb ?? rgbOf({ k: s.kelvin ?? 2700 }));
/** The eye sees twice as much light as one step. */
export const seen = (level: number) => Math.pow(Math.max(0, level) / 100, 0.45);

const INK = "#120e0c";
/** What stands in the room, as a dark shape in front of the light. */
const things = (room: string) => /sofa|television/.test(room) ? svg`<path d="M92 98q0-9 9-9h118q9 0 9 9v11h8q8 0 8 8v17H76v-17q0-8 8-8h8z"/><path d="M262 134V96m0 0q-13-4-14-17 13 1 14 17zm0-6q13-3 14-15-12 1-14 15z" stroke=${INK} stroke-width="2"/>`
  : /shower|bath/.test(room) ? svg`<path d="M70 94h180q4 0 4 4t-4 4h-3q-3 26-22 26H95q-19 0-22-26h-3q-4 0-4-4t4-4z"/><path d="M92 127h8l-3 7h-5zM220 127h8v7h-5z"/><path d="M236 94V72q0-8 8-8t8 8v3" fill="none" stroke=${INK} stroke-width="3.4" stroke-linecap="round"/>`
  : /bed/.test(room) ? svg`<path d="M84 74q0-6 6-6h140q6 0 6 6v32H84z"/><path d="M78 108q0-7 7-7h150q7 0 7 7v26H78z"/>`
  : /pot|counter|stove/.test(room) ? svg`<path d="M60 98h200v36H60z"/><path d="M52 92h216v7H52zM140 84h28v8h-28zM168 85h12v2h-12z"/>`
  : /silverware|desk/.test(room) ? svg`<path d="M96 96h128v7H96zM104 103h6v31h-6zM210 103h6v31h-6z"/><path d="M80 82h5v52h-5zM85 106h16v4H85zM235 82h5v52h-5zM219 106h16v4h-16z"/>`
  : svg`<path d="M118 112h84v5h-84zM124 117h5v17h-5zM191 117h5v17h-5z"/><path d="M150 112V98m0 0q-9-3-10-12 10 1 10 12zm0-3q9-2 10-11-9 1-10 11z" stroke=${INK} stroke-width="1.600"/>`;

interface Lamp { id: string; name: string; height: Height; strip: boolean; x: number; y: number }

/** A lamp was tapped. `more`: added to those that are chosen already */
export interface Tapped { id: string; more: boolean }
export interface Placing { id: string; all: Record<string, [number, number]> }

export class TarsMomentPic extends LitElement {
  static properties = { inv: { attribute: false }, s: { attribute: false }, moment: { attribute: false }, on: { type: Boolean }, phase: {}, light: { attribute: false }, marked: { attribute: false }, loop: { type: Boolean }, small: { type: Boolean, reflect: true }, words: { attribute: false } };
  inv!: Inventory;
  s!: Settings;
  moment!: Moment;
  on = true;
  phase?: Phase;
  light: Glow = { level: 70, kelvin: 2700 };
  /** lamps that are being worked on */
  marked: string[] = [];
  /** plays again and again while it can be seen */
  loop = false;
  small = false;
  /** what a lamp says to people who can't see it */
  words: (name: string, now: Shine) => string = (name) => name;

  private lamps: Lamp[] = [];
  private cues: Cue[] = [];
  private begin = new Map<string, Shine>();
  private frame = 0;
  private wait = 0;
  private eye?: IntersectionObserver;
  private visible = false;
  /** where it stands, in milliseconds of the moment */
  at = 0;
  playing = false;
  get length() { return lengthOf(this.cues); }

  connectedCallback() {
    super.connectedCallback();
    this.eye = new IntersectionObserver((list) => { this.visible = list.at(-1)!.isIntersecting; if (this.loop) { if (this.visible) this.again(); else this.stop(); } });
    this.eye.observe(this);
  }
  disconnectedCallback() { super.disconnectedCallback(); this.eye?.disconnect(); this.stop(); }

  willUpdate(changed: PropertyValues) {
    if (!["inv", "s", "moment", "on", "phase", "light"].some((k) => changed.has(k))) return;
    const m = this.moment, lamps = m.tracks.flatMap((x) => x.lamps), /* in the order of the home and not of the groups: a lamp stays where it is when groups change */ devices = this.inv.devices.filter((x) => lamps.includes(x.id)), at = spots(this.s, devices);
    this.lamps = devices.map((d) => { const p = at.get(d.id)!; return { id: d.id, name: nameOf(this.s, d), height: heightAt(p.y), strip: d.can === "gradient", ...p }; });
    this.cues = resolve(m, this.on, this.phase, this.light);
    // going off begins where coming on has ended, a moment for a tap often begins in a lit room
    const lit = resolve(m, true, this.phase, this.light), end = lengthOf(lit);
    this.begin = new Map(lamps.map((id) => [id, !this.on ? value(lit, id, end) : m.plays === "button" ? { on: true, level: this.light.level, kelvin: this.light.kelvin } : { on: false, level: 0 }]));
  }
  updated() { if (this.playing) return; if (this.loop && !still() && this.visible) this.again(); else this.seek(this.loop || this.at > this.length || !this.at ? this.length : this.at); }

  /** What a lamp looks like at the point where the picture stands. */
  now(lamp: string): Shine { return value(this.cues, lamp, this.at, this.begin.get(lamp)); }
  /** The same at any other point. */
  then(lamp: string, t: number): Shine { return value(this.cues, lamp, t, this.begin.get(lamp)); }
  seek(t: number) {
    this.at = t;
    let level = 0, warm: Shine | undefined;
    for (const el of this.renderRoot.querySelectorAll<HTMLElement>(".lamp")) {
      const now = this.now(el.dataset.id!), power = now.on ? seen(now.level) : 0;
      el.style.setProperty("--l", power.toFixed(3)); el.style.setProperty("--c", colourOf(now));
      if (power >= level) { level = power; warm = now; }
    }
    // the whole room takes on a little of its brightest lamp
    const room = this.renderRoot.querySelector<HTMLElement>(".pic");
    room?.style.setProperty("--l", level.toFixed(3)); if (warm) room?.style.setProperty("--c", colourOf(warm));
  }
  stop() { cancelAnimationFrame(this.frame); clearTimeout(this.wait); this.playing = false; }
  /** From here to the end. `tick` hears where it is, `done` that it is over. */
  play(from = 0, tick?: (t: number) => void, done?: () => void) {
    this.stop();
    const length = this.length, speed = length / Math.max(1, shownFor(length)), begin = performance.now() - from / speed;
    this.playing = true;
    const step = (time: number) => {
      const t = Math.min(length, Math.max(0, (time - begin) * speed));
      this.seek(t); tick?.(t);
      if (t < length) this.frame = requestAnimationFrame(step); else { this.playing = false; done?.(); }
    };
    this.frame = requestAnimationFrame(step);
  }
  private again() {
    if (still()) { this.seek(this.length); return; }
    this.stop(); this.at = 0; this.seek(0);
    this.wait = window.setTimeout(() => this.play(0, undefined, () => { this.wait = window.setTimeout(() => { if (this.loop && this.visible) this.again(); }, REST); }), DARK);
  }
  /** A lamp is put where it is in the real room. A tap still only chooses it. */
  private moved = false;
  private grab(e: PointerEvent, l: Lamp) {
    if (e.button) return;
    const el = e.currentTarget as HTMLElement, box = this.getBoundingClientRect(), x0 = e.clientX, y0 = e.clientY, both = [...this.renderRoot.querySelectorAll<HTMLElement>(".lamp")].filter((x) => x.dataset.id === l.id);
    let at: [number, number] | undefined;
    this.moved = false;
    const move = (m: PointerEvent) => {
      if (!at) { if (Math.hypot(m.clientX - x0, m.clientY - y0) < 7) return; el.setPointerCapture(e.pointerId); this.moved = true; both.forEach((x) => x.classList.add("held")); }
      at = [l.x + ((m.clientX - x0) / box.width) * 100, l.y + ((m.clientY - y0) / box.height) * 100].map((v, i) => Math.round(Math.min(i ? 92 : 96, Math.max(i ? 6 : 4, v)))) as [number, number];
      both.forEach((x) => { x.style.left = `${at![0]}%`; x.style.top = `${at![1]}%`; });
    };
    const end = (m: Event) => {
      removeEventListener("pointermove", move); removeEventListener("pointerup", end); removeEventListener("pointercancel", end); both.forEach((x) => x.classList.remove("held"));
      if (!at) return;
      if (m.type === "pointercancel") { this.moved = false; both.forEach((x) => { x.style.left = `${l.x}%`; x.style.top = `${l.y}%`; }); } else this.put(l.id, at);
    };
    addEventListener("pointermove", move); addEventListener("pointerup", end); addEventListener("pointercancel", end);
  }
  private push(e: KeyboardEvent, l: Lamp) {
    const d = { ArrowLeft: [-3, 0], ArrowRight: [3, 0], ArrowUp: [0, -4], ArrowDown: [0, 4] }[e.key];
    if (!d) return;
    e.preventDefault(); this.put(l.id, [Math.min(96, Math.max(4, l.x + d[0])), Math.min(92, Math.max(6, l.y + d[1]))]);
  }
  private put(id: string, at: [number, number]) { this.dispatchEvent(new CustomEvent("place", { detail: { id, all: Object.fromEntries(this.lamps.map((l) => [l.id, l.id === id ? at : [l.x, l.y]])) } })); }
  private tell(id: string, more: boolean) { this.dispatchEvent(new CustomEvent<Tapped>("lamp", { detail: { id, more } })); }
  private at_(l: Lamp, body: unknown, layer: string) { return html`<span class="lamp ${layer} ${l.height} ${l.strip ? "strip" : ""} ${this.marked.includes(l.id) ? "marked" : ""} ${l.x < 11 ? "left" : l.x > 89 ? "right" : ""}" data-id=${l.id} style="left:${l.x}%;top:${l.y}%">${body}</span>`; }
  render() {
    // the light falls on the wall, what stands in the room is in front of it, and the lamps themselves can always be touched
    return html`<div class="pic ${this.lamps.length > 12 ? "many" : ""} ${this.marked.length > 4 ? "quiet" : ""}"><i class="wall"></i><i class="floor"></i>${this.lamps.map((l) => this.at_(l, html`<i class="halo"></i>`, "shine"))}
      <svg viewBox="0 0 320 150" preserveAspectRatio="xMidYMax meet" aria-hidden="true"><g fill=${INK} fill-rule="evenodd">${things(this.s.rooms.find((r) => r.id === this.moment.room)?.icon ?? "")}</g></svg>
      ${this.lamps.map((l) => this.at_(l, this.small ? html`<i class="body"></i>` : html`<button aria-pressed=${this.marked.includes(l.id)} aria-label=${this.words(l.name, this.now(l.id))} title=${l.name} @pointerdown=${(e: PointerEvent) => this.grab(e, l)} @keydown=${(e: KeyboardEvent) => this.push(e, l)} @click=${(e: MouseEvent) => { if (!this.moved) this.tell(l.id, e.shiftKey || e.metaKey || e.ctrlKey); this.moved = false; }}><i class="body"></i></button><small aria-hidden="true">${l.name}</small>`, "source"))}</div>`;
  }
  static styles = [style, css`
    :host { display: block; container-type: size; } .pic { --l: 0; --c: #ffc58f; position: relative; width: 100%; height: 100%; overflow: hidden; border-radius: inherit; background: linear-gradient(#17110e, #211813); isolation: isolate; }
    .wall { position: absolute; inset: 0; background: var(--c); opacity: calc(var(--l) * .05); } .floor { position: absolute; inset: 88% 0 0; background: linear-gradient(rgba(8, 5, 4, .62), rgba(8, 5, 4, .35)); } svg { position: absolute; inset: 0 0 2%; width: 100%; height: 98%; pointer-events: none; }
    .lamp { --l: 0; --c: #ffc58f; position: absolute; width: 0; height: 0; } .source { transition: scale .5s var(--spring); } .held { z-index: 3; } .held button { scale: 1.12; cursor: grabbing; box-shadow: inset 0 0 0 2px var(--text), 0 10px 26px rgba(0, 0, 0, .5); }
    .halo { position: absolute; width: 120cqh; height: 120cqh; left: -60cqh; top: -60cqh; background: ${glow("--c")}; opacity: calc(var(--l) * .46); scale: calc(.62 + var(--l) * .38); mix-blend-mode: screen; pointer-events: none; }
    .high .halo { width: 88cqh; left: -44cqh; height: 190cqh; top: -80cqh; } .strip .halo { width: 240cqh; left: -120cqh; height: 90cqh; top: -45cqh; }
    .body { display: block; width: 14px; height: 14px; border-radius: 50%; background: color-mix(in srgb, #fff calc(var(--l) * 45%), color-mix(in srgb, var(--c) calc(18% + var(--l) * 82%), #3b302a)); box-shadow: 0 0 calc(var(--l) * 18px) color-mix(in srgb, var(--c) 70%, transparent); position: relative; }
    .high .body { border-radius: 3px 3px 9px 9px; } .strip .body { width: 58px; height: 7px; border-radius: 4px; }
    :host([small]) .body { position: absolute; width: 8px; height: 8px; margin: -4px; } :host([small]) .strip .body { width: 34px; height: 4px; margin: -2px -17px; }
    button { position: absolute; width: 56px; height: 56px; left: -28px; top: -28px; display: grid; place-items: center; border-radius: 50%; cursor: grab; touch-action: none; transition: transform .5s var(--spring), box-shadow .24s; } .strip button { width: 82px; left: -41px; border-radius: 28px; } button:active { transform: scale(.9); transition-duration: .12s; } .marked button { box-shadow: inset 0 0 0 2px var(--text); background: rgba(20, 14, 10, .3); }
    small { position: absolute; top: 31px; left: -60px; width: 120px; text-align: center; font-size: 12.5px; line-height: 1.2; color: var(--text); text-shadow: 0 1px 4px #000; opacity: 0; transition: opacity .24s; pointer-events: none; } .marked small, button:hover + small, button:focus-visible + small { opacity: .92; } .low small { top: -44px; } /* a low picture: smaller rings, so that the name has its place below */ @container (max-height: 260px) { button { width: 44px; height: 44px; left: -22px; top: -22px; } small { top: 25px; } .low small { top: 25px; } } .left small { left: -14px; text-align: left; } .right small { left: auto; right: -14px; text-align: right; }
    /* thirty lamps: smaller, and no name on top of the next one */
    .many button { width: 32px; height: 32px; left: -16px; top: -16px; } .many .strip button { width: 56px; left: -28px; } .many .body { width: 11px; height: 11px; } .many .strip .body { width: 40px; height: 6px; } .many small { top: 18px; } .many .low small { top: 14px; } .quiet .marked small { opacity: 0; } .quiet .marked button:hover + small { opacity: .92; }
  `];
}
if (!customElements.get("tars-moment-pic")) customElements.define("tars-moment-pic", TarsMomentPic);
