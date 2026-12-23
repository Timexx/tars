// How TARS moves. One place for it, so that everything feels as if it were made of the same material: it answers a touch at
// once, glides from where it was, settles with one small swing, and light behaves like light. The rules are in docs/home.md.
import { css, unsafeCSS, type LitElement, type ReactiveController } from "lit";

/** Somebody asked their device for less motion. Then things change without moving. */
export const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
export const OUT = "cubic-bezier(.2, .8, .2, 1)";
const LEAVE = 280;

export const move = (el: Element | null | undefined, frames: Keyframe[], options: KeyframeAnimationOptions = {}) =>
  el && !still() ? el.animate(frames, { duration: 420, easing: OUT, fill: "backwards", ...options }) : undefined;

/** A light that goes on: a soft ring leaves the symbol. */
export const bloom = (el: Element | null | undefined, color = "rgba(255, 190, 122, .5)") =>
  move(el, [{ boxShadow: `0 0 0 0 ${color}` }, { boxShadow: "0 0 0 18px rgba(255, 190, 122, 0)" }], { duration: 760, easing: "cubic-bezier(.1, .7, .3, 1)" });

export type Touch = "selection" | "light" | "success" | "failure";
/** A small tap in the hand. The app of Home Assistant hears this and passes it on to the phone, a browser ignores it. */
export const haptic = (el: EventTarget, kind: Touch) => el.dispatchEvent(new CustomEvent("haptic", { detail: kind, bubbles: true, composed: true }));

// colours that glide have to be known to the browser as colours
export const colour = (names: string[], start: string) => { for (const name of names) try { CSS.registerProperty({ name, syntax: "<color>", inherits: true, initialValue: start }); } catch { /* known already, or no browser */ } };
const FLOW = ["--f1", "--f2", "--f3", "--f4", "--f5"];
colour(FLOW, "rgb(214 142 82)");
const last = new Map<string, string>();
/** The colours of a light as five places beside each other, so that any light can turn into any other. `key` remembers what
 *  it was: a light that goes off fades in its own colour. */
export function flow(key: string, colors: string[]): string {
  const c = [...new Set(colors)];
  if (!c.length) return last.get(key) ?? "";
  const said = FLOW.map((name, i) => {
    const at = (i * (c.length - 1)) / 4, low = Math.floor(at), share = Math.round((at - low) * 100);
    return `${name}:${share ? `color-mix(in oklab, ${c[low + 1]} ${share}%, ${c[low]})` : c[low]}`;
  }).join(";");
  last.set(key, said);
  return said;
}
/** What `flow` paints, for a background. */
export const painted = css`linear-gradient(90deg, var(--f1), var(--f2) 25%, var(--f3) 50%, var(--f4) 75%, var(--f5))`;
/** A part of the transition of the element that has the colours. */
export const flows = css`--f1 .9s, --f2 .9s, --f3 .9s, --f4 .9s, --f5 .9s`;

/** Children with `data-k` glide to their new place when others come or go. Who is new comes up softly. Tell it in
 *  `willUpdate` which ones there will be. */
export class Glide implements ReactiveController {
  private was = "";
  private next = "";
  private places?: Map<string, DOMRect>;
  constructor(private readonly host: LitElement) { host.addController(this); }
  private all() { return [...this.host.renderRoot.querySelectorAll<HTMLElement>("[data-k]")]; }
  expect(keys: string[]) { this.next = keys.join("\n"); }
  hostUpdate() {
    this.places = this.host.hasUpdated && this.next !== this.was && !still() ? new Map(this.all().map((el) => [el.dataset.k!, el.getBoundingClientRect()])) : undefined;
    this.was = this.next;
  }
  hostUpdated() {
    const before = this.places;
    this.places = undefined;
    if (!before) return;
    for (const el of this.all()) {
      const a = before.get(el.dataset.k!), b = el.getBoundingClientRect();
      if (!a) move(el, [{ opacity: 0, transform: "translateY(10px) scale(.97)" }, { opacity: 1, transform: "none" }], { delay: 60 });
      else if (Math.abs(a.left - b.left) > 1 || Math.abs(a.top - b.top) > 1 || Math.abs(a.width - b.width) > 1) {
        move(el, [{ transform: `translate(${a.left - b.left}px, ${a.top - b.top}px)`, width: `${a.width}px` }, { transform: "none", width: `${b.width}px` }], { duration: 480 });
      }
    }
  }
}

/** Light on a wall: it falls off like a bell, flat in the middle and flat at the end, so there is no circle to be seen.
 *  Drawn over a grain that is too fine to notice, otherwise dark colours show steps. */
export const glow = (name: string) => unsafeCSS(`radial-gradient(closest-side, ${Array.from({ length: 13 }, (_, i) => `color-mix(in srgb, var(${name}) ${Math.round(50 + 50 * Math.cos((Math.PI * i) / 12))}%, transparent) ${Math.round((i / 12) * 100)}%`).join(", ")})`);
export const grain = unsafeCSS(`url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='180' height='180'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='2' stitchTiles='stitch'/%3E%3CfeColorMatrix values='0 0 0 0 1 0 0 0 0 1 0 0 0 0 1 0 0 0 .55 -.12'/%3E%3C/filter%3E%3Crect width='180' height='180' filter='url(%23n)'/%3E%3C/svg%3E")`);

interface Kept<T> { item: T; left?: number }
/** A list that lets go gently: who leaves stays for `stay` milliseconds, so that nothing vanishes under a finger, then fades
 *  (class `going`), and only then the others move up. */
export class Lasting<T extends { id: string }> implements ReactiveController {
  private kept = new Map<string, Kept<T>>();
  private timer?: ReturnType<typeof setTimeout>;
  constructor(private readonly host: { addController(c: ReactiveController): void; requestUpdate(): void }, private readonly stay: number, private readonly clock = () => Date.now()) { host.addController(this); }
  hostDisconnected() { clearTimeout(this.timer); this.kept.clear(); }
  of(items: T[]): { item: T; going: boolean }[] {
    const now = this.clock(), here = new Set(items.map((x) => x.id)), fade = still() ? 0 : LEAVE;
    let wait = Infinity;
    for (const item of items) this.kept.set(item.id, { item });
    for (const [id, k] of this.kept) {
      if (here.has(id)) continue;
      k.left ??= now;
      const end = k.left + this.stay + fade;
      if (now >= end) this.kept.delete(id); else wait = Math.min(wait, (now >= k.left + this.stay ? end : k.left + this.stay) - now);
    }
    clearTimeout(this.timer);
    if (wait < Infinity) this.timer = setTimeout(() => this.host.requestUpdate(), wait + 5);
    return [...this.kept.values()].map((k) => ({ item: k.item, going: k.left !== undefined && now >= k.left + this.stay }));
  }
}

/** Parts of a page come one after the other. Text that changes comes into focus. */
export const motion = css`
  @keyframes come { from { opacity: 0; transform: translateY(16px); } }
  @keyframes focus { from { opacity: 0; filter: blur(7px); transform: translateY(.14em); } }
  .cascade > * { animation: come .56s var(--out) backwards; }
  .cascade > :nth-child(2) { animation-delay: 50ms; } .cascade > :nth-child(3) { animation-delay: 95ms; } .cascade > :nth-child(4) { animation-delay: 135ms; } .cascade > :nth-child(n + 5) { animation-delay: 170ms; }
  [data-k] { transition: opacity .28s, scale .28s var(--out); } .going { opacity: 0; scale: .96; pointer-events: none; }
`;
