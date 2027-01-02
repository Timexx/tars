// <tars-moment-line>: what happens when. A narrow row for each group of lamps, one below the other in a fine grid of time. In it
// the light itself: it rises where the lamps come on, in the colour they get, and stays faintly after that. A step is moved
// with the finger, its ends make it longer or shorter. A group opens into its lamps. Lamps and groups are dragged by their name:
// to another place, into another group, or out into a new one. Made for thirty lamps.
import { LitElement, css, html, nothing, svg, type PropertyValues } from "lit";
import { repeat } from "lit/directives/repeat.js";
import type { Glow, Moment, Phase, Step } from "../core/model";
import { goalOf, isOff, lengthOf, resolve, stepsOf, value, type Cue, type Shine } from "../core/moment";
import type { Say } from "../core/texts";
import { icon } from "../ui/icons";
import { still } from "../ui/motion";
import { style } from "../ui/style";
import { levelOf } from "./edit";
import { colourOf, seen } from "./pic";

const S = 1000, MIN = 60 * S;
const SPANS = [2, 3, 4, 5, 6, 8, 10, 15, 20, 30, 45, 60, 90, 120, 180, 300, 600, 900, 1200, 1800, 2700, 3600, 5400, 7200].map((s) => s * S);
const TICKS = [0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800].map((s) => s * S);
/** How much time the picture shows: a little more than it takes. */
export const spanOf = (length: number) => SPANS.find((s) => s >= length * 1.12) ?? SPANS.at(-1)!;
/** What a finger moves in: fine for seconds, coarse for minutes. */
export const gridOf = (span: number) => (span <= 6 * S ? 50 : span <= 20 * S ? 100 : span <= 2 * MIN ? 500 : span <= 10 * MIN ? 5 * S : span <= 45 * MIN ? 30 * S : MIN);
export const ticksOf = (span: number) => { const by = TICKS.find((t) => span / t <= 5) ?? TICKS.at(-1)!; return Array.from({ length: Math.floor(span / by) + 1 }, (_, i) => i * by); };
const comma = (x: number, lang: string) => x.toLocaleString(lang, { maximumFractionDigits: 2 });
/** "0.4 s", "2 min", "1 min 30 s" */
export function told(ms: number, t: Say, lang: string): string {
  if (ms < MIN) return t("moment.s", comma(ms / S, lang));
  const min = Math.floor(ms / MIN), s = Math.round((ms % MIN) / S);
  return s ? t("moment.min.s", min, s) : t("moment.min", min);
}

export interface Shift { step: string; at: number; len: number; end: boolean }
/** `more`: added to what is chosen, on its own or with everything in between */
export interface Choice { track: string; step: string; lamp?: string; more?: "one" | "range" | "group" }
/** Where something was put. Lamps: `into` a group, in front of `lamp` or at its end, or `fresh`, a new group in front of `before`. A group: in front of `before`, or at the end. */
export interface Drop { lamps?: string[]; track?: string; into?: string; lamp?: string; fresh?: boolean; before?: string }
interface Aim extends Drop { /** where the line is drawn, from the top */ y?: number; same?: boolean }

export interface RowBox { track: string; lamp?: string; top: number; bottom: number }
/** What a pointer at this height means. `rows` are those on the screen, from top to bottom. */
export function aimAt(y: number, rows: RowBox[], tracks: { id: string; lamps: string[] }[], held: { lamps?: string[]; track?: string }): Aim {
  const row = rows.find((r) => y < r.bottom) ?? rows.at(-1);
  if (!row) return { same: true };
  const i = tracks.findIndex((x) => x.id === row.track), x = tracks[i], half = (y - row.top) / (row.bottom - row.top);
  if (held.track) {
    const block = rows.filter((r) => r.track === row.track), top = block[0].top, bottom = block.at(-1)!.bottom, up = y < (top + bottom) / 2, before = up ? row.track : tracks[i + 1]?.id;
    return { track: held.track, before, y: up ? top : bottom, same: before === held.track || row.track === held.track || (!up ? false : tracks[i - 1]?.id === held.track) };
  }
  const lamps = held.lamps ?? [], whole = tracks.find((o) => o.lamps.length === lamps.length && o.lamps.every((l) => lamps.includes(l))), only = whole?.id === x.id;
  // the upper edge of a group is the place between two groups
  if (!row.lamp && half < 0.3) return { lamps, fresh: true, before: x.id, y: row.top, same: only || (!!whole && tracks[i - 1]?.id === whole.id) };
  if (!row.lamp) { const open = rows.some((r) => r.track === x.id && r.lamp); return open ? { lamps, into: x.id, lamp: x.lamps[0], y: row.bottom, same: only || lamps.join() === x.lamps.slice(0, lamps.length).join() } : { lamps, into: x.id, same: only || lamps.join() === x.lamps.slice(-lamps.length).join() }; }
  const at = x.lamps.indexOf(row.lamp) + (half < 0.5 ? 0 : 1), after = x.lamps[at];
  return { lamps, into: x.id, lamp: after, y: half < 0.5 ? row.top : row.bottom, same: only || (lamps.length === 1 && (after === lamps[0] || x.lamps[at - 1] === lamps[0])) };
}

/** near the edge the list moves on by itself, faster the closer the pointer gets */
const EDGE = 44, FAST = 900, FEW = 12;
const scrollerOf = (el: Element | null): HTMLElement | undefined => { for (let x: Node | null = el; x; x = x.parentNode ?? (x as ShadowRoot).host ?? null) if (x instanceof HTMLElement && x.scrollHeight > x.clientHeight + 1 && /auto|scroll/.test(getComputedStyle(x).overflowY)) return x; return undefined; };

export class TarsMomentLine extends LitElement {
  static properties = { moment: { attribute: false }, on: { type: Boolean }, phase: {}, light: { attribute: false }, t: { attribute: false }, lang: {}, track: {}, step: {}, lamps: { attribute: false }, picking: { type: Boolean }, names: { attribute: false }, _hold: { state: true }, _snap: { state: true }, _open: { state: true }, _held: { state: true }, _aim: { state: true } };
  moment!: Moment;
  on = true;
  phase?: Phase;
  light: Glow = { level: 70, kelvin: 2700 };
  t!: Say;
  lang = "en";
  /** what is chosen */
  track = "";
  step = "";
  lamps: string[] = [];
  /** lamps for a new group are being chosen: a tap adds one, or takes it out again */
  picking = false;
  names: (lamp: string) => string = (l) => l;
  /** the groups whose lamps are shown one by one */
  private _open = new Set<string>();
  /** the span while a finger is moving: nothing jumps under it */
  private _hold = 0;
  private _snap = -1;
  /** what is being dragged, and where it would go */
  private _held?: { lamps?: string[]; track?: string; name: string; from: string };
  private _aim?: Aim;
  private cues: Cue[] = [];
  private courses = new Map<string, ReturnType<TarsMomentLine["course"]>>();
  private tops?: Map<string, number>;
  private focused = "";
  private get steps() { return stepsOf(this.moment, this.on); }
  private get span() { return this._hold || spanOf(lengthOf(this.steps)); }
  private get fixed() { return !this.on && !this.moment.off; }
  private get rows() { return [...this.renderRoot.querySelectorAll<HTMLElement>(".row[data-key]")]; }

  willUpdate(changed: PropertyValues) {
    const was = changed.get("moment") as Moment | undefined, big = (m: Moment) => m.tracks.filter((x) => x.lamps.length > 1);
    // a few lamps are shown at once, with many it begins with the groups
    if (changed.has("moment") && was?.id !== this.moment.id) this._open = new Set(this.moment.tracks.flatMap((x) => x.lamps).length <= FEW && matchMedia("(min-width: 900px)").matches ? big(this.moment).map((x) => x.id) : []);
    // lamps that could be seen can still be seen in the new group they were put into
    else if (was) { const seen = was.tracks.filter((x) => this._open.has(x.id)).flatMap((x) => x.lamps), fresh = big(this.moment).filter((x) => !was.tracks.some((y) => y.id === x.id) && x.lamps.some((l) => seen.includes(l))); if (fresh.length) this._open = new Set([...this._open, ...fresh.map((x) => x.id)]); }
    if (["moment", "on", "phase", "light"].some((k) => changed.has(k))) this.cues = resolve(this.moment, this.on, this.phase, this.light);
    if (["moment", "on", "phase", "light", "_hold"].some((k) => changed.has(k))) this.courses.clear();
    if (this.hasUpdated && !still() && !this._hold && ((changed.has("moment") && changed.get("moment")) || changed.has("_open") || changed.has("picking"))) this.tops = new Map(this.rows.map((r) => [r.dataset.key!, r.offsetTop]));
  }
  updated() {
    const tops = this.tops;
    this.tops = undefined;
    // rows slide to their new place, and those of a group that opens come in
    if (tops) for (const r of this.rows) {
      const was = tops.get(r.dataset.key!), by = was === undefined ? 0 : was - r.offsetTop, how = { duration: 320, easing: "cubic-bezier(.2, .8, .2, 1)" };
      if (was === undefined) r.animate([{ opacity: 0, translate: "0 -8px" }, { opacity: 1, translate: "0 0" }], how); else if (by) r.animate([{ translate: `0 ${by}px` }, { translate: "0 0" }], how);
    }
    if (this.focused) { this.rows.find((r) => r.dataset.key === this.focused)?.querySelector<HTMLElement>(".nm")?.focus(); this.focused = ""; }
  }
  /** The line that says where the picture is, with the time. */
  head(t: number) {
    const fine = this.span <= 20 * S ? 100 : S, left = `${Math.min(1, t / this.span) * 100}%`, tag = this.renderRoot.querySelector<HTMLElement>(".tag");
    for (const el of this.renderRoot.querySelectorAll<HTMLElement>(".now")) el.style.left = left;
    if (tag) { tag.style.left = `clamp(25px, ${left}, calc(100% - 27px))`; tag.textContent = told(Math.round(t / fine) * fine, this.t, this.lang); }
  }
  private say<T>(name: string, detail: T) { this.dispatchEvent(new CustomEvent<T>(name, { detail })); }

  // ------------------------------------------------------------------ time

  private down(e: PointerEvent, s: Step, side: "move" | "start" | "end") {
    if (e.button || this.fixed || this.picking) return;
    e.stopPropagation(); this.say<Choice>("choose", { track: s.track, step: s.id });
    const el = e.currentTarget as HTMLElement, lane = el.closest<HTMLElement>(".lane")!, wide = lane.getBoundingClientRect().width, span = (this._hold = this.span), grid = gridOf(span), x0 = e.clientX, y0 = e.clientY;
    const near = [0, ...this.steps.filter((x) => x.id !== s.id).flatMap((x) => [x.at, x.at + x.len])];
    let live = false, last: Shift = { step: s.id, at: s.at, len: s.len, end: false };
    const snap = (v: number) => { const best = near.reduce((a, b) => (Math.abs(b - v) < Math.abs(a - v) ? b : a), Infinity); if (Math.abs(best - v) < (span * 7) / wide) { this._snap = best; return best; } this._snap = -1; return Math.round(v / grid) * grid; };
    const move = (m: PointerEvent) => {
      if (m.pointerId !== e.pointerId) return;
      if (!live) { if (Math.abs(m.clientY - y0) > 12 && Math.abs(m.clientX - x0) < 8) { end(m); return; } if (Math.abs(m.clientX - x0) < 5) return; live = true; el.setPointerCapture(e.pointerId); }
      const by = ((m.clientX - x0) / wide) * span;
      if (side === "start") { const to = s.at + s.len, at = Math.max(0, Math.min(to, snap(s.at + by))); last = { ...last, at, len: to - at }; }
      else if (side === "end") last = { ...last, len: Math.max(0, Math.min(span, snap(s.at + s.len + by)) - s.at) };
      else { const at = snap(s.at + by), fit = Math.max(0, Math.min(span - Math.min(s.len, span), at)); last = { ...last, at: fit }; }
      this.say("shift", last);
    };
    const end = (m: Event) => {
      if (m instanceof PointerEvent && m.pointerId !== e.pointerId) return;
      removeEventListener("pointermove", move); removeEventListener("pointerup", end); removeEventListener("pointercancel", end);
      this._hold = 0; this._snap = -1;
      if (live) this.say("shift", m.type === "pointercancel" ? { step: s.id, at: s.at, len: s.len, end: true } : { ...last, end: true });
    };
    addEventListener("pointermove", move); addEventListener("pointerup", end); addEventListener("pointercancel", end);
  }
  private keys(e: KeyboardEvent, s: Step) {
    const by = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (!by || this.fixed) return;
    e.preventDefault();
    const d = by * Math.max(gridOf(this.span), this.span / 40);
    this.say("shift", { step: s.id, at: e.shiftKey ? s.at : Math.max(0, Math.round((s.at + d) / 50) * 50), len: e.shiftKey ? Math.max(0, Math.round((s.len + d) / 50) * 50) : s.len, end: true });
  }
  private scrub(e: PointerEvent) {
    if (e.button) return;
    const el = e.currentTarget as HTMLElement, box = el.getBoundingClientRect(), to = (m: PointerEvent) => this.say("seek", Math.max(0, Math.min(1, (m.clientX - box.left) / box.width)) * this.span);
    el.setPointerCapture(e.pointerId); to(e);
    const end = () => { el.removeEventListener("pointermove", to); el.removeEventListener("pointerup", end); el.removeEventListener("pointercancel", end); };
    el.addEventListener("pointermove", to); el.addEventListener("pointerup", end); el.addEventListener("pointercancel", end);
  }

  // ------------------------------------------------------------------ order

  /** Drag a lamp, all chosen lamps, or a whole group. With a finger only by its handle, or nobody could scroll. */
  private grab(e: PointerEvent, track: string, lamp?: string) {
    const el = e.target as HTMLElement;
    if (e.button || this.picking || el.closest("button.ch") || (e.pointerType === "touch" && !el.closest(".grip"))) return;
    const x = this.moment.tracks.find((y) => y.id === track)!, one = lamp ?? (x.lamps.length === 1 ? x.lamps[0] : undefined), many = lamp && this.lamps.includes(lamp) ? this.lamps : one ? [one] : undefined;
    const x0 = e.clientX, y0 = e.clientY;
    let at = { x: x0, y: y0 }, box: HTMLElement | undefined, frame = 0, last = 0;
    const aim = () => {
      const ghost = this.renderRoot.querySelector<HTMLElement>(".ghost"), host = this.getBoundingClientRect(), list = this.renderRoot.querySelector(".rows")!.getBoundingClientRect();
      if (ghost) ghost.style.transform = `translate(${at.x - host.left}px, ${at.y - host.top}px)`;
      const fresh = this.renderRoot.querySelector(".fresh")?.getBoundingClientRect();
      const rows = this.rows.map((r) => { const b = r.getBoundingClientRect(); return { track: r.dataset.track!, lamp: r.dataset.lamp, top: b.top, bottom: b.bottom }; });
      const to: Aim = fresh && at.y >= fresh.top ? { lamps: many, fresh: true } : aimAt(at.y, rows, this.moment.tracks, this._held!);
      const next = { ...to, y: to.y === undefined ? undefined : Math.round(to.y - list.top) };
      if (JSON.stringify(next) !== JSON.stringify(this._aim)) this._aim = next;
    };
    const roll = (now: number) => {
      frame = requestAnimationFrame(roll);
      const time = Math.min(50, now - (last || now)); last = now;
      if (!box) return;
      const r = box.getBoundingClientRect(), top = Math.max(0, r.top), bottom = Math.min(innerHeight, r.bottom), up = Math.min(1, (top + EDGE - at.y) / EDGE), down = Math.min(1, (at.y - bottom + EDGE) / EDGE), pull = down > 0 ? down : up > 0 ? -up : 0, before = box.scrollTop;
      if (pull) { box.scrollTop += pull * Math.abs(pull) * FAST * (time / 1000) + Math.sign(pull) * 0.5; if (box.scrollTop !== before) aim(); }
    };
    const move = (m: PointerEvent) => {
      if (m.pointerId !== e.pointerId) return;
      at = { x: m.clientX, y: m.clientY };
      if (!this._held) {
        if (Math.hypot(at.x - x0, at.y - y0) < 5) return;
        this._held = { ...(many ? { lamps: many } : { track }), name: many ? (many.length > 1 ? this.t("moment.lamps.n", many.length) : this.names(many[0])) : x.name, from: track };
        box = scrollerOf(this.renderRoot.querySelector(".rows")); frame = requestAnimationFrame(roll);
        addEventListener("keydown", escape, true);
        void this.updateComplete.then(aim);
        return;
      }
      aim();
    };
    const end = (m: Event) => {
      if (m instanceof PointerEvent && m.pointerId !== e.pointerId) return;
      removeEventListener("pointermove", move); removeEventListener("pointerup", end); removeEventListener("pointercancel", end); removeEventListener("keydown", escape, true); cancelAnimationFrame(frame);
      const to = this._aim, held = this._held;
      this._held = undefined; this._aim = undefined;
      if (!held) return;
      // the click that belongs to this drag chooses nothing
      const swallow = (c: Event) => { c.stopPropagation(); c.preventDefault(); };
      addEventListener("click", swallow, { capture: true, once: true }); setTimeout(() => removeEventListener("click", swallow, true), 0);
      if (m.type === "pointerup" && to && !to.same) { const { y: _y, same: _s, ...drop } = to; this.say<Drop>("arrange", drop); }
    };
    const escape = (k: KeyboardEvent) => { if (k.key === "Escape") { k.preventDefault(); k.stopPropagation(); end(k); } };
    addEventListener("pointermove", move); addEventListener("pointerup", end); addEventListener("pointercancel", end);
  }
  /** The same with the keys: Alt and up or down. */
  private carry(e: KeyboardEvent, track: string, lamp?: string) {
    const by = { ArrowUp: -1, ArrowDown: 1 }[e.key], list = this.moment.tracks, i = list.findIndex((x) => x.id === track);
    if (!by || !e.altKey) return;
    e.preventDefault();
    this.focused = (e.currentTarget as HTMLElement).closest<HTMLElement>(".row")!.dataset.key!;
    if (!lamp) { if (list[i + by]) this.say<Drop>("arrange", { track, before: list[by < 0 ? i - 1 : i + 2]?.id }); return; }
    const mine = list[i].lamps, at = mine.indexOf(lamp), next = list[i + by];
    if (mine[at + by]) this.say<Drop>("arrange", { lamps: [lamp], into: track, lamp: mine[by < 0 ? at - 1 : at + 2] });
    else if (next) { this._open = new Set([...this._open, next.id]); this.say<Drop>("arrange", { lamps: [lamp], into: next.id, lamp: by < 0 ? undefined : next.lamps[0] }); }
  }

  // ------------------------------------------------------------------ the light

  /** The light of some lamps over time: how high it stands, in which colour. Between 0 and 1000, and 0 and 100. */
  private course(lamps: string[], id: string, span: number, from: Map<string, Shine>) {
    const mine = this.cues.filter((c) => lamps.includes(c.lamp)), times = [...new Set([0, ...mine.flatMap((c) => [0, 0.04, 0.1, 0.2, 0.35, 0.5, 0.65, 0.8, 0.9, 0.96, 1].map((k) => c.at + c.len * k)), span])].filter((x) => x <= span).sort((a, b) => a - b);
    const at = (t: number) => { const all = lamps.map((l) => value(this.cues, l, t, from.get(l))), lit = all.filter((v) => v.on), top = lit.sort((a, b) => b.level - a.level)[0]; return { x: t, h: lit.length ? seen(lit.reduce((sum, v) => sum + v.level, 0) / all.length) : 0, c: top }; };
    // a step without a length is a jump: before and after
    const points = times.flatMap((x) => (mine.some((c) => c.at === x && !c.len) && x > 0 ? [at(x - 0.01), at(x)] : [at(x)]));
    const px = (x: number) => ((x / span) * 1000).toFixed(1), py = (h: number) => (h ? 97 - h * 90 : 100).toFixed(1), lit = points.filter((p) => p.c);
    return { id, at, colours: lit, path: lit.length ? `M0 100${points.map((p) => `L${px(p.x)} ${py(p.h)}`).join("")}L1000 100z` : "", span };
  }
  private drawn(c: ReturnType<TarsMomentLine["course"]>, from = 0, len = c.span, own = true) {
    if (!c.path || !len) return nothing;
    return svg`<svg viewBox=${`${(from / c.span) * 1000} 0 ${(len / c.span) * 1000} 100`} preserveAspectRatio="none" aria-hidden="true">${own ? svg`<defs><linearGradient id=${`g_${c.id}`} gradientUnits="userSpaceOnUse" x1="0" x2="1000">${c.colours.map((p) => svg`<stop offset=${p.x / c.span} stop-color=${colourOf(p.c!)}/>`)}</linearGradient></defs>` : nothing}<path d=${c.path} fill=${`url(#g_${c.id})`}/></svg>`;
  }
  private toggle(id: string) { const open = new Set(this._open); if (!open.delete(id)) open.add(id); this._open = open; }

  render() {
    const { moment: m, t, steps, fixed, _held: held, _aim: aim } = this, span = this.span, lit = this.on ? undefined : resolve(m, true, this.phase, this.light), end = lit ? lengthOf(lit) : 0, all = m.tracks.flatMap((x) => x.lamps);
    const before = new Map<string, Shine>(all.map((l) => [l, lit ? value(lit, l, end) : m.plays === "button" ? { on: true, level: this.light.level, kelvin: this.light.kelvin } : { on: false, level: 0 }]));
    const pos = (x: number) => `${(x / span) * 100}%`, ticks = ticksOf(span), safe = (id: string) => id.replace(/\W/g, "_"), course = (lamps: string[], id: string) => { let c = this.courses.get(id); if (!c || c.span !== span) this.courses.set(id, (c = this.course(lamps, id, span, before))); return c; };
    const { picking } = this, tick = (on: boolean) => html`<i class="tick ${on ? "on" : ""}">${icon(on ? "picked" : "unpicked", 15)}</i>`;
    const more = (e: MouseEvent) => (picking && !e.shiftKey ? ({ more: "one" } as const) : e.shiftKey ? ({ more: "range" } as const) : e.metaKey || e.ctrlKey ? ({ more: "one" } as const) : {}), big = m.tracks.filter((x) => x.lamps.length > 1), wide = big.length > 0 && big.every((x) => this._open.has(x.id)), grip = html`<i class="grip" title=${t("moment.drag")} aria-hidden="true">${icon("drag", 15)}</i>`;
    const moving = (track: string, lamp?: string) => (held && (held.track ? held.track === track : lamp ? held.lamps!.includes(lamp) : m.tracks.find((x) => x.id === track)!.lamps.every((l) => held.lamps!.includes(l))) ? "gone" : "");
    const rows = m.tracks.flatMap((x) => { const open = x.lamps.length > 1 && (picking || this._open.has(x.id)); return [{ key: `t:${x.id}`, x, l: "" }, ...(open ? x.lamps.map((l) => ({ key: `l:${l}`, x, l })) : [])]; });
    const bright = (l: string) => { const g = goalOf(m, l, this.phase); return isOff(g) ? t("moment.goal.off") : `${Math.round(levelOf(g))} %`; };
    const group = (x: Moment["tracks"][number], key: string) => {
      const mine = steps.filter((s) => s.track === x.id), n = x.lamps.length, open = n > 1 && this._open.has(x.id), here = !picking && this.track === x.id, light = course(x.lamps, `t_${safe(x.id)}`), whole = picking && x.lamps.every((l) => this.lamps.includes(l)), pick = () => this.say<Choice>("choose", { track: x.id, step: mine[0]?.id ?? "", ...(picking ? { more: "group" as const } : {}) });
      return html`<div class="row group ${(here && !this.lamps.length) || (whole && n === 1) ? "sel" : ""} ${moving(x.id)} ${aim?.into === x.id && aim.y === undefined && !aim.same ? "into" : ""}" data-key=${key} data-track=${x.id}><span class="name" @pointerdown=${(e: PointerEvent) => this.grab(e, x.id)}>${picking ? tick(whole) : n > 1 ? html`<button class="ch" aria-expanded=${open} aria-label=${t("moment.open", x.name)} title=${t("moment.open", x.name)} @click=${() => this.toggle(x.id)}>${icon("chevron", 15)}</button>` : html`<span class="ch"></span>`}<button class="nm" aria-pressed=${picking ? whole : here && !this.lamps.length} aria-keyshortcuts="Alt+ArrowUp Alt+ArrowDown" title=${n > 1 || this.names(x.lamps[0]) === x.name ? x.name : `${x.name}: ${this.names(x.lamps[0])}`} @click=${pick} @dblclick=${() => { if (!picking) this.say("rename", x.id); }} @keydown=${(e: KeyboardEvent) => this.carry(e, x.id)}>${x.name}</button>${n > 1 ? html`<small class="num" title=${t("moment.lamps.n", n)}>${n}</small>` : html`<small class="num">${bright(x.lamps[0])}</small>`}${picking ? nothing : grip}</span>
        <div class="lane" @click=${pick}><span class="rest">${this.drawn(light)}</span>${mine.map((s, i) => {
          const shine = light.at(Math.min(span, s.at + s.len)).c ?? light.at(s.at).c, say = told(s.len, t, this.lang);
          return html`<span class="bar ${here && this.step === s.id ? "sel" : ""} ${s.len ? "" : "jump"} ${s.stay && this.on ? "stay" : ""}" role="button" tabindex=${fixed ? -1 : 0} aria-label=${t("moment.step", mine.length > 1 ? `${x.name}, ${t("moment.step.n", i + 1)}` : x.name, `${told(s.at, t, this.lang)}${s.stay && this.on ? `, ${t("moment.stay")}` : ""}`, say)} style="left:${pos(s.at)};width:${pos(s.len)};--c:${shine ? colourOf(shine) : "#6b645b"}" @pointerdown=${(e: PointerEvent) => this.down(e, s, "move")} @click=${(e: Event) => { if (picking) return; e.stopPropagation(); this.say<Choice>("choose", { track: x.id, step: s.id }); }} @keydown=${(e: KeyboardEvent) => this.keys(e, s)}><span class="in">${this.drawn(light, s.at, s.len, false)}<b class="num">${say}</b></span>${fixed ? nothing : html`<i class="h start" @pointerdown=${(e: PointerEvent) => this.down(e, s, "start")}></i><i class="h end" @pointerdown=${(e: PointerEvent) => this.down(e, s, "end")}></i>`}</span>`;
        })}</div></div>`;
    };
    const single = (x: Moment["tracks"][number], l: string, key: string) => {
      const on = this.lamps.includes(l), first = steps.find((s) => s.track === x.id)?.id ?? "", pick = (e: MouseEvent) => this.say<Choice>("choose", { track: x.id, step: first, lamp: l, ...more(e) });
      return html`<div class="row one ${on ? "sel" : ""} ${moving(x.id, l)}" data-key=${key} data-track=${x.id} data-lamp=${l}><span class="name" @pointerdown=${(e: PointerEvent) => this.grab(e, x.id, l)}>${picking ? tick(on) : nothing}<button class="nm" aria-pressed=${on} aria-keyshortcuts="Alt+ArrowUp Alt+ArrowDown" title=${this.names(l)} @click=${pick} @keydown=${(e: KeyboardEvent) => this.carry(e, x.id, l)}>${this.names(l)}</button><small class="num">${bright(l)}</small>${picking ? nothing : grip}</span><div class="lane" @click=${pick}>${this.drawn(course([l], `l_${safe(l)}`))}</div></div>`;
    };
    const there = held && aim && !aim.same ? (aim.fresh && !m.tracks.some((x) => x.lamps.length === held.lamps?.length && x.lamps.every((l) => held.lamps!.includes(l))) ? t("moment.track.add") : aim.into && aim.into !== held.from ? m.tracks.find((x) => x.id === aim.into)?.name : "") : "";
    return html`<div class="box ${fixed ? "fixed" : ""} ${held ? "busy" : ""} ${picking ? "picking" : ""}" style="--by:${((ticks[1] ?? span) / span) * 100}%"><div class="scroll"><div class="rows">
      <div class="row top"><span class="name">${big.length ? html`<button class="ch" aria-expanded=${wide} aria-label=${t("moment.open.all")} title=${t("moment.open.all")} @click=${() => (this._open = new Set(wide ? [] : big.map((x) => x.id)))}>${icon("chevron", 15)}</button>` : html`<span class="ch"></span>`}<span class="nm">${all.length === 1 ? t("moment.lamps.1") : t("moment.lamps.n", all.length)}</span></span><div class="ruler" @pointerdown=${this.scrub}>${ticks.filter((x) => x < span).map((x) => html`<span class="num" style="left:${pos(x)}">${told(x, t, this.lang)}</span>`)}<b class="tag num" aria-hidden="true"></b></div></div>
      ${m.tracks.length > 1 ? html`<div class="row sum"><span class="name"><span class="ch"></span><span class="nm">${t("moment.sum")}</span></span><div class="lane" @pointerdown=${this.scrub}>${this.drawn(course(all, "sum"))}<i class="now"></i></div></div>` : nothing}
      ${repeat(rows, (r) => r.key, (r) => (r.l ? single(r.x, r.l, r.key) : group(r.x, r.key)))}
      ${picking || held?.track ? nothing : html`<div class="row fresh ${held ? "near" : ""} ${aim?.fresh && !aim.before ? "into" : ""}"><button class="name" @click=${() => this.say("group", undefined)}>${icon("plus", 15)}<span class="nm">${t("moment.track.add")}</span></button><div class="lane"></div></div>`}
      <div class="over" aria-hidden="true"><i class="now"></i>${this._snap >= 0 ? html`<i class="snap" style="left:${pos(this._snap)}"></i>` : nothing}</div>${held && aim?.y !== undefined && !aim.same ? html`<i class="drop ${aim.into ? "in" : ""}" style="top:${aim.y}px"></i>` : nothing}</div></div></div>
      ${held ? html`<div class="ghost" aria-hidden="true"><span>${icon(held.track ? "group" : "bulb", 15)}${held.name}${there ? html`<small>${icon("next", 14)}${there}</small>` : nothing}</span></div>` : nothing}`;
  }
  static styles = [style, css`
    :host { display: block; position: relative; isolation: isolate; container-type: inline-size; min-height: 0; }
    .box { --name: 190px; --h: 30px; --one: 24px; --top: 26px; --line: rgba(255, 255, 255, .08); --base: var(--bg2, #201f1c); border-radius: 14px; background: var(--base); box-shadow: inset 0 0 0 1px var(--line); overflow: hidden; max-height: 100%; display: flex; flex-direction: column; user-select: none; -webkit-user-select: none; }
    .scroll { min-height: 0; overflow: hidden auto; overscroll-behavior: contain; scrollbar-width: thin; scrollbar-color: rgba(255, 255, 255, .22) transparent; } .rows { position: relative; }
    .row { position: relative; display: grid; grid-template: 100% / var(--name) minmax(0, 1fr); height: var(--h); box-shadow: inset 0 -1px 0 var(--line); } .group { background: rgba(255, 255, 255, .025); } .group, .one { transition: background-color .2s, opacity .2s; } .one { height: var(--one); } .row.sel { background: rgba(255, 170, 90, .12); }
    .top, .sum { position: sticky; top: 0; z-index: 4; background: var(--base); } .top { height: var(--top); background: linear-gradient(rgba(255, 255, 255, .04) 0 0), var(--base); } .sum { top: var(--top); height: 22px; }
    .name { position: relative; display: flex; align-items: center; min-width: 0; padding: 0 9px 0 3px; box-shadow: inset -1px 0 0 var(--line); font-size: 13.5px; letter-spacing: -.005em; } .top .name, .sum .name { font-size: 12.5px; color: var(--dim); } .one .name { padding-left: 31px; font-size: 13px; color: var(--dim); } .sel .name { color: var(--text); }
    .nm { flex: 1; min-width: 0; text-align: left; font-weight: 500; line-height: 1.3; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; border-radius: 5px; } button.nm { height: 100%; } .nm:focus-visible, .ch:focus-visible { outline-offset: -2px; } .one .nm, .top .nm, .sum .nm { font-weight: 400; } .name small { flex: none; padding-left: 8px; font-size: 11.5px; color: var(--dim); transition: opacity .16s; }
    .ch { flex: none; width: 26px; height: 24px; display: grid; place-items: center; border-radius: 7px; color: var(--dim); } .ch svg { transition: rotate .24s var(--out); } .ch[aria-expanded="true"] svg { rotate: 90deg; }
    .grip { position: absolute; right: 0; top: 0; bottom: 0; width: 26px; display: grid; place-items: center; color: var(--dim); opacity: 0; transition: opacity .16s; }
    @media (hover: hover) and (pointer: fine) { button.ch:hover { background: rgba(255, 255, 255, .08); color: var(--text); } .group > .name, .one > .name, .one .nm, .group .nm { cursor: grab; } .group:hover, .one:hover { background: rgba(255, 255, 255, .05); } .row.sel:hover { background: rgba(255, 170, 90, .16); } .name:hover > .grip { opacity: 1; } .name:hover > small { opacity: 0; } }
    .ruler { position: relative; min-width: 0; cursor: ew-resize; touch-action: none; } .ruler span { position: absolute; bottom: 0; height: 17px; padding-left: 5px; font-size: 11.5px; line-height: 1; color: var(--dim); white-space: nowrap; pointer-events: none; box-shadow: inset 1px 0 0 rgba(255, 255, 255, .26); }
    .lane { position: relative; min-width: 0; cursor: pointer; background: repeating-linear-gradient(90deg, rgba(255, 255, 255, .075) 0 1px, transparent 1px var(--by)), repeating-linear-gradient(90deg, rgba(255, 255, 255, .03) 0 1px, transparent 1px calc(var(--by) / 5)); } .sum .lane { cursor: ew-resize; touch-action: none; }
    .lane svg { position: absolute; inset: 0; width: 100%; height: 100%; display: block; } .sum .lane svg, .one .lane svg { inset: 3px 0 1px; height: calc(100% - 4px); opacity: .62; } .one .lane svg { opacity: .72; } .rest { position: absolute; inset: 3px 0; opacity: .2; }
    .bar { position: absolute; top: 3px; bottom: 4px; min-width: 8px; border-radius: 7px; cursor: grab; touch-action: pan-y; background: color-mix(in srgb, var(--c) 18%, #201f1c); box-shadow: 0 0 0 1px color-mix(in srgb, var(--c) 60%, transparent); transition: box-shadow .2s; } .bar::before { content: ""; position: absolute; inset: -3px min(0px, calc((100% - 32px) / 2)) -4px; } .bar:active { cursor: grabbing; } .bar.sel { box-shadow: 0 0 0 1.5px var(--text); z-index: 1; }
    .in { position: absolute; inset: 0; border-radius: inherit; overflow: hidden; container-type: inline-size; pointer-events: none; } .in b { position: absolute; left: 10px; top: 50%; translate: 0 -50%; font-size: 12px; font-weight: 500; line-height: 1; color: #fff8f0; text-shadow: 0 0 3px rgba(0, 0, 0, .75), 0 1px 1px rgba(0, 0, 0, .4); white-space: nowrap; } @container (max-width: 56px) { .in b { display: none; } }
    .jump { width: 14px !important; min-width: 14px; margin-left: -7px; background: none; box-shadow: none !important; } .jump::after { content: ""; position: absolute; left: 1px; top: 50%; width: 12px; height: 12px; margin-top: -6px; rotate: 45deg; border-radius: 2px; background: var(--c); } .jump.sel::after { box-shadow: 0 0 0 1.5px var(--text); } .jump .start { display: none; }
    .h { position: absolute; top: -3px; bottom: -3px; width: 12px; cursor: ew-resize; touch-action: none; } .start { left: -4px; } .end { right: -4px; } .h::after { content: ""; position: absolute; top: 50%; width: 3px; height: 12px; margin-top: -6px; border-radius: 2px; background: #fff8f0; opacity: 0; box-shadow: 0 0 2px rgba(0, 0, 0, .5); transition: opacity .2s; } .start::after { left: 7px; } .end::after { right: 7px; } .sel > .h::after, .bar:hover > .h::after { opacity: .95; } .jump .h::after { display: none; }
    .fixed .bar { cursor: default; pointer-events: none; }
    /* only for who stays */
    .bar.stay { outline: 1.5px dashed rgba(255, 244, 228, .55); outline-offset: 2px; }
    .over { position: absolute; inset: 0 0 0 var(--name); pointer-events: none; z-index: 2; } .now, .snap { position: absolute; top: 0; bottom: 0; left: 0; width: 2px; margin-left: -1px; background: var(--warm); } .snap { background: var(--text); opacity: .7; } .tag { position: absolute; z-index: 1; top: 3px; left: 25px; translate: -50% 0; min-width: 44px; padding: 4px 7px; border-radius: 9px; background: var(--warm); color: #1b1410; font-size: 11.5px; font-weight: 550; line-height: 1; text-align: center; white-space: nowrap; pointer-events: none; }
    /* what is being moved, and where it goes */
    .busy, .busy * { cursor: grabbing !important; } .gone { opacity: .38; } .group.into, .fresh.into { background: rgba(255, 170, 90, .24); box-shadow: inset 0 0 0 1.5px var(--warm); } .drop { position: absolute; z-index: 3; left: 0; right: 0; height: 2px; margin-top: -1.5px; border-radius: 1px; background: var(--warm); pointer-events: none; } .drop.in { left: 30px; } .drop::before { content: ""; position: absolute; left: 0; top: -3px; width: 8px; height: 8px; border-radius: 50%; background: var(--warm); }
    .fresh { box-shadow: none; transition: background-color .2s; } .near { position: sticky; bottom: 0; z-index: 3; background: linear-gradient(rgba(255, 255, 255, .06) 0 0), var(--base); animation: up .28s var(--out); } .fresh .name { gap: 5px; padding-left: 8px; box-shadow: none; color: var(--dim); text-align: left; } .near .name, .fresh .name:hover { color: var(--text); }
    /* choosing lamps for a new group: the whole row can be tapped */
    .tick { flex: none; width: 26px; display: grid; place-items: center; color: var(--dim); } .tick.on { color: var(--warm); animation: tick .3s var(--spring); } @keyframes tick { from { scale: .6; } } .picking .one .name { padding-left: 14px; } .picking .bar { pointer-events: none; } .fresh .lane { background: none; } @keyframes up { from { translate: 0 100%; } }
    .ghost { position: absolute; left: 0; top: 0; z-index: 9; pointer-events: none; will-change: transform; } .ghost span { position: absolute; left: 10px; top: -15px; display: flex; align-items: center; gap: 7px; height: 32px; padding: 0 13px 0 10px; border-radius: 16px; background: var(--text); color: var(--ink); font-size: 13.5px; font-weight: 500; white-space: nowrap; box-shadow: 0 10px 28px rgba(0, 0, 0, .5); animation: lift .3s var(--spring); } .ghost small { display: flex; align-items: center; gap: 4px; font-size: 13px; font-weight: 400; opacity: .72; } @keyframes lift { from { scale: .8; opacity: 0; } }
    /* fingers need more than a mouse. The handles of a step then only count once it is chosen */
    @media (pointer: coarse) { .box { --h: 44px; --one: 40px; --top: 34px; } .sum { height: 26px; } .name { font-size: 13px; } .one .name { font-size: 14px; } .h { width: 26px; } .start { left: -15px; } .end { right: -15px; } .start::after { left: 18px; } .end::after { right: 18px; } .bar:not(.sel) > .h { display: none; } .ch { width: 34px; height: 44px; } .top .ch { height: 34px; } .sum .ch { height: 26px; } .tick { width: 34px; } /* the chevron for all groups reaches down over the line of the sum, where only its name is */ .top:has(+ .sum) { z-index: 5; } .top:has(+ .sum) .ch { position: relative; } .top:has(+ .sum) .ch::before { content: ""; position: absolute; inset: 0 0 -10px; } .picking .name { padding-right: 9px; } .one .name { padding-left: 20px; } .name:has(.grip) { padding-right: 38px; } .grip { opacity: .8; width: 40px; touch-action: none; } .ruler span { height: 22px; } .tag { top: 6px; } }
    @container (max-width: 620px) { .box { --name: 158px; } .picking small { display: none; } } @container (max-width: 400px) { .box { --name: 128px; } .name { padding: 0 6px 0 0; } .ch { width: 26px; } .one .name { padding-left: 12px; } .name:has(.grip) { padding-right: 28px; } .name:has(.grip) small { display: none; } .grip { width: 30px; } }
    @media (prefers-reduced-motion: reduce) { .near, .ghost span, .tick.on { animation: none; } }
  `];
}
if (!customElements.get("tars-moment-line")) customElements.define("tars-moment-line", TarsMomentLine);
