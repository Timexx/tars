// <tars-room>: everything in one room. Scenes, lamps by group, blinds, what else is here, and the dock.
import { LitElement, css, html, nothing } from "lit";
import { guard } from "lit/directives/guard.js";
import { keyed } from "lit/directives/keyed.js";
import { repeat } from "lit/directives/repeat.js";
import { lampsOf, modesOf, roomDevices, type HomeDevice, type HomeMoment, type HomeRoom } from "../core/home";
import { lampNow, sceneNow, there, type Lamp } from "../core/live";
import { icon, type IconName } from "../ui/icons";
import { Glide, bloom, flow, haptic, motion } from "../ui/motion";
import { style } from "../ui/style";
import { roomCameras } from "./camera";
import type { Ctx } from "./ctx";
import { extrasAt } from "./extras";
import { modeOn, modeTile } from "./room-mode";
import { deviceSub } from "./device";
import "./dock";
import { drag, stepOf } from "./drag";
import { began, dimmer, grid, hm, momentIcon, momentLamps, percent, tiles, whole } from "./parts";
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
  private glide = new Glide(this);
  private keys = (e: KeyboardEvent) => { if (e.key === "Escape" && this._marked.length && !e.defaultPrevented) { e.preventDefault(); this._marked = []; } };
  connectedCallback() { super.connectedCallback(); addEventListener("keydown", this.keys); }
  disconnectedCallback() { super.disconnectedCallback(); removeEventListener("keydown", this.keys); }
  private get lamps() { return lampsOf(this.ctx.home, this.room.id).map((d) => ({ d, now: lampNow(d, this.ctx.states) })); }
  /** the light moments that somebody taps, in this room */
  private get moments() { return this.ctx.home.moments.filter((m) => m.room === this.room.id && m.plays === "button"); }
  willUpdate(changed: Map<string, unknown>) {
    // what is gone from the room can't stay marked
    const here = new Set(lampsOf(this.ctx.home, this.room.id).map((d) => d.id));
    if (changed.has("ctx") && this._marked.some((id) => !here.has(id))) this._marked = this._marked.filter((id) => here.has(id));
    // a chip that gets its second line grows, and the others glide out of its way
    this.glide.expect([...modesOf(this.ctx.home, this.room.id).map((m) => `mode:${m.id}`), ...this.moments.map((m) => `${m.id}${m.until ? " running" : ""}`), ...this.room.scenes.map((s) => s.id), this._all ? "all" : ""]);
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
      ${dock ? html`<span class="tick">${marked ? icon("check", 15) : nothing}</span>` : nothing}</div>`;
  }
  private play(m: HomeMoment, chip: HTMLElement) {
    const { ask, told, hand, home, t } = this.ctx, lamps = whole(momentLamps(home, m)), back = hand.before(lamps);
    bloom(chip);
    hand.forget(lamps);
    void ask({ type: "tars/home/moment", moment: m.id }).then(() => told(m.name, back), () => { haptic(this, "failure"); told(t("home.failed")); });
  }
  private moment(m: HomeMoment) {
    const { t, lang, home } = this.ctx, end = m.until ? Date.parse(m.until) : 0, now = Date.now(), running = end > now, first = running ? began(m) : 0;
    const reach = momentLamps(home, m).some((d) => lampNow(d, this.ctx.states).reach);
    return html`<button class="chip mo" data-k=${m.id} style=${running ? `--k:${Math.min(1, (end - now) / (end - first)).toFixed(3)}` : nothing} aria-pressed=${!!m.now} ?disabled=${!reach} @click=${(e: Event) => this.play(m, e.currentTarget as HTMLElement)}>${momentIcon(m.icon)}<span>${m.name}${running ? html`<small class="num">${t("room.moment.until", hm(m.until!, lang))}</small>` : nothing}</span>
      ${running ? keyed(m.until, guard([m.until], () => html`<i class="ebb" aria-hidden="true" style="animation-duration:${end - first}ms;animation-delay:${first - now}ms"></i>`)) : nothing}</button>`;
  }
  private scenes() {
    const { t, states, hand, told } = this.ctx, lamps = lampsOf(this.ctx.home, this.room.id), all = this.room.scenes.filter((s) => states[s.id] && states[s.id]!.state !== "unavailable"), now = sceneNow(this.room, lamps, states), moments = this.moments;
    if (!all.length && !moments.length) return nothing;
    const list = this._all ? all : all.slice(0, SCENES), both = all.length > 0 && moments.length > 0;
    const start = (id: string, name: string) => { const back = hand.before(whole(lamps)); hand.forget(whole(lamps)); void hand.do("scene.turn_on", [id]).then((ok) => { if (ok) told(name, back); }); };
    const own = repeat(moments, (m) => m.id, (m) => this.moment(m));
    const scenes = html`${repeat(list, (s) => s.id, (s) => html`<button class="chip" data-k=${s.id} aria-pressed=${s.id === now} @click=${() => start(s.id, s.name)}>${icon(MOODS.find(([re]) => re.test(s.name))?.[1] ?? "palette", 18)}<span>${s.part ? html`<small>${s.part}</small>` : nothing}${s.name}</span></button>`)}
      ${all.length > SCENES && !this._all ? html`<button class="chip more" @click=${() => (this._all = true)}>${t("room.scenes.all", all.length)}</button>` : nothing}`;
    const row = (name: string, chips: unknown) => html`<div class="row" role="group" aria-label=${name}><h3 class="lab">${name}</h3><div class="line">${chips}</div></div>`;
    return html`<section class="sc ${both ? "both" : ""}"><h2 class="lab">${t(both ? "room.both" : moments.length ? "room.moments" : "room.scenes")}</h2>
      <div class="scenes ${this._all ? "all" : ""}" data-slide>${both ? html`${row(t("room.moments"), own)}${row(t("room.scenes"), scenes)}` : html`${own}${scenes}`}</div></section>`;
  }
  private automatic() {
    const { t, ask, told, lang } = this.ctx, r = this.room;
    // a mode of the room is in charge, and says so itself
    if ((!r.automatic && !r.hold && r.kept === undefined) || modesOf(this.ctx.home, r.id).some(modeOn)) return nothing;
    const held = !!r.hold || r.kept !== undefined;
    const set = (service: "hold" | "release") => ask({ type: "call_service", domain: "tars", service, service_data: { room: r.id } }).then(() => told(t(service === "hold" ? "room.auto.pause.done" : "room.auto.resume.done", r.name)), () => told(t("home.failed")));
    return html`<div class="r auto"><span class="disc">${icon(held ? "hand" : "clock")}</span><span class="t"><b>${t(held ? "room.auto.paused" : "room.auto")}</b><small class="num">${r.kept !== undefined ? (r.kept ? t("room.auto.while", r.kept) : t("room.auto.other")) : r.hold ? t("room.auto.until", hm(r.hold, lang)) : t("room.auto.sub")}</small></span>
      <button class="btn small" @click=${() => void set(held ? "release" : "hold")}>${t(held ? "room.auto.resume" : "room.auto.pause")}</button></div>`;
  }
  render() {
    const { t, home, states } = this.ctx, r = this.room, lamps = this.lamps, live = lamps.filter((l) => l.now.reach), on = live.filter((l) => l.now.on), dims = on.filter((l) => l.now.dims);
    const dock = live.some((l) => l.now.dims || l.now.colored || l.now.whites), mean = dims.reduce((a, l) => a + l.now.level, 0) / (dims.length || 1), others = roomDevices(home, r.id).filter((d) => !d.light && d.kind !== "cover" && d.kind !== "button" && (d.kind as string) !== "camera"), covers = roomDevices(home, r.id).filter((d) => d.kind === "cover");
    const groups = r.groups.map((g) => ({ name: g.name, lamps: lamps.filter((l) => g.devices.includes(l.d.id)) })).filter((g) => g.lamps.length), seen = new Set<string>(), parts = groups.map((g) => ({ ...g, lamps: g.lamps.filter((l) => !seen.has(l.d.id) && seen.add(l.d.id)) })).filter((g) => g.lamps.length), rest = lamps.filter((l) => !seen.has(l.d.id));
    const block = (name: string | undefined, list: typeof lamps) => { const ids = list.filter((l) => l.now.reach).map((l) => l.d.id), all = ids.length > 0 && ids.every((id) => this._marked.includes(id)); return html`<div class="part">${name ? dock ? html`<button class="gn" aria-pressed=${all} aria-label=${t("lamp.markall", name)} @click=${() => this.mark(ids)}>${name}<span class="tick">${all ? icon("check", 15) : nothing}</span></button>` : html`<h3 class="gn">${name}</h3>` : nothing}<div class="lamps">${list.map((l) => this.tile(l.d, l.now, mean, dock))}</div></div>`; };
    const wakes = home.wake?.room === r.id ? wakeRow(this.ctx, true) : nothing, modes = modesOf(home, r.id);
    return html`<div class="wrap cascade ${this._marked.length ? "marking" : ""}">${home.wake?.now ? wakes : nothing}${modes.length ? html`<section class="grid">${repeat(modes, (m) => m.id, (m) => modeTile(this.ctx, m))}</section>` : nothing}${extrasAt(this.ctx, "room", true, r.id)}${this.scenes()}
      ${lamps.length ? html`<section><div class="top2"><h2 class="lab">${t("room.lamps")}</h2><span class="lab num">${t("room.lamps.sub", on.length, lamps.length)}</span></div><div class="parts ${parts.length + (rest.length ? 1 : 0) > 1 ? "two" : ""}">${parts.map((g) => block(g.name, g.lamps))}${rest.length ? block(parts.length ? t("room.others") : undefined, rest) : nothing}</div></section>` : nothing}
      ${roomCameras(this.ctx, r)}
      ${covers.length ? html`<section><h2 class="lab">${t("room.covers")}</h2><div class="grid">${covers.map((d) => html`<tars-cover .ctx=${this.ctx} .device=${d.id}></tars-cover>`)}</div></section>` : nothing}
      ${others.length ? html`<section><h2 class="lab">${t("room.also")}</h2><div class="grid">${others.map((d) => { const e = states[d.entities.main]; return html`<button class="r ${d.kind !== "contact" && there(e) && ["on", "playing", "cooling", "heating", "cool", "heat", "cleaning"].includes(e.state) && ["plug", "media", "climate", "vacuum"].includes(d.kind) ? "on" : ""}" @click=${() => this.ctx.show(d.id)}><span class="disc">${icon(d.kind as IconName)}</span><span class="t"><b>${d.name}</b><small>${there(e) || d.kind === "button" ? deviceSub(this.ctx, d.id, false) : t("room.gone")}</small></span>${icon("chevron", 18)}</button>`; })}</div></section>` : nothing}
      ${extrasAt(this.ctx, "room", false, r.id)}${home.wake?.now ? nothing : wakes}${this.automatic()}</div>
      ${dock ? html`<div class="foot"><tars-dock .ctx=${this.ctx} .room=${r} .marked=${this._marked} @done=${() => (this._marked = [])}></tars-dock></div>` : nothing}`;
  }
  static styles = [style, grid, tiles, motion, wakeStyle, css`
    :host { display: flex; flex-direction: column; flex: 1; } .wrap { flex: 1; display: grid; gap: 26px; align-content: start; padding-bottom: 24px; } section > .lab { margin-bottom: 12px; } .top2 { margin-bottom: 2px; }
    /* one row of chips that scrolls. The room above and below is for the light that leaves a chip that was tapped */
    .sc { min-width: 0; } .scenes, .both .line { display: flex; gap: 8px; overflow-x: auto; scrollbar-width: none; margin: -12px calc(var(--side, 20px) * -1); padding: 14px var(--side, 20px); scroll-padding: var(--side, 20px); } .scenes::-webkit-scrollbar, .line::-webkit-scrollbar { display: none; } .scenes.all { flex-wrap: wrap; overflow: visible; }
    .both .row, .both .line { display: contents; } .row > .lab { display: none; }
    .scenes .chip { position: relative; overflow: hidden; min-height: 44px; border-radius: 24px; padding: 6px 18px 6px 14px; line-height: 1.15; background: var(--card); box-shadow: var(--edge); transition: transform .5s var(--spring), background-color .24s var(--out), color .24s; } .chip small { display: block; font-size: 11.5px; opacity: .7; } .scenes .chip[aria-pressed="true"] { background: var(--text); } .scenes .more { color: var(--dim); } .chip:disabled { opacity: .5; cursor: default; transform: none; }
    /* the time of a running moment ebbs away like the light of a timer */
    .ebb { position: absolute; left: 18px; right: 18px; bottom: 4px; height: 2px; border-radius: 1px; background: var(--warm); transform-origin: 0 50%; transform: scaleX(var(--k, 1)); animation: ebb linear forwards; } @keyframes ebb { from { transform: scaleX(1); } to { transform: scaleX(0); } } [aria-pressed="true"] > .ebb { background: var(--ink); opacity: .5; }
    .parts { display: grid; gap: 20px; } .part { display: grid; gap: 10px; align-content: start; } .gn { display: flex; align-items: center; gap: 8px; min-height: 30px; font-weight: 500; position: relative; width: fit-content; } button.gn::before { content: ""; position: absolute; inset: -8px -10px; }
    .lamps { display: grid; gap: 10px; grid-template-columns: repeat(auto-fit, minmax(min(100%, 148px), 1fr)); grid-auto-rows: 1fr; } .tile { padding: 10px 4px 10px 5px; gap: 5px; } .tile .cover { pointer-events: none; } .ic { position: relative; width: 44px; height: 44px; display: grid; place-items: center; border-radius: 50%; flex: none; } .tile .t { position: relative; align-self: stretch; display: grid; align-content: center; padding-right: 10px; } .tile button:disabled { cursor: default; }
    .tick { width: 20px; height: 20px; border-radius: 50%; display: grid; place-items: center; box-shadow: inset 0 0 0 1.5px rgba(242, 239, 233, .4); opacity: 0; scale: .4; transition: opacity .2s, scale .5s var(--spring), background-color .2s; flex: none; } .tile .tick { position: absolute; left: 34px; top: calc(50% - 23px); pointer-events: none; } .marking .gn .tick, .tile.marked .tick { opacity: 1; scale: 1; } .marked .tick, [aria-pressed="true"] .tick { background: var(--text); color: var(--ink); box-shadow: none; } .tile.marked { box-shadow: inset 0 0 0 2px var(--text); } 
    .grid > .r { background: var(--card); box-shadow: var(--edge); border-radius: 20px; min-height: 62px; } .grid > .r > svg:last-child { color: var(--dim); } .auto { background: none; box-shadow: var(--edge); border-radius: 20px; padding-right: 10px; }
    .foot { animation: come .6s .12s var(--out) backwards; position: sticky; bottom: 0; z-index: 3; margin: 0 calc(var(--side, 20px) * -1); padding: 14px var(--side, 20px) calc(14px + env(safe-area-inset-bottom)); background: linear-gradient(transparent, var(--ground, var(--bg)) 22px); }
    @container (min-width: 640px) { .lamps { grid-template-columns: repeat(auto-fit, minmax(176px, 1fr)); }
      /* with room for it, moments and scenes each get a row of their own */
      .both > .lab { display: none; } .both .scenes { display: grid; grid-template-columns: minmax(0, 1fr); gap: 18px; margin: 0; padding: 0; overflow: visible; } .both .row { display: block; } .both .row > .lab { display: block; margin-bottom: 12px; } .both .line { display: flex; } .both .all .line { flex-wrap: wrap; overflow: visible; } }
    @container (min-width: 760px) { .parts.two { grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: 26px; } }
    @media (max-width: 899px) { .foot { padding: 0; background: none; } .foot tars-dock::part(dock) { border-radius: 26px 26px 0 0; padding-bottom: calc(14px + env(safe-area-inset-bottom)); } }
    @media (hover: hover) and (pointer: fine) { button.gn:hover .tick { opacity: 1; scale: 1; } }
  `];
}
customElements.define("tars-room", TarsRoom);
