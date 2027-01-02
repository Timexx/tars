// <tars-scenes>: all scenes of a room. Above what stands on its page, below the others. Drag one where it belongs: with the
// mouse from a few pixels on, with a finger after a short hold, so that tapping and scrolling stay what they are. Whoever
// can't drag uses the page of a scene, or Alt and the arrow keys. Everybody sees the same order, it is kept by the server.
// Here somebody also saves the light of now, and changes what was saved.
import { LitElement, css, html, nothing, unsafeCSS, type PropertyValues, type TemplateResult } from "lit";
import { keyed } from "lit/directives/keyed.js";
import { repeat } from "lit/directives/repeat.js";
import { lampsOf, roomNamed, type Home, type HomeRoom, type HomeScene, type SceneColour } from "../core/home";
import { lampNow, sceneNow } from "../core/live";
import { kept, orderOf, playable, put, same, slot, step, usedLast, where, type Order, type Part } from "../core/scenes";
import { shades } from "../core/tone";
import { icon, roomIcon, type IconName } from "../ui/icons";
import { OUT, flow, haptic, motion, painted, still } from "../ui/motion";
import "../ui/sheet";
import type { TarsSheet } from "../ui/sheet";
import { style } from "../ui/style";
import type { Ctx } from "./ctx";
import { isLit, whole } from "./parts";

const MOODS: [RegExp, IconName][] = [
  [/nacht|night|schlaf|sleep/i, "night"], [/les|read/i, "read"], [/film|movie|kino|tv/i, "film"], [/party|feier/i, "party"], [/morgen|morning|sonnenauf|sunrise|wake|aufwach/i, "early"],
  [/hell|bright|energ|konzentr|concentr|arbeit|work|focus|putz|clean/i, "day"], [/gemüt|cosy|cozy|relax|entspann|chill|sofa/i, "winddown"], [/abend|evening|dinner|essen|sunset|sonnenunter|dimm/i, "evening"],
];
export const moodOf = (name: string): IconName => MOODS.find(([re]) => re.test(name))?.[1] ?? "palette";

/** The sign of a scene in the light it makes, and the same light softly behind its name. Without colours nobody knows them. */
export const orb = (sign: unknown, colors?: SceneColour[]) => html`<i class="orb ${!colors?.length ? "plain" : shades(colors).dark ? "dark" : ""}">${sign}</i>`;
export const tinted = (key: string, colors?: SceneColour[]): { css: string; on: string } => (colors?.length ? { css: flow(`scene:${key}`, shades(colors).css), on: "tinted" } : { css: "", on: "" });
const soft = (n: number, at: number) => unsafeCSS(`color-mix(in oklab, var(--f${n}) 36%, var(--base, var(--card))) ${at}%`);
export const tintStyle = css`
  .orb { width: 30px; height: 30px; flex: none; display: grid; place-items: center; border-radius: 50%; color: #1a1613; background: ${painted}; box-shadow: inset 0 0 0 1px rgba(255, 255, 255, .22), 0 0 14px -3px var(--f3); transition: scale .5s var(--spring); } .orb.dark { color: var(--text); } .orb.plain { background: var(--disc); color: var(--text); box-shadow: none; } .orb svg { width: 17px; height: 17px; }
  .tinted:not([aria-pressed="true"]):not(.is) { background: linear-gradient(100deg, ${soft(1, 0)}, ${soft(2, 25)}, ${soft(3, 50)}, ${soft(4, 75)}, ${soft(5, 100)}); box-shadow: inset 0 0 0 1px color-mix(in oklab, var(--f3) 34%, rgba(255, 255, 255, .1)); }
  @media (hover: hover) and (pointer: fine) { .tinted:hover .orb { scale: 1.08; } }
`;

/** The scenes of a room that can be played right now. */
export const scenesOf = (ctx: Ctx, room: HomeRoom) => room.scenes.filter((s) => playable(s, ctx.states));
/** What is said below the name: the part of the room, or where else it switches something. */
export const besideOf = (ctx: Ctx, s: HomeScene) => [s.part, s.also?.length ? ctx.t("scenes.also", s.also.map((id) => roomNamed(ctx.home, id)).join(", ")) : ""].filter(Boolean).join(" · ");
const reached = (home: Home, room: HomeRoom, s: HomeScene) => whole([room.id, ...(s.also ?? [])].flatMap((id) => lampsOf(home, id)));
/** Play it. Taking it back brings back every lamp it may have touched, in the other rooms as well. */
export function playScene(ctx: Ctx, room: HomeRoom, s: HomeScene) {
  const lamps = reached(ctx.home, room, s), back = ctx.hand.before(lamps);
  ctx.hand.forget(lamps);
  void ctx.hand.do("scene.turn_on", [usedLast(s, ctx.states)]).then((ok) => { if (ok) ctx.told(s.name, back); });
}

/** how long a finger holds, and how far a mouse and a finger may move before that means something */
const HOLD = 260, MOUSE = 6, FINGER = 9;
/** scrolling at the edge: how wide that is, how fast at most, and from which speed on the places wait */
const EDGE = 72, SPEED = 950, FAST = 260;
const PARTS = ["top", "more"] as const;

export class TarsScenes extends LitElement {
  static properties = { ctx: { attribute: false }, room: {}, _page: { state: true }, _mine: { state: true }, _held: { state: true }, _over: { state: true }, _say: { state: true }, _name: { state: true }, _with: { state: true }, _busy: { state: true } };
  ctx!: Ctx;
  /** the id of the room */
  room = "";
  /** "": all of them · "save" · the id of a scene */
  private _page = "";
  /** the order somebody has made, until the server tells the same one */
  private _mine?: Order;
  private _held = "";
  private _over?: Part;
  private _say = "";
  private _name = "";
  private _with: string[] = [];
  private _busy = false;

  private moves = false;
  private draft?: Order;
  private shown: Order = { top: [], more: [] };
  private places?: Map<string, DOMRect>;
  private grip = { dx: 0, dy: 0, ox: 0, oy: 0, w: 0, h: 0, lift: 0 };
  private at = { x: 0, y: 0 };
  /** where it was picked up. Nobody wants to scroll just because they took something near the edge. */
  private from?: number;
  private speed = 0;
  private left = 0;
  private time = 0;
  private frame = 0;
  private tall = 0;
  private body?: HTMLElement;
  private rolled = 0;
  private dropped = 0;
  private flight?: Animation;
  private off?: () => void;
  private timer?: number;

  private get r(): HomeRoom | undefined { return this.ctx.home.rooms.find((r) => r.id === this.room); }
  private get scenes() { return this.r ? scenesOf(this.ctx, this.r) : []; }
  private get order(): Order { const now = orderOf(this.scenes); return this._mine ? kept(this._mine, now) : now; }

  disconnectedCallback() { super.disconnectedCallback(); clearTimeout(this.timer); this.off?.(); this.halt(); this.flight?.cancel(); this.body?.removeEventListener("scroll", this.rolls); this._held = ""; this.draft = undefined; }
  willUpdate() {
    const now = orderOf(this.scenes);
    if (this._mine && same(this._mine, now)) this._mine = undefined;
    if (this._held && !where(now, this._held)) { this.off?.(); this.halt(); this.draft = undefined; this._held = ""; this._over = undefined; }
    if (this._page && this._page !== "save" && !where(now, this._page)) this._page = "";
    const order = this.draft ?? this.order;
    if (this.hasUpdated && !this._page && !this.places && !same(order, this.shown)) this.places = this.measure();
    this.shown = order;
  }
  updated(changed: PropertyValues) {
    const before = this.places; this.places = undefined;
    if (before && !changed.has("_page")) this.slide(before);
  }

  // ------------------------------------------------------------------ the order

  private async save(o: Order, id: string) {
    const now = where(o, id)!, { t, ask, told } = this.ctx, scene = this.scenes.find((s) => s.id === id);
    this._mine = o;
    this._say = t("scenes.place", scene?.name ?? "", t(`scenes.${now.part}`), now.at + 1, o[now.part].length);
    try { await ask({ type: "tars/home/scenes/sort", room: this.room, top: o.top, more: o.more }); } catch { if (this._mine === o) this._mine = undefined; haptic(this, "failure"); told(t("scenes.notsaved")); }
  }
  private sort(o: Order, id: string) { if (!same(o, this.order)) { haptic(this, "selection"); void this.save(o, id); } }

  // ------------------------------------------------------------------ gliding: measure, change, and come from where it was

  private tiles() { return [...this.renderRoot.querySelectorAll<HTMLElement>("[data-k]")]; }
  private measure() { return new Map(this.tiles().map((el) => [el.dataset.k!, el.getBoundingClientRect()])); }
  private slide(before: Map<string, DOMRect>) {
    if (still()) return;
    const all = this.tiles();
    for (const el of all) for (const a of el.getAnimations()) if (a.id === "slide") a.cancel();
    const now = all.map((el) => el.getBoundingClientRect()), how = { id: "slide", duration: 300, easing: OUT };
    all.forEach((el, i) => {
      const a = before.get(el.dataset.k!), b = now[i];
      if (el.dataset.k === this._held) return;
      if (!a) { el.animate([{ opacity: 0, transform: "scale(.9)" }, { opacity: 1, transform: "none" }], how); return; }
      if (el.classList.contains("frame")) { if (Math.abs(a.height - b.height) > 1 || Math.abs(a.top - b.top) > 1) el.animate([{ height: `${a.height}px`, transform: `translateY(${a.top - b.top}px)` }, { height: `${b.height}px`, transform: "none" }], how); return; }
      const dx = a.left - b.left, dy = a.top - b.top;
      if (Math.abs(dx) > .5 || Math.abs(dy) > .5) el.animate([{ transform: `translate(${dx}px, ${dy}px)` }, { transform: "none" }], how);
    });
  }

  // ------------------------------------------------------------------ dragging

  private tile(e: Event) { return e.composedPath().find((n): n is HTMLElement => n instanceof HTMLElement && n.classList.contains("s")); }
  private rolls = () => { this.rolled = performance.now(); };
  /** What scrolls around us lies outside, in the sheet. */
  private bind() {
    let n: Node | null = this, found: HTMLElement | undefined;
    while (n && !found) { n = (n as HTMLElement).assignedSlot ?? n.parentNode ?? (n as ShadowRoot).host ?? null; if (n instanceof HTMLElement && /auto|scroll/.test(getComputedStyle(n).overflowY)) found = n; }
    if (found === this.body) return;
    this.body?.removeEventListener("scroll", this.rolls); this.body = found; found?.addEventListener("scroll", this.rolls, { passive: true });
  }
  private mouse = (e: PointerEvent) => {
    const el = this.tile(e);
    if (e.pointerType === "touch" || e.button || !el || this.moves) return;
    this.off?.(); this.bind();
    const { clientX: x0, clientY: y0, pointerId: id } = e, key = el.dataset.k!;
    const move = (m: PointerEvent) => {
      if (m.pointerId !== id) return;
      if (!m.buttons) return up(m);
      if (!this.moves) { if (Math.hypot(m.clientX - x0, m.clientY - y0) < MOUSE) return; this.take(key, x0, y0, 0); }
      this.follow(m.clientX, m.clientY);
    };
    const up = (m: PointerEvent) => { if (m.pointerId !== id) return; const was = this.moves; off(); if (was) { this.dropped = performance.now(); if (m.type === "pointercancel") this.cancel(); else this.drop(); } };
    const off = () => { removeEventListener("pointermove", move); removeEventListener("pointerup", up); removeEventListener("pointercancel", up); this.off = undefined; };
    addEventListener("pointermove", move); addEventListener("pointerup", up); addEventListener("pointercancel", up);
    this.off = off;
  };
  // A finger is followed on the very element it touched. When a scene changes its part, that element is drawn anew, but the
  // old one still hears of the finger.
  private touch = (e: TouchEvent) => {
    const el = this.tile(e), on = e.composedPath()[0];
    if (this.moves || !el || e.touches.length !== 1) return;
    this.off?.(); this.bind();
    if (performance.now() - this.rolled < 140) return; // only stops the scrolling
    const began = performance.now(), first = e.touches[0], key = el.dataset.k!, mine = (m: TouchEvent) => [...m.changedTouches].find((t) => t.identifier === first.identifier);
    // the sheet must not think that it is pulled away
    const keep = (m: Event) => { if (this.moves) m.stopPropagation(); };
    const wait = window.setTimeout(() => { if (this.rolled > began) return off(); haptic(this, "light"); this.take(key, first.clientX, first.clientY, 10); this.follow(first.clientX, first.clientY); }, HOLD);
    const move = (m: Event) => {
      const t = mine(m as TouchEvent);
      if (this.moves) { if (m.cancelable) m.preventDefault(); if (t) this.follow(t.clientX, t.clientY); } else if (t && Math.hypot(t.clientX - first.clientX, t.clientY - first.clientY) > FINGER) off();
    };
    const end = (m: Event) => { if (m.type === "touchend" && !mine(m as TouchEvent)) return; const was = this.moves; off(); if (!was) return; if (m.cancelable) m.preventDefault(); this.dropped = performance.now(); if (m.type === "touchcancel") this.cancel(); else this.drop(); };
    const off = () => { clearTimeout(wait); on.removeEventListener("touchmove", move); on.removeEventListener("touchend", end); on.removeEventListener("touchcancel", end); removeEventListener("pointermove", keep, true); this.off = undefined; };
    on.addEventListener("touchmove", move, { passive: false }); on.addEventListener("touchend", end, { passive: false }); on.addEventListener("touchcancel", end); addEventListener("pointermove", keep, true);
    this.off = off;
  };
  private escape = (e: KeyboardEvent) => { if (e.key !== "Escape" || !this.moves) return; e.preventDefault(); e.stopPropagation(); this.off?.(); this.dropped = performance.now(); this.cancel(); };

  private take(key: string, x: number, y: number, lift: number) {
    if (this.flight) this.landed();
    const r = this.tiles().find((el) => el.dataset.k === key)?.getBoundingClientRect();
    if (!r) return;
    this.draft = this.order; this._held = key; this._over = where(this.draft, key)?.part; this.moves = true;
    this.tall = this.renderRoot.querySelector<HTMLElement>(".all")!.offsetHeight;
    if (this.body) this.body.style.overflowAnchor = "none"; // the browser must not scroll by itself while we move things
    this.performUpdate();
    const hand = this.hand!; hand.style.transform = "none";
    const zero = hand.getBoundingClientRect();
    this.grip = { dx: x - r.left, dy: y - r.top, ox: zero.left, oy: zero.top, w: r.width, h: r.height, lift };
    hand.style.width = `${r.width}px`; hand.style.height = `${r.height}px`;
    addEventListener("keydown", this.escape, true);
    this.at = { x, y }; this.from = y; this.speed = this.left = 0; this.time = performance.now(); this.lay();
    this.frame = requestAnimationFrame(this.tick);
  }
  private get hand() { return this.renderRoot.querySelector<HTMLElement>(".hand"); }
  private get corner() { const g = this.grip; return { x: this.at.x - g.dx, y: this.at.y - g.dy - g.lift }; }
  private lay() { const c = this.corner; if (this.hand) this.hand.style.transform = `translate(${c.x - this.grip.ox}px, ${c.y - this.grip.oy}px)`; }
  private follow(x: number, y: number) { if (!this.moves) return; this.at = { x, y }; this.lay(); }
  /** Once per picture: scroll at the edge, then find the place under the hand. */
  private tick = () => {
    if (!this.moves) return;
    if (!this.roll()) this.settle();
    this.frame = requestAnimationFrame(this.tick);
  };
  private settle() {
    const to = this.place(), now = where(this.draft!, this._held);
    if (!to || (to.part === now?.part && to.at === now.at)) return;
    this.draft = put(this.draft!, this._held, to.part, to.at); this._over = to.part; haptic(this, "selection"); this.performUpdate();
  }
  /** Whether it scrolls so fast that the places had better wait, or everything would flicker. */
  private roll(): boolean {
    const s = this.body, now = performance.now(), dt = Math.min(50, now - this.time); this.time = now;
    if (!s) return false;
    const r = s.getBoundingClientRect(), y = this.at.y, up = r.top + EDGE - y, down = y - (Math.min(r.bottom, innerHeight) - EDGE);
    if (this.from !== undefined && ((up <= 0 && down <= 0) || (up > 0 ? this.from - y : y - this.from) > 16)) this.from = undefined;
    const deep = Math.min(1, Math.max(up, down) / EDGE), want = this.from !== undefined || deep <= 0 ? 0 : (up > 0 ? -1 : 1) * SPEED * (.1 + .9 * deep * deep), ease = 1 - Math.exp(-dt / 170);
    this.speed = want && want * this.speed >= 0 ? this.speed + (want - this.speed) * ease : want * ease;
    if (!this.speed) { this.left = 0; return false; }
    this.left += (this.speed * dt) / 1000;
    const px = Math.trunc(this.left), was = s.scrollTop;
    if (px) { this.left -= px; s.scrollTop = was + px; if (Math.abs(s.scrollTop - was) < 1) { this.speed = this.left = 0; return false; } }
    return Math.abs(this.speed) > FAST;
  }
  private place(): { part: Part; at: number } | undefined {
    const c = this.corner, x = c.x + this.grip.w / 2, y = c.y + this.grip.h / 2, grid = (p: Part) => this.renderRoot.querySelector<HTMLElement>(`.grid[data-part="${p}"]`);
    const top = grid("top"), below = this.renderRoot.querySelector<HTMLElement>(".part.more");
    if (!top || !below) return undefined;
    const part: Part = y < (top.getBoundingClientRect().bottom + below.getBoundingClientRect().top) / 2 ? "top" : "more", g = grid(part)!, r = g.getBoundingClientRect(), how = getComputedStyle(g);
    const columns = how.gridTemplateColumns.split(" ").length, gap = Number.parseFloat(how.columnGap) || 0, count = this.draft![part].filter((id) => id !== this._held).length;
    return { part, at: slot(x - r.left, y - r.top + gap / 2, { columns, width: (r.width + gap) / columns, height: this.grip.h + gap, count }) };
  }
  private halt() { this.moves = false; this.tall = 0; if (this.body) this.body.style.overflowAnchor = ""; cancelAnimationFrame(this.frame); removeEventListener("keydown", this.escape, true); }
  private drop() {
    this.settle();
    const o = kept(this.draft!, orderOf(this.scenes)), id = this._held;
    this.halt();
    if (!same(o, this.order)) void this.save(o, id);
    haptic(this, "light");
    this.rebuild(); this.fly();
  }
  private cancel() { this.halt(); this.rebuild(); this.fly(); }
  private rebuild() { this.places = this.measure(); this.draft = undefined; this._over = undefined; this.requestUpdate(); this.performUpdate(); }
  /** What was in the hand glides to its place. */
  private fly() {
    const hand = this.hand, r = this.tiles().find((el) => el.dataset.k === this._held)?.getBoundingClientRect();
    if (!hand || !r || still()) return this.landed();
    hand.classList.add("lands");
    const f = (this.flight = hand.animate([{ transform: hand.style.transform }, { transform: `translate(${r.left - this.grip.ox}px, ${r.top - this.grip.oy}px)` }], { duration: 240, easing: OUT, fill: "forwards" }));
    f.onfinish = () => { if (this.flight === f) this.landed(); };
  }
  private landed() { this.flight?.cancel(); this.flight = undefined; if (!this.moves) this._held = ""; }
  private keys = (e: KeyboardEvent) => {
    const id = this.tile(e)?.dataset.k;
    if (!e.altKey || !id || this.moves || !e.key.startsWith("Arrow")) return;
    e.preventDefault();
    this.sort(step(this.order, id, e.key), id);
    void this.updateComplete.then(() => this.tiles().find((el) => el.dataset.k === id)?.querySelector<HTMLElement>("button")?.focus());
  };

  // ------------------------------------------------------------------ pages

  private go(page: string) {
    this._page = page; this._busy = false;
    const scene = this.scenes.find((s) => s.id === page);
    this._name = scene?.name ?? ""; this._with = [];
    void this.updateComplete.then(() => this.renderRoot.querySelector<TarsSheet>("tars-sheet")?.top());
  }
  private async did<T>(what: Record<string, unknown>): Promise<T | undefined> {
    this._busy = true;
    try { return (await this.ctx.ask<T>({ type: "tars/home/scenes/change", ...what })) ?? ({} as T); } catch { haptic(this, "failure"); this.ctx.told(this.ctx.t("home.failed")); return undefined; } finally { this._busy = false; }
  }
  private store = async () => {
    const { ask, told, t } = this.ctx, name = this._name.trim();
    if (!name || this._busy) return;
    this._busy = true;
    try {
      const { scene } = await ask<{ scene: string }>({ type: "tars/home/scenes/save", room: this.room, name, with: this._with });
      haptic(this, "success"); told(t("scenes.saved", name), () => ask({ type: "tars/home/scenes/change", scene, do: "delete" })); this.go("");
    } catch { haptic(this, "failure"); told(t("home.failed")); this._busy = false; }
  };
  private named() {
    const { t } = this.ctx;
    return html`<input class="field" maxlength="40" autocomplete="off" autocapitalize="sentences" enterkeyhint="done" aria-label=${t("scenes.name")} placeholder=${t("scenes.name")} .value=${this._name} @input=${(e: Event) => (this._name = (e.target as HTMLInputElement).value)} @keydown=${(e: KeyboardEvent) => { if (e.key !== "Enter") return; e.preventDefault(); if (this._page === "save") void this.store(); else (e.target as HTMLInputElement).blur(); }} @blur=${() => { if (this._page !== "save") void this.rename(); }}>`;
  }
  private async rename() {
    const scene = this.scenes.find((s) => s.id === this._page), name = this._name.trim(), { t, told } = this.ctx;
    if (!scene?.own || !name || name === scene.name) { if (scene) this._name = scene.name; return; }
    const was = scene.name, own = scene.own;
    if (await this.did({ scene: own, name })) told(t("scenes.renamed", name), () => this.did({ scene: own, name: was }));
  }
  private saving(r: HomeRoom): TemplateResult {
    const { t, home, states } = this.ctx, others = home.rooms.filter((x) => x.id !== r.id && lampsOf(home, x.id).some((d) => isLit(this.ctx, d))), lamps = lampsOf(home, r.id).filter((d) => lampNow(d, states).reach);
    return html`<section class="now">${lamps.map((d) => { const l = lampNow(d, states); return html`<span class="bulb ${l.on ? "on" : ""}" style=${l.on ? `--c:${l.colors[0]};--k:${(.35 + l.level / 154).toFixed(2)}` : nothing}><i></i>${d.name}</span>`; })}</section>
      <section>${this.named()}<div class="chips ideas">${t("scenes.ideas").split(",").map((idea) => html`<button class="chip" aria-pressed=${this._name.trim() === idea} @click=${() => (this._name = idea)}>${icon(moodOf(idea), 16)}${idea}</button>`)}</div></section>
      ${others.length ? html`<section><h3 class="lab">${t("scenes.with")}</h3><div class="chips">${others.map((x) => html`<button class="chip" aria-pressed=${this._with.includes(x.id)} @click=${() => (this._with = this._with.includes(x.id) ? this._with.filter((id) => id !== x.id) : [...this._with, x.id])}>${roomIcon(x.icon, 16)}${x.name}</button>`)}</div></section>` : nothing}
      <button class="btn pri" ?disabled=${!this._name.trim() || this._busy} @click=${this.store}>${icon("check", 18)}${t("scenes.save.do")}</button>`;
  }
  private one(s: HomeScene): TemplateResult {
    const { t, told } = this.ctx, o = this.order, now = where(o, s.id)!, own = s.own, lit = this.r && lampsOf(this.ctx.home, this.r.id).some((d) => isLit(this.ctx, d)), to = (by: number) => this.sort(put(o, s.id, now.part, now.at + by), s.id);
    return html`${own ? html`<section>${this.named()}</section>` : nothing}
      <section class="stack"><button class="r" role="switch" aria-checked=${now.part === "top"} @click=${() => this.sort(now.part === "top" ? put(o, s.id, "more", 0) : put(o, s.id, "top", o.top.length), s.id)}><span class="disc">${icon("home")}</span><span class="t"><b>${t("scenes.onpage")}</b></span><span class="sw"></span></button>
        <div class="r"><span class="disc">${icon("drag")}</span><span class="t"><b>${t("scenes.order")}</b><small class="num" aria-live="polite">${t("scenes.at", now.at + 1, o[now.part].length)}</small></span><button class="round" aria-label=${t("scenes.forward")} ?disabled=${now.at === 0} @click=${() => to(-1)}>${icon("up")}</button><button class="round" aria-label=${t("scenes.backward")} ?disabled=${now.at >= o[now.part].length - 1} @click=${() => to(1)}>${icon("down")}</button></div></section>
      ${own ? html`<section class="stack"><button class="r" ?disabled=${!lit || this._busy} @click=${async () => { if (await this.did({ scene: own, do: "light" })) { haptic(this, "success"); told(t("scenes.light.done", s.name)); } }}><span class="disc">${icon("bulb")}</span><span class="t"><b>${t("scenes.light")}</b><small>${t(lit ? "scenes.light.sub" : "scenes.save.dark")}</small></span></button>
        <button class="r bad" ?disabled=${this._busy} @click=${async () => { if (await this.did({ scene: own, do: "delete" })) { told(t("scenes.deleted", s.name), () => this.did({ scene: own, do: "back" })); this.go(""); } }}><span class="disc">${icon("trash")}</span><span class="t"><b>${t("scenes.delete")}</b></span></button></section>` : html`<p class="note">${t("scenes.foreign")}</p>`}`;
  }

  // ------------------------------------------------------------------ all of them

  private face(s: HomeScene, active: string | undefined, hand = false) {
    const [first, ...rest] = s.also ?? [], beside = s.part ?? (first ? `${this.ctx.t("scenes.also", roomNamed(this.ctx.home, first))}${rest.length ? ` +${rest.length}` : ""}` : ""), body = html`${orb(icon(moodOf(s.name), 17), s.colors)}<span><b>${s.name}</b>${beside ? html`<small>${beside}</small>` : nothing}</span>`;
    if (hand) return html`<span class="play">${body}</span><span class="dots">${icon("more", 20)}</span>`;
    return html`<button class="play" aria-pressed=${s.id === active} @click=${() => { if (this.r && performance.now() - this.dropped > 300) playScene(this.ctx, this.r, s); }}>${body}</button><button class="dots" aria-label=${this.ctx.t("scenes.edit", s.name)} @click=${() => { if (performance.now() - this.dropped > 300) this.go(s.id); }}>${icon("more", 20)}</button>`;
  }
  private all(r: HomeRoom): TemplateResult {
    const { t, home, states } = this.ctx, by = new Map(this.scenes.map((s) => [s.id, s])), o = this.draft ?? this.order, active = sceneNow(r, lampsOf(home, r.id), states), lit = lampsOf(home, r.id).some((d) => isLit(this.ctx, d)), held = by.get(this._held);
    const part = (p: Part) => html`<section class="part ${p} ${this._over === p ? "over" : ""}"><div class="frame" data-k="#${p}"></div><h3 class="lab" data-k="##${p}">${t(`scenes.${p}`)}</h3>
      <div class="grid" data-part=${p}>${repeat(o[p].filter((id) => by.has(id)), (id) => id, (id) => { const tint = tinted(id, by.get(id)!.colors); return html`<div class="s ${tint.on} ${this._held === id ? "gap" : ""} ${id === active ? "is" : ""}" style=${tint.css} data-k=${id}>${this.face(by.get(id)!, active)}</div>`; })}</div>${o[p].length ? nothing : html`<p class="none">${t(`scenes.${p}.none`)}</p>`}</section>`;
    return html`<button class="r save" ?disabled=${!lit} @click=${() => this.go("save")}><span class="disc ${lit ? "on" : ""}">${icon("plus")}</span><span class="t"><b>${t("scenes.save")}</b><small>${t(lit ? "scenes.save.sub" : "scenes.save.dark")}</small></span>${icon("chevron", 18)}</button>
      ${by.size ? html`<div class="all ${this.moves ? "moves" : ""}" style=${this.tall ? `min-height:${this.tall}px` : nothing} @pointerdown=${this.mouse} @touchstart=${this.touch} @keydown=${this.keys} @contextmenu=${(e: Event) => { if (this.off || this._held) e.preventDefault(); }} @dragstart=${(e: Event) => e.preventDefault()}>
        <p class="note">${t(matchMedia("(pointer: coarse)").matches ? "scenes.hint.touch" : "scenes.hint")}<span class="sr"> ${t("scenes.keys")}</span></p>${PARTS.map(part)}
        ${held ? html`<div class="hand s ${tinted(held.id, held.colors).on}" aria-hidden="true" inert>${this.face(held, active, true)}</div>` : nothing}</div>` : nothing}<div class="sr" role="status">${this._say}</div>`;
  }
  render() {
    const { t } = this.ctx, r = this.r;
    if (!r) return nothing;
    const scene = this.scenes.find((s) => s.id === this._page), page = this._page;
    return html`<tars-sheet .heading=${page === "save" ? t("scenes.save") : scene?.name ?? t("scenes.title")} .sub=${scene ? besideOf(this.ctx, scene) || r.name : r.name} .label=${t("nav.close")} .back=${page ? t("nav.back") : ""} @back=${() => this.go("")} @leaving=${() => this.dispatchEvent(new Event("leaving"))} @close=${() => this.dispatchEvent(new Event("close"))}>
      ${keyed(page, html`<div class="page ${page ? "in" : ""}">${page === "save" ? this.saving(r) : scene ? this.one(scene) : this.all(r)}</div>`)}</tars-sheet>`;
  }
  static styles = [style, motion, tintStyle, css`
    :host { display: contents; } .s { --base: var(--row); } .page { display: grid; gap: 22px; align-content: start; } .page.in > * { animation: come .5s var(--out) backwards; } .page.in > :nth-child(2) { animation-delay: 50ms; } .page.in > :nth-child(n + 3) { animation-delay: 95ms; }
    .all { display: grid; gap: 14px; align-content: start; user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; }
    .save { min-height: 62px; } .save > svg { color: var(--dim); } .r:disabled { opacity: .55; cursor: default; transform: none; } .r.bad .disc { color: var(--red); background: var(--red-bg); } .r .round { background: var(--row-hi); }
    /* the frame lies free behind its part, so that it can grow softly without moving what is in it */
    .part { position: relative; padding: 14px 12px 14px; } .part .lab { position: relative; margin: 0 4px 12px; } .frame { position: absolute; inset: 0 0 auto; height: 100%; border-radius: 22px; pointer-events: none; background: var(--card); box-shadow: var(--edge); transition: box-shadow .24s, background-color .24s; } .more .frame { background: none; }
    .moves .over .frame { box-shadow: inset 0 0 0 1.5px rgba(242, 239, 233, .5); }
    /* every row is as high as the others: then the place under the hand can be reckoned, and no line jumps */
    .grid { position: relative; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; grid-auto-rows: 64px; min-height: 64px; }
    .s { display: flex; align-items: stretch; border-radius: 18px; background: var(--row); box-shadow: var(--edge); cursor: grab; transition: background-color .24s, color .24s; } .play { flex: 1; display: flex; align-items: center; gap: 9px; padding: 6px 0 6px 12px; border-radius: inherit; line-height: 1.2; cursor: inherit; } .play span { flex: 1; }
    .play b { font-weight: 500; font-size: 14px; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; overflow-wrap: anywhere; hyphens: auto; hyphenate-limit-chars: 9 4 4; } .play small { display: block; margin-top: 1px; font-size: 11.5px; color: var(--dim); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; } b:has(+ small) { -webkit-line-clamp: 1; }
    .dots { width: 38px; display: grid; place-items: center; color: var(--dim); border-radius: inherit; } .s.is { background: var(--text); color: var(--ink); } .s.is :is(small, .dots) { color: rgba(20, 19, 17, .66); }
    .none { position: absolute; inset: 36px 18px 10px; display: grid; place-items: center; text-align: center; text-wrap: balance; font-size: 13px; line-height: 1.4; color: var(--dim); pointer-events: none; }
    .s.s.gap.gap { background: none; box-shadow: none; outline: 1.5px dashed rgba(242, 239, 233, .34); outline-offset: -2px; } .s.gap > * { visibility: hidden; }
    .hand { position: fixed; left: 0; top: 0; z-index: 20; pointer-events: none; will-change: transform; background: var(--row-hi); box-shadow: 0 16px 38px rgba(0, 0, 0, .55), 0 0 0 1px rgba(255, 255, 255, .16); scale: 1.05; transition: scale .24s var(--spring), box-shadow .24s; animation: lift .3s var(--spring); } .hand.lands { scale: 1; box-shadow: var(--edge); } @keyframes lift { from { scale: 1; } }
    .moves, .moves * { cursor: grabbing !important; }
    .now { display: flex; flex-wrap: wrap; gap: 6px 14px; padding: 14px 16px; border-radius: 22px; background: var(--card); box-shadow: var(--edge); font-size: 13px; color: var(--dim); } .bulb { display: inline-flex; align-items: center; gap: 7px; max-width: 100%; } .bulb i { width: 12px; height: 12px; flex: none; border-radius: 50%; box-shadow: inset 0 0 0 1.5px rgba(242, 239, 233, .3); } .bulb.on { color: var(--text); } .bulb.on i { background: var(--c); opacity: var(--k); box-shadow: 0 0 12px var(--c); }
    .ideas { margin-top: 10px; }
    @media (max-width: 350px) { .part { padding-inline: 8px; } .play { gap: 7px; padding-left: 9px; } .orb { width: 26px; height: 26px; } .play b { font-size: 13.5px; } .dots { width: 30px; } }
    @media (hover: hover) and (pointer: fine) { .all:not(.moves) .s:not(.is):hover { background: var(--row-hi); } .dots:hover { color: var(--text); } .is .dots:hover { color: var(--ink); } }
  `];
}
if (!customElements.get("tars-scenes")) customElements.define("tars-scenes", TarsScenes);
declare global { interface HTMLElementTagNameMap { "tars-scenes": TarsScenes } }
