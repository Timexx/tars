// <tars-room>: everything in one room. Scenes, lamps by group, blinds, what else is here, and the dock.
import { LitElement, css, html, nothing } from "lit";
import { lampsOf, roomDevices, type HomeDevice, type HomeRoom } from "../core/home";
import { lampNow, sceneNow, there, type Lamp } from "../core/live";
import { icon, type IconName } from "../ui/icons";
import { bloom, flow, motion } from "../ui/motion";
import { style } from "../ui/style";
import type { Ctx } from "./ctx";
import { deviceSub } from "./device";
import "./dock";
import { drag, stepOf } from "./drag";
import { dimmer, grid, hm, percent, tiles, whole } from "./parts";
import { wakeRow, wakeStyle } from "./watch";

const MOODS: [RegExp, IconName][] = [
  [/nacht|night|schlaf|sleep/i, "night"], [/les|read/i, "read"], [/film|movie|kino|tv/i, "film"], [/party|feier/i, "party"], [/morgen|morning|sonnenauf|sunrise|wake|aufwach/i, "early"],
  [/hell|bright|energ|konzentr|concentr|arbeit|work|focus/i, "day"], [/gemüt|cosy|cozy|relax|entspann|chill|sofa/i, "winddown"], [/abend|evening|dinner|essen|sunset|sonnenunter|dimm/i, "evening"],
];
const SCENES = 8;

export class TarsRoom extends LitElement {
  static properties = { ctx: { attribute: false }, room: { attribute: false }, _marked: { state: true }, _drag: { state: true }, _all: { state: true } };
  ctx!: Ctx;
  room!: HomeRoom;
  private _marked: string[] = [];
  private _drag = "";
  private _all = false;
  private keys = (e: KeyboardEvent) => { if (e.key === "Escape" && this._marked.length && !e.defaultPrevented) { e.preventDefault(); this._marked = []; } };
  connectedCallback() { super.connectedCallback(); addEventListener("keydown", this.keys); }
  disconnectedCallback() { super.disconnectedCallback(); removeEventListener("keydown", this.keys); }
  private get lamps() { return lampsOf(this.ctx.home, this.room.id).map((d) => ({ d, now: lampNow(d, this.ctx.states) })); }
  willUpdate(changed: Map<string, unknown>) {
    // what is gone from the room can't stay marked
    const here = new Set(lampsOf(this.ctx.home, this.room.id).map((d) => d.id));
    if (changed.has("ctx") && this._marked.some((id) => !here.has(id))) this._marked = this._marked.filter((id) => here.has(id));
  }
  private pressed?: HTMLElement;
  updated(changed: Map<string, unknown>) {
    // on a phone the dock grows over the lamps: the one that was just touched stays in sight
    if (!changed.has("_marked") || !this.pressed || !this._marked.length) return;
    const el = this.pressed; this.pressed = undefined;
    requestAnimationFrame(() => {
      const foot = this.renderRoot.querySelector<HTMLElement>(".foot"), over = foot ? el.getBoundingClientRect().bottom + 14 - foot.getBoundingClientRect().top : 0;
      if (over > 0) this.dispatchEvent(new CustomEvent<number>("lift", { detail: over, bubbles: true, composed: true }));
    });
  }
  private mark(ids: string[]) { const all = ids.every((id) => this._marked.includes(id)); this._marked = all ? this._marked.filter((id) => !ids.includes(id)) : [...new Set([...this._marked, ...ids])]; }

  private tile(d: HomeDevice, now: Lamp, mean: number, dock: boolean) {
    const { t, hand } = this.ctx, id = d.entities.main, marked = this._marked.includes(d.id), tap = (e: Event) => { if (!now.reach) return; this.pressed = (e.currentTarget as HTMLElement).closest<HTMLElement>(".tile") ?? undefined; if (dock) this.mark([d.id]); else void hand.turn([id], !now.on); };
    // a marked lamp takes the other marked ones along
    const group = () => (marked ? this.lamps.filter((l) => this._marked.includes(l.d.id)) : [{ d, now }]), key = `lamp:${d.id}`;
    const down = (e: PointerEvent) => {
      const dim = dimmer(() => this.ctx, key, group());
      if (now.dims && now.reach && !dim.none) drag(e, { move: (by) => { this._drag = d.id; dim.to(dim.start + by * 100); }, end: (by) => { this._drag = ""; dim.to(dim.start + by * 100, true); } });
    };
    const step = (e: KeyboardEvent) => { const by = stepOf(e), dim = dimmer(() => this.ctx, key, group()); if (by && !dim.none) dim.to(dim.start + by, true); };
    // only what is worth saying: something is wrong, or this one is different from the others
    const sub = !now.reach ? t("room.gone") : this._drag === d.id || (now.on && now.dims && Math.abs(now.level - mean) >= 8) ? percent(now.level) : "";
    return html`<div class="tile ${now.on ? "on" : ""} ${now.dims ? "dims" : ""} ${now.reach ? "" : "gone"} ${marked ? "marked" : ""}" style="--k:${now.level / 100};${flow(key, now.colors)}" @pointerdown=${down} @click=${tap}>
      <i class="fill"></i><i class="grip"></i>
      ${now.dims && now.reach ? html`<span class="cover" role="slider" tabindex="0" aria-label=${t("lamp.dim", d.name)} aria-valuemin="0" aria-valuemax="100" aria-valuenow=${now.level} aria-valuetext=${percent(now.level)} @keydown=${step}></span>` : nothing}
      <button class="ic" role="switch" aria-checked=${now.on} aria-label=${t("lamp.switch", d.name)} ?disabled=${!now.reach} @click=${(e: Event) => { e.stopPropagation(); if (!now.on) bloom((e.currentTarget as HTMLElement).firstElementChild); void hand.turn([id], !now.on); }}><span class="disc">${icon(d.segments?.length || d.can === "gradient" ? "strip" : d.kind === "plug" ? "plug" : "bulb")}</span></button>
      <button class="t" aria-pressed=${dock ? marked : nothing} aria-label=${dock ? t("lamp.mark", d.name) : d.name} ?disabled=${!now.reach} @click=${(e: Event) => { e.stopPropagation(); tap(e); }}><b>${d.name}</b>${sub ? html`<small class="num">${sub}</small>` : nothing}</button>
      ${dock ? html`<span class="tick">${marked ? icon("check", 16) : nothing}</span>` : nothing}</div>`;
  }
  private scenes() {
    const { t, states, hand, told } = this.ctx, lamps = lampsOf(this.ctx.home, this.room.id), all = this.room.scenes.filter((s) => states[s.id] && states[s.id]!.state !== "unavailable"), now = sceneNow(this.room, lamps, states);
    if (!all.length) return nothing;
    const list = this._all ? all : all.slice(0, SCENES);
    const start = (id: string, name: string) => { const back = hand.before(whole(lamps)); void hand.do("scene.turn_on", [id]).then((ok) => { if (ok) told(name, back); }); };
    return html`<section class="sc"><h2 class="lab">${t("room.scenes")}</h2><div class="scenes ${this._all ? "all" : ""}" data-slide>${list.map((s) => html`<button class="chip" aria-pressed=${s.id === now} @click=${() => start(s.id, s.name)}>${icon(MOODS.find(([re]) => re.test(s.name))?.[1] ?? "palette", 20)}<span>${s.part ? html`<small>${s.part}</small>` : nothing}${s.name}</span></button>`)}
      ${all.length > SCENES && !this._all ? html`<button class="chip more" @click=${() => (this._all = true)}>${t("room.scenes.all", all.length)}</button>` : nothing}</div></section>`;
  }
  private automatic() {
    const { t, ask, told, lang } = this.ctx, r = this.room;
    if (!r.automatic && !r.hold) return nothing;
    const set = (service: "hold" | "release") => ask({ type: "call_service", domain: "tars", service, service_data: { room: r.id } }).then(() => told(t(service === "hold" ? "room.auto.pause.done" : "room.auto.resume.done", r.name)), () => told(t("home.failed")));
    return html`<div class="r auto"><span class="disc">${icon(r.hold ? "hand" : "clock")}</span><span class="t"><b>${t(r.hold ? "room.auto.paused" : "room.auto")}</b><small class="num">${r.hold ? t("room.auto.until", hm(r.hold, lang)) : t("room.auto.sub")}</small></span>
      <button class="btn small" @click=${() => void set(r.hold ? "release" : "hold")}>${t(r.hold ? "room.auto.resume" : "room.auto.pause")}</button></div>`;
  }
  render() {
    const { t, home, states } = this.ctx, r = this.room, lamps = this.lamps, live = lamps.filter((l) => l.now.reach), on = live.filter((l) => l.now.on), dims = on.filter((l) => l.now.dims);
    const dock = live.some((l) => l.now.dims || l.now.colored || l.now.whites), mean = dims.reduce((a, l) => a + l.now.level, 0) / (dims.length || 1), others = roomDevices(home, r.id).filter((d) => !d.light && d.kind !== "cover" && d.kind !== "button"), covers = roomDevices(home, r.id).filter((d) => d.kind === "cover");
    const groups = r.groups.map((g) => ({ name: g.name, lamps: lamps.filter((l) => g.devices.includes(l.d.id)) })).filter((g) => g.lamps.length), seen = new Set<string>(), parts = groups.map((g) => ({ ...g, lamps: g.lamps.filter((l) => !seen.has(l.d.id) && seen.add(l.d.id)) })).filter((g) => g.lamps.length), rest = lamps.filter((l) => !seen.has(l.d.id));
    const block = (name: string | undefined, list: typeof lamps) => { const ids = list.filter((l) => l.now.reach).map((l) => l.d.id), all = ids.length > 0 && ids.every((id) => this._marked.includes(id)); return html`<div class="part">${name ? dock ? html`<button class="gn" aria-pressed=${all} aria-label=${t("lamp.markall", name)} @click=${() => this.mark(ids)}>${name}<span class="tick">${all ? icon("check", 16) : nothing}</span></button>` : html`<h3 class="gn">${name}</h3>` : nothing}<div class="lamps">${list.map((l) => this.tile(l.d, l.now, mean, dock))}</div></div>`; };
    const wakes = home.wake?.room === r.id ? wakeRow(this.ctx, true) : nothing;
    return html`<div class="wrap cascade ${this._marked.length ? "marking" : ""}">${home.wake?.now ? wakes : nothing}${this.scenes()}
      ${lamps.length ? html`<section><div class="top2"><h2 class="lab">${t("room.lamps")}</h2><span class="lab num">${t("room.lamps.sub", on.length, lamps.length)}</span></div><div class="parts ${parts.length + (rest.length ? 1 : 0) > 1 ? "two" : ""}">${parts.map((g) => block(g.name, g.lamps))}${rest.length ? block(parts.length ? t("room.others") : undefined, rest) : nothing}</div></section>` : nothing}
      ${covers.length ? html`<section><h2 class="lab">${t("room.covers")}</h2><div class="grid">${covers.map((d) => html`<tars-cover .ctx=${this.ctx} .device=${d.id}></tars-cover>`)}</div></section>` : nothing}
      ${others.length ? html`<section><h2 class="lab">${t("room.also")}</h2><div class="grid">${others.map((d) => { const e = states[d.entities.main]; return html`<button class="r ${d.kind !== "contact" && there(e) && ["on", "playing", "cooling", "heating", "cool", "heat", "cleaning"].includes(e.state) && ["plug", "media", "climate", "vacuum"].includes(d.kind) ? "on" : ""}" @click=${() => this.ctx.show(d.id)}><span class="disc">${icon(d.kind as IconName)}</span><span class="t"><b>${d.name}</b><small>${there(e) || d.kind === "button" ? deviceSub(this.ctx, d.id, false) : t("room.gone")}</small></span>${icon("chevron", 20)}</button>`; })}</div></section>` : nothing}
      ${home.wake?.now ? nothing : wakes}${this.automatic()}</div>
      ${dock ? html`<div class="foot"><tars-dock .ctx=${this.ctx} .room=${r} .marked=${this._marked} @done=${() => (this._marked = [])}></tars-dock></div>` : nothing}`;
  }
  static styles = [style, grid, tiles, motion, wakeStyle, css`
    :host { display: flex; flex-direction: column; flex: 1; } .wrap { flex: 1; display: grid; gap: 26px; align-content: start; padding-bottom: 24px; } section > .lab { margin-bottom: 12px; } .top2 { margin-bottom: 2px; }
    .sc { min-width: 0; } .scenes { display: flex; gap: 8px; overflow-x: auto; scrollbar-width: none; margin: 0 calc(var(--side, 20px) * -1); padding: 2px var(--side, 20px); scroll-padding: var(--side, 20px); } .scenes::-webkit-scrollbar { display: none; } .scenes.all { flex-wrap: wrap; overflow: visible; } .scenes .chip { min-height: 48px; border-radius: 24px; padding: 6px 18px 6px 14px; line-height: 1.15; background: var(--card); box-shadow: var(--edge); } .chip small { display: block; font-size: 12px; opacity: .7; } .chip[aria-pressed="true"] { background: var(--text); } .more { color: var(--dim); }
    .parts { display: grid; gap: 20px; } .part { display: grid; gap: 10px; align-content: start; } .gn { display: flex; align-items: center; gap: 8px; min-height: 30px; font-weight: 500; position: relative; width: fit-content; } button.gn::before { content: ""; position: absolute; inset: -8px -10px; }
    .lamps { display: grid; gap: 10px; grid-template-columns: repeat(auto-fit, minmax(min(100%, 148px), 1fr)); grid-auto-rows: 1fr; } .tile { padding: 10px 4px 10px 5px; gap: 5px; } .tile .cover { pointer-events: none; } .ic { position: relative; width: 48px; height: 48px; display: grid; place-items: center; border-radius: 50%; flex: none; } .tile .t { position: relative; align-self: stretch; display: grid; align-content: center; padding-right: 10px; } .tile button:disabled { cursor: default; }
    .tick { width: 20px; height: 20px; border-radius: 50%; display: grid; place-items: center; box-shadow: inset 0 0 0 1.5px rgba(242, 239, 233, .4); opacity: 0; scale: .4; transition: opacity .2s, scale .5s var(--spring), background-color .2s; flex: none; } .tile .tick { position: absolute; left: 34px; top: calc(50% - 23px); pointer-events: none; } .marking .gn .tick, .tile.marked .tick { opacity: 1; scale: 1; } .marked .tick, [aria-pressed="true"] .tick { background: var(--text); color: var(--ink); box-shadow: none; } .tile.marked { box-shadow: inset 0 0 0 2px var(--text); } 
    .grid > .r { background: var(--card); box-shadow: var(--edge); border-radius: 20px; min-height: 68px; } .grid > .r > svg:last-child { color: var(--dim); } .auto { background: none; box-shadow: var(--edge); border-radius: 20px; padding-right: 10px; }
    .foot { animation: come .6s .12s var(--out) backwards; position: sticky; bottom: 0; z-index: 3; margin: 0 calc(var(--side, 20px) * -1); padding: 14px var(--side, 20px) calc(14px + env(safe-area-inset-bottom)); background: linear-gradient(transparent, var(--ground, var(--bg)) 22px); }
    @container (min-width: 640px) { .lamps { grid-template-columns: repeat(auto-fit, minmax(176px, 1fr)); } }
    @container (min-width: 760px) { .parts.two { grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: 26px; } }
    @media (max-width: 899px) { .foot { padding: 0; background: none; } .foot tars-dock::part(dock) { border-radius: 26px 26px 0 0; padding-bottom: calc(14px + env(safe-area-inset-bottom)); } }
    @media (hover: hover) and (pointer: fine) { button.gn:hover .tick { opacity: 1; scale: 1; } }
  `];
}
customElements.define("tars-room", TarsRoom);
