// <tars-moment>: one light moment to work on. Above the picture of the room and what is chosen in it, below what happens when.
// Every change is saved at once and can be taken back.
import { LitElement, css, html, nothing, type PropertyValues } from "lit";
import { arrange, canSplit, leave, newId, ownWayOff, reorder, split, type Target } from "../core/compose";
import { lightAt } from "../core/curve";
import { PHASES, isLamp, nameOf, type Device, type Glow, type Goal, type Moment, type Phase, type Step } from "../core/model";
import { goalOf, lengthOf, stepsOf } from "../core/moment";
import type { Store } from "../core/store";
import { say, type Key, type Say } from "../core/texts";
import { hsOf, cssOf, rgbOf, type Rgb } from "../core/tone";
import { icon, type IconName } from "../ui/icons";
import { haptic, motion, still } from "../ui/motion";
import "../ui/slide";
import { WORK, style } from "../ui/style";
import "../ui/wheel";
import type { Pick } from "../ui/wheel";
import { andThen, asAlways, differs, faster, kindOf, levelOf, nudge, paintOf, samePaint, setKind, setLevel, setPaint, turnTo, type Kind, type Paint } from "./edit";
import "./line";
import { told, type Choice, type Drop, type Shift, type TarsMomentLine } from "./line";
import "./pic";
import { shownFor, type Placing, type Tapped, type TarsMomentPic } from "./pic";

/** Trying a light moment with the real lamps. Missing where there are none, or before the start. */
export interface Live {
  play(m: Moment, on: boolean, from: number, phase?: Phase): Promise<boolean>;
  back(): Promise<boolean>;
  look(lamps: string[]): Promise<Record<string, Goal>>;
}
export const MOMENT_ICONS: IconName[] = ["arrive", "film", "dinner", "winddown", "evening", "read", "party", "night", "early", "day", "media", "flash", "guests", "bulb", "moment"];
const WHITES = [2200, 2700, 4000], AMBER: Rgb = [255, 140, 58], ORANGE: Rgb = [255, 112, 34];

/** milliseconds: before this, whoever has come in counts as there anyway (see `_somebody` in choreo.py) */
const STAYS = 10_000;
export class TarsMoment extends LitElement {
  static properties = { store: { attribute: false }, live: { attribute: false }, mid: {}, _on: { state: true }, _phase: { state: true }, _track: { state: true }, _step: { state: true }, _lamps: { state: true }, _pic: { state: true }, _said: { state: true }, _making: { state: true }, _joining: { state: true }, _draft: { state: true }, _playing: { state: true }, _real: { state: true }, _tried: { state: true }, _wheel: { state: true }, _more: { state: true }, _add: { state: true }, _moved: { state: true } };
  store!: Store;
  live?: Live;
  /** which one */
  mid = "";
  private _on = true;
  private _phase?: Phase;
  private _track = "";
  private _step = "";
  /** lamps chosen one by one. None: the whole group */
  private _lamps: string[] = [];
  private _pic = true;
  /** lamps are being chosen for a new group, with the name it will get */
  private _making?: { name: string };
  private _joining = false;
  /** for people who can't see where something went */
  private _said = "";
  /** while a finger is moving */
  private _draft?: Moment;
  private _playing = false;
  private _real = false;
  private _tried = false;
  private _wheel = false;
  private _more = false;
  private _add = false;
  private _moved = false;
  private past: Moment[] = [];
  private ahead: Moment[] = [];
  private last = { key: "", at: 0 };

  private get s() { return this.store.s; }
  private get t(): Say { return say(this.s.language); }
  private get saved() { return this.s.options.choreo.moments.find((m) => m.id === this.mid); }
  private get m() { return this._draft ?? this.saved!; }
  private get light(): Glow {
    const h = this.s.house, skip = h.skip.work;
    if (this._phase) return h.curve[this._phase];
    return lightAt(h.plan.work, skip, h.curve, h.plan.work[skip.includes("evening") ? "day" : "evening"] + 60) ?? h.curve.evening;
  }
  private get phases() { return PHASES.filter((p) => !(this.s.house.skip.work.includes(p) && this.s.house.skip.free.includes(p))); }
  private get pic() { return this.renderRoot.querySelector<TarsMomentPic>("tars-moment-pic"); }
  private get line() { return this.renderRoot.querySelector<TarsMomentLine>("tars-moment-line"); }
  private device(id: string) { return this.store.inv.devices.find((d) => d.id === id); }
  private name(id: string) { const d = this.device(id); return d ? nameOf(this.s, d) : id; }
  private can = (id: string): Device["can"] => this.device(id)?.can;
  private get track() { return this.m.tracks.find((x) => x.id === this._track) ?? this.m.tracks[0]; }
  private get steps() { return stepsOf(this.m, this._on); }
  private get step() { const mine = this.steps.filter((s) => s.track === this.track?.id); return mine.find((s) => s.id === this._step) ?? mine[0]; }
  /** what a change of the light is meant for */
  private get lamps() { const some = this.some; return some.length ? some : (this.track?.lamps ?? []); }
  private get some() { return this._lamps.filter((l) => this.m.tracks.some((x) => x.lamps.includes(l))); }

  private keys = (e: KeyboardEvent) => {
    if (e.key === "Escape" && !e.defaultPrevented && (this._making || this._joining || this._moved)) { e.preventDefault(); this._making = undefined; this._joining = false; this._moved = false; this._lamps = []; return; }
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "z" && !(e.composedPath()[0] instanceof HTMLInputElement)) { e.preventDefault(); this.back(e.shiftKey); }
  };
  connectedCallback() { super.connectedCallback(); addEventListener("keydown", this.keys, true); }
  disconnectedCallback() { super.disconnectedCallback(); removeEventListener("keydown", this.keys, true); }
  willUpdate(c: PropertyValues) {
    if (c.has("mid")) { this._on = true; this._phase = undefined; this._lamps = []; this._making = undefined; this._joining = false; this._draft = undefined; this.past = []; this.ahead = []; this._track = this.saved?.tracks[0]?.id ?? ""; this._step = this.saved?.on[0]?.id ?? ""; }
  }

  // ------------------------------------------------------------------ changing

  /** Changes that belong together, such as those of one slider, are taken back together. */
  private edit(fn: (m: Moment) => void, key = "") {
    const now = this.saved;
    if (!now) return;
    const next = structuredClone(now), together = !!key && this.last.key === key && Date.now() - this.last.at < 1200;
    fn(next);
    if (JSON.stringify(next) === JSON.stringify(now)) return;
    this.last = { key, at: Date.now() };
    if (!together) this.past = [...this.past.slice(-49), now];
    this.ahead = []; this.write(next);
  }
  private write(m: Moment) {
    this._draft = undefined;
    this.store.change((s) => { const list = s.options.choreo.moments, i = list.findIndex((x) => x.id === m.id); if (i >= 0) list[i] = m; });
    this.requestUpdate();
  }
  private back(again = false) {
    const from = again ? this.ahead : this.past, to = again ? this.past : this.ahead, m = from.at(-1), now = this.saved;
    if (!m || !now) return;
    from.pop(); to.push(now); this.last = { key: "", at: 0 }; this.write(m);
  }
  private stepsIn(m: Moment) { return this._on ? m.on : (m.off ??= ownWayOff(m)); }
  private shift(d: Shift) {
    const put = (m: Moment) => { const s = this.stepsIn(m).find((x) => x.id === d.step); if (s) { s.at = Math.round(d.at); s.len = Math.round(d.len); } };
    if (d.end) { this.edit(put); return; }
    const next = structuredClone(this.saved!); put(next); this._draft = next;
  }
  private time(what: "at" | "len", d: number) { const s = this.step; if (s) { this.edit((m) => { const x = this.stepsIn(m).find((y) => y.id === s.id); if (x) x[what] = nudge(x[what], d); }, `${what}${s.id}`); haptic(this, "selection"); } }
  /** The goal that is being worked on: that of the step if it has one of its own, otherwise that of the lamps at this time of the day. */
  private get goal(): Goal { const s = this.step, l = this.lamps; if (s && s.to !== "look") return s.to === "off" ? { off: true } : s.to; const all = l.map((x) => goalOf(this.m, x, this._phase)); return all.find((g) => kindOf(g) !== "off") ?? all[0] ?? { day: 100 }; }
  private kind(k: Kind) {
    const s = this.step, lamps = this.lamps, light = this.light;
    this.edit((m) => {
      const x = this.stepsIn(m).find((y) => y.id === s?.id), first = m.on.find((y) => y.track === s?.track);
      if (!x) return;
      // the first step brings the lamps to their look. What comes later has a goal of its own.
      if (x.to === "look" || (this._on && x.id === first?.id)) { if (x.to !== "look") x.to = "look"; setKind(m, lamps, k, light, this.can, this._phase); return; }
      x.to = k === "off" ? "off" : turnTo(x.to === "off" ? { off: true } : (x.to as Goal), k, light);
    });
  }
  private level(v: number) {
    const s = this.step;
    this.edit((m) => { const x = this.stepsIn(m).find((y) => y.id === s?.id); if (!x) return; if (x.to === "look") setLevel(m, this.lamps, v, this._phase); else if (x.to !== "off") x.to = ("day" in x.to ? { ...x.to, day: v } : { ...x.to, bri: v }) as Goal; }, `level${s?.id}${this._lamps}${this._phase}`);
  }
  private paint(p: Paint, key = "") {
    const s = this.step;
    this.edit((m) => {
      const x = this.stepsIn(m).find((y) => y.id === s?.id); if (!x) return;
      if (x.to === "look") setPaint(m, this.lamps, p, this.can, this._phase); else if (x.to !== "off") { const { kelvin: _k, rgb: _r, ...rest } = x.to as { bri: number; kelvin?: number; rgb?: Rgb }; x.to = { ...rest, ...p } as Goal; }
    }, key);
  }
  /** Puts lamps somewhere else, or brings in one that was not there. */
  private put(lamps: string[], to: { track: string; lamp?: string } | { fresh: true; before?: string; name?: string }) {
    let id = "track" in to ? to.track : newId("group");
    const was = this.m.tracks.find((x) => x.lamps.includes(lamps[0]))?.id, target: Target = "track" in to ? to : { fresh: { id, name: to.name || (lamps.length === 1 ? this.name(lamps[0]) : this.next) }, before: to.before };
    this.edit((m) => arrange(m, lamps, target));
    const there = this.saved!.tracks.find((x) => x.lamps.includes(lamps[0]));
    id = there?.id ?? id; this._track = id; this._step = ""; this._lamps = there && there.lamps.length > lamps.length ? lamps : []; this._add = false; this._moved = false; this._joining = false;
    this._said = id === was ? this.t("moment.sorted") : this.t("moment.moved", lamps.length > 1 ? this.t("moment.lamps.n", lamps.length) : this.name(lamps[0]), there?.name ?? "");
  }
  /** "Group 4": the next name that is not taken */
  private get next() { const taken = new Set(this.m.tracks.map((x) => x.name)); for (let i = this.m.tracks.length + 1; ; i++) { const name = this.t("moment.track.new", i); if (!taken.has(name)) return name; } }
  private begin = () => { this._making = { name: "" }; this._lamps = []; void this.updateComplete.then(() => { if (this.clientWidth < 780) this.line?.scrollIntoView({ block: "start", behavior: still() ? "auto" : "smooth" }); }); };
  private make() {
    const lamps = this.some, own = this._making?.name.trim(), whole = this.m.tracks.find((x) => x.lamps.length === lamps.length && x.lamps.every((l) => lamps.includes(l)));
    this._making = undefined;
    if (!lamps.length) return;
    // all lamps of a group that is there already: it only gets the new name
    if (whole) { this.edit((m) => { if (own) m.tracks.find((x) => x.id === whole.id)!.name = own; }); this._lamps = []; this._track = whole.id; } else this.put(lamps, { fresh: true, name: own });
    haptic(this, "success");
  }
  private apart(track: string) { this.edit((m) => split(m, track, this.called)); this._lamps = []; this._step = ""; haptic(this, "selection"); this.told(this.t("moment.group.split.done")); }
  /** Into the field with the name of the group, all of it marked. */
  private rename(track: string) { this.choose({ track, step: "" }); void this.updateComplete.then(() => { const el = this.renderRoot.querySelector<HTMLInputElement>(".nm2"); el?.focus(); el?.select(); }); }
  private out(lamps: string[]) { this.edit((m) => leave(m, lamps)); this._lamps = []; this._step = ""; this._moved = false; }
  private dropped(d: Drop) {
    if (d.track) { this.edit((m) => reorder(m, d.track!, d.before)); this._said = this.t("moment.sorted"); } else if (d.lamps) this.put(d.lamps, d.fresh ? { fresh: true, before: d.before } : { track: d.into!, lamp: d.lamp });
    haptic(this, "selection");
  }
  private choose({ track, step, lamp, more }: Choice) {
    const some = this.some;
    if (more === "group") { const mine = this.m.tracks.find((x) => x.id === track)!.lamps, all = mine.every((l) => some.includes(l)); this._lamps = all ? some.filter((l) => !mine.includes(l)) : [...some, ...mine.filter((l) => !some.includes(l))]; }
    else if (!lamp) this._lamps = [];
    else if (more === "one") this._lamps = some.includes(lamp) ? some.filter((l) => l !== lamp) : [...some, lamp];
    else if (more === "range" && some.length) { const all = this.m.tracks.flatMap((x) => x.lamps), [a, b] = [all.indexOf(some[0]), all.indexOf(lamp)].sort((x, y) => x - y); this._lamps = [some[0], ...all.slice(a, b + 1).filter((l) => l !== some[0])]; }
    else this._lamps = [lamp];
    this._joining = false; this._moved = false;
    if (!this._making) { this._track = track; this._step = step; }
  }
  private tapped({ id, more }: Tapped) {
    const x = this.m.tracks.find((y) => y.lamps.includes(id))!;
    if (more || this._making) { this.choose({ track: x.id, step: "", lamp: id, more: "one" }); return; }
    this.choose({ track: x.id, step: "", lamp: (this.some.length === 1 && this.some[0] === id) || x.lamps.length === 1 ? undefined : id });
  }
  private async takeNow() {
    const t = this.t, look = await this.live!.look(this.m.tracks.flatMap((x) => x.lamps)).catch(() => undefined);
    if (!look) { this.told(t("moment.failed")); return; }
    this.edit((m) => { for (const [l, g] of Object.entries(look)) (this._phase ? (m.looks[this._phase] ??= {}) : m.looks.all)[l] = g; });
    this.told(t("moment.now.done"));
  }
  /** Back to the list, or out of the settings. The page around it knows how. */
  private leave(name: "up" | "quit") { this.dispatchEvent(new CustomEvent(name, { bubbles: true, composed: true })); }
  private told(text: string) { this.dispatchEvent(new CustomEvent("told", { detail: text })); }

  // ------------------------------------------------------------------ playing

  private seek(t: number) { this.pic?.stop(); this._playing = false; const end = this.pic?.length ?? 0; this.pic?.seek(Math.min(t, end)); this.line?.head(Math.min(t, end)); }
  private play() {
    const pic = this.pic;
    if (!pic) return;
    if (this._playing) { pic.stop(); this._playing = false; return; }
    const length = pic.length, from = pic.at >= length ? 0 : pic.at;
    this._playing = true;
    if (this._real && this.live) {
      this._tried = true;
      const by = length / Math.max(1, shownFor(length));
      void this.live.play(faster(this.m, by), this._on, Math.round(from / by), this._phase).then((ok) => { if (!ok) this.told(this.t("moment.failed")); });
    }
    pic.play(from, (at) => this.line?.head(at), () => (this._playing = false));
  }
  /** Lamps are moved in the picture. That holds for every light moment of the room. The others keep the place they had by themselves, or they would move along. */
  private place({ id, all }: Placing) { this.store.change((s) => { for (const [l, at] of Object.entries(all)) if (l === id || !s.devices[l]?.at) s.devices[l] = { ...s.devices[l], at }; }, this.t("moment.placed", this.name(id))); haptic(this, "selection"); }
  private called = (lamp: string) => this.name(lamp);
  private get placed() { return this.m.tracks.some((x) => x.lamps.some((l) => this.s.devices[l]?.at)); }
  /** What is worth looking at now: the end, or where the chosen lamps still have their light. */
  private rest(): number {
    const pic = this.pic!, s = this.step;
    if (!this._on) return s && this.m.off ? s.at : 0;
    return !s || this.lamps.some((l) => pic.then(l, pic.length).on) || s.to === "off" ? pic.length : s.at + s.len;
  }
  updated(c: PropertyValues) {
    if (!this._playing && !this._draft) this.line?.head(this.pic?.at ?? 0);
    const pic = this.pic;
    if (pic && ["_on", "mid", "_track", "_step", "_lamps", "_phase"].some((k) => c.has(k)) && !(this._playing && !c.has("_on"))) { if (c.has("_on") || c.has("mid")) pic.stop(); void pic.updateComplete.then(() => { if (!pic.playing) this.seek(this.rest()); }); }
  }

  // ------------------------------------------------------------------ parts of the page

  private head() {
    const t = this.t, m = this.m;
    return html`<div class="top"><header><button class="chip up" @click=${() => this.leave("up")}>${icon("back", 16)}${t("settings.moments")}</button><div class="who"><button class="disc on" aria-label=${t("moment.icon")} aria-expanded=${this._more} @click=${() => (this._more = !this._more)}>${icon(MOMENT_ICONS.includes(m.icon as IconName) ? (m.icon as IconName) : "moment")}</button>
        <div><input class="nm" aria-label=${t("moment.name")} maxlength="80" autocomplete="off" .value=${m.name} @change=${(e: Event) => { const el = e.target as HTMLInputElement, v = el.value.trim(); if (v) this.edit((x) => (x.name = v)); else el.value = m.name; }} @keydown=${(e: KeyboardEvent) => { if (e.key === "Enter") (e.target as HTMLElement).blur(); }}><p class="note">${this.s.rooms.find((r) => r.id === m.room)?.name ?? ""} · ${t(`moment.plays.${m.plays}`)}</p></div></div>
      ${this.ways()}<div class="undo"><button class="round" aria-label=${t("nav.undo")} title=${t("nav.undo")} ?disabled=${!this.past.length} @click=${() => this.back()}>${icon("undo")}</button><button class="round flip" aria-label=${t("nav.redo")} title=${t("nav.redo")} ?disabled=${!this.ahead.length} @click=${() => this.back(true)}>${icon("undo")}</button></div><button class="round x" aria-label=${t("nav.close")} @click=${() => this.leave("quit")}>${icon("close")}</button></header>
      ${this._more ? html`<section class="card more"><div class="icons" role="radiogroup" aria-label=${t("moment.icon")}>${MOMENT_ICONS.map((i) => html`<button class="round" role="radio" aria-checked=${m.icon === i} aria-label=${i} @click=${() => this.edit((x) => (x.icon = i))}>${icon(i)}</button>`)}</div>${m.plays === "button" ? html`<p class="note">${t("moment.voice")}</p>` : nothing}<button class="btn small rm" @click=${() => this.dispatchEvent(new Event("remove"))}>${icon("trash", 18)}${t("moment.remove")}</button></section>` : nothing}</div>`;
  }
  private bar() {
    const t = this.t, length = lengthOf(this.steps), shown = shownFor(length);
    return html`<div class="bar"><button class="btn pri small go" @click=${() => this.play()}>${icon(this._playing ? "stop" : "play", 18)}${t(this._playing ? "moment.stop" : "moment.play")}</button>
      ${this.live ? html`<button class="live" role="switch" aria-checked=${this._real} @click=${() => { this._real = !this._real; haptic(this, "selection"); }}><i class="sw"></i><span>${t("moment.live")}</span></button>${this._tried ? html`<button class="chip" @click=${() => { this._tried = false; void this.live!.back().then((ok) => this.told(t(ok ? "moment.back.done" : "moment.failed"))); }}>${icon("undo", 16)}${t("moment.back")}</button>` : nothing}` : nothing}
      ${shown < length ? html`<span class="note fast">${t("moment.fast", told(length, t, this.s.language), Math.round(shown / 1000))}</span>` : nothing}
      ${this.ways()}${this.times()}<span class="gap"></span>${this.adding()}
      <button class="round eye" aria-pressed=${!this._pic} aria-label=${t(this._pic ? "moment.pic.hide" : "moment.pic.show")} title=${t(this._pic ? "moment.pic.hide" : "moment.pic.show")} @click=${() => (this._pic = !this._pic)}>${icon(this._pic ? "noPicture" : "picture", 18)}</button></div>`;
  }
  /** Coming on and going off. Beside the name where there is space for it, otherwise above the line of time. */
  private ways() {
    const t = this.t;
    return this.m.plays === "room" ? html`<div class="seg way" role="radiogroup" aria-label=${t("moment.way")}>${([true, false] as const).map((on) => html`<button role="radio" aria-checked=${this._on === on} @click=${() => { this._on = on; this._lamps = []; this._step = ""; }}>${t(on ? "moment.way.on" : "moment.way.off")}</button>`)}</div>` : nothing;
  }
  private times() {
    const t = this.t, m = this.m;
    return html`<div class="times" role="radiogroup" aria-label=${t("moment.when")} data-slide><button class="chip" role="radio" aria-checked=${!this._phase} @click=${() => (this._phase = undefined)}>${t("moment.when.all")}</button>
      ${this.phases.map((p) => html`<button class="chip ph" role="radio" aria-label=${t(`phase.${p}` as Key)} title=${t(`phase.${p}` as Key)} aria-checked=${this._phase === p} @click=${() => (this._phase = p)}>${icon(p as IconName, 18)}${this._phase === p ? t(`phase.${p}` as Key) : nothing}${differs(m, p) ? html`<i class="dot"></i><span class="sr">${t("moment.differs")}</span>` : nothing}</button>`)}</div>`;
  }
  private swatch(css: string, on: boolean, name: string, pick: () => void, sign?: IconName) { return html`<button class="swatch" role="radio" aria-checked=${on} aria-label=${name} title=${name} style="--c:${css}" @click=${pick}>${sign ? icon(sign, 18) : nothing}</button>`; }
  private goalCard() {
    const t = this.t, s = this.step, g = this.goal, kind = kindOf(g), lamps = this.lamps, cans = lamps.map(this.can), colour = cans.some((c) => c === "color" || c === "gradient"), white = colour || cans.some((c) => c === "temp"), dims = cans.some(Boolean), look = s?.to === "look", first = !!s && this._on && this.m.on.find((x) => x.track === s.track)?.id === s.id;
    const phase = look && this._phase ? this._phase : undefined, list = look ? lamps.map((l) => goalOf(this.m, l, phase)).filter((x) => kindOf(x) !== "off") : [g], level = Math.round(list.reduce((sum, x) => sum + levelOf(x), 0) / (list.length || 1)), p = paintOf(g), light = this.light;
    const max = kind === "day" ? Math.max(150, level) : 100, tint = cssOf(p && "rgb" in p ? p.rgb : rgbOf({ k: p && "kelvin" in p ? p.kelvin : light.kelvin }));
    const wheel = p && "rgb" in p ? hsOf(p.rgb) : { h: 28, s: 60 }, colours: [Rgb, Key][] = kind === "day" ? [[AMBER, "moment.colour.amber"]] : [[AMBER, "moment.colour.amber"], [ORANGE, "moment.colour.orange"]], own = !!p && !("kelvin" in p ? WHITES.includes(p.kelvin) : colours.some(([c]) => samePaint(p, { rgb: c })));
    return html`<div class="goal"><div class="seg" role="radiogroup" aria-label=${t("moment.goal")}>${(["day", "fixed", "off"] as const).map((k) => html`<button role="radio" aria-checked=${kind === k} @click=${() => this.kind(k)}>${t(`moment.goal.${k}`)}</button>`)}</div>
      ${phase ? html`<p class="only">${icon(phase as IconName, 16)}<span>${t("moment.when.hint", t(`phase.${phase}` as Key))}</span>${differs(this.m, phase, lamps) ? html`<button @click=${() => this.edit((m) => asAlways(m, lamps, phase))}>${t("moment.when.same")}</button>` : nothing}</p>` : nothing}
      ${kind === "off" || !dims ? nothing : html`<div class="lv"><div class="l2"><span>${t("moment.bright")}</span><b class="num">${level} %</b></div><tars-slide .value=${level} .min=${1} .max=${max} .step=${1} .label=${t("moment.bright")} .text=${`${level} %`} .track=${`linear-gradient(90deg, #17120f, ${tint})`} @slide=${(e: CustomEvent<number>) => this.level(e.detail)}></tars-slide>${kind === "day" ? html`<p class="note">${t("moment.goal.day.sub", level)}</p>` : nothing}</div>
      ${white ? html`<div class="sws" role="radiogroup" aria-label=${t("moment.colour")}>${kind === "day" ? this.swatch(cssOf(rgbOf({ k: light.kelvin })), !p, t("moment.colour.day"), () => this.paint(undefined), "day") : nothing}
        ${WHITES.map((k) => this.swatch(cssOf(rgbOf({ k })), !!p && "kelvin" in p && p.kelvin === k, `${k} K`, () => this.paint({ kelvin: k })))}
        ${colour ? html`${colours.map(([c, name]) => this.swatch(cssOf(c), samePaint(p, { rgb: c }), t(name), () => this.paint({ rgb: c })))}
        <button class="swatch any ${own ? "own" : ""}" aria-expanded=${this._wheel} aria-label=${t("moment.colour.any")} title=${t("moment.colour.any")} style="--c:${own ? tint : "transparent"}" @click=${() => (this._wheel = !this._wheel)}>${icon(this._wheel ? "close" : "plus", 18)}</button>` : nothing}</div>
        ${this._wheel && colour ? html`<tars-wheel .spots=${[wheel]} .names=${[t("moment.colour.any")]} @pick=${(e: CustomEvent<Pick>) => this.paint({ rgb: rgbOf({ h: e.detail.h, s: e.detail.s }) }, `wheel${s?.id}${this._lamps}`)}></tars-wheel>` : nothing}` : nothing}`}
      ${this.live && look && first ? html`<button class="chip" @click=${() => this.takeNow()}>${icon("bulb", 16)}${t("moment.now")}</button>` : nothing}</div>`;
  }
  private panel() {
    const t = this.t, x = this.track, s = this.step;
    if (this._making) return this.making(this._making);
    if (!x) return html`<section class="card insp"><p class="note">${t("moment.lamp.none")}</p>${this.adding()}</section>`;
    const some = this.some, mine = this.steps.filter((y) => y.track === x.id), auto = !this._on && !this.m.off, lang = this.s.language, one = x.lamps.length === 1;
    const dial = (what: "at" | "len", v: number) => html`<div class="dial"><span class="lab">${t(`moment.${what}`)}</span><span class="time"><button class="round" aria-label=${t(`moment.${what}.less`)} ?disabled=${v <= 0} @click=${() => this.time(what, -1)}>${icon("minus")}</button><b class="num" aria-live="polite">${v ? told(v, t, lang) : t("moment.at.once")}</b><button class="round" aria-label=${t(`moment.${what}.more`)} @click=${() => this.time(what, 1)}>${icon("plus")}</button></span></div>`;
    return html`<section class="card insp" aria-live="off"><div class="ih">${some.length ? html`<button class="round" aria-label=${t("nav.back")} @click=${() => { this._lamps = []; this._moved = false; }}>${icon("back", 18)}</button><h2>${some.length > 1 ? t("moment.lamps.n", some.length) : this.name(some[0])}</h2>` : html`<input class="nm2" aria-label=${t("moment.track.name")} maxlength="80" autocomplete="off" .value=${x.name} @change=${(e: Event) => { const el = e.target as HTMLInputElement, v = el.value.trim(); if (v) this.edit((m) => (m.tracks.find((y) => y.id === x.id)!.name = v)); else el.value = x.name; }} @keydown=${(e: KeyboardEvent) => { if (e.key === "Enter") (e.target as HTMLElement).blur(); }}><i class="pen" aria-hidden="true">${icon("edit", 15)}</i>`}
        ${!some.length && mine.length > 1 ? html`<div class="seg mini" role="radiogroup">${mine.map((y, i) => html`<button role="radio" aria-label=${t("moment.step.n", i + 1)} aria-checked=${y.id === s?.id} @click=${() => (this._step = y.id)}>${i + 1}</button>`)}</div>` : nothing}</div>
      ${auto ? html`<p class="note">${t("moment.way.back")}</p><button class="btn" @click=${() => this.edit((m) => (m.off = ownWayOff(m)))}>${t("moment.way.own")}</button>` : html`${this.goalCard()}
        ${some.length || !s ? nothing : html`<div class="dials">${dial("at", s.at)}${dial("len", s.len)}</div>${this._on && this.m.plays === "room" && (s.stay || s.at >= STAYS) ? this.staying(s) : nothing}`}
        ${some.length ? this.moving(some) : html`<div class="acts">${mine.length < 6 ? html`<button class="chip" @click=${() => { let id = ""; this.edit((m) => { const list = this.stepsIn(m), next = andThen(list, x.id); id = next.id; list.push(next); }); this._step = id; }}>${icon("next", 16)}${t("moment.step.add")}</button>` : nothing}
          ${mine.length > 1 && s ? html`<button class="chip" @click=${() => { this.edit((m) => { const list = this.stepsIn(m), i = list.findIndex((y) => y.id === s.id); list.splice(i, 1); }); this._step = ""; }}>${icon("trash", 16)}${t("moment.step.remove")}</button>` : nothing}
          ${one ? html`<button class="chip" @click=${() => { this._lamps = [x.lamps[0]]; this._moved = true; }}>${icon("swap", 16)}${t("moment.lamp.move")}</button>` : nothing}
          ${canSplit(this.m, x.id) ? html`<button class="chip" title=${t("moment.group.split.title")} @click=${() => this.apart(x.id)}>${icon("split", 16)}${t("moment.group.split")}</button>` : nothing}
          ${!one && this.m.tracks.length > 1 ? html`<button class="chip" aria-expanded=${this._joining} @click=${() => (this._joining = !this._joining)}>${icon("merge", 16)}${t("moment.group.join")}</button>` : nothing}
          ${!this._on ? html`<button class="chip" @click=${() => { this.edit((m) => { delete m.off; }); this._step = ""; }}>${icon("undo", 16)}${t("moment.way.auto")}</button>` : nothing}</div>
          ${this._joining ? html`<div class="join"><h3 class="lab">${t("moment.group.join.with")}</h3><div class="chips">${this.m.tracks.filter((y) => y !== x).map((y) => html`<button class="chip" @click=${() => { this.put([...x.lamps], { track: y.id }); this._lamps = []; }}>${y.name}</button>`)}</div></div>` : nothing}`}`}</section>`;
  }
  /** A step much later can be only for whoever stays: nobody needs it bright when they have only passed through. */
  private staying(s: Step) {
    const t = this.t, on = !!s.stay, sensed = this.store.inv.devices.some((d) => (d.kind === "motion" || d.kind === "presence") && this.s.devices[d.id]?.room === this.m.room && !this.s.devices[d.id].hidden);
    // without a sensor somebody always counts as there
    return !sensed && !on ? nothing : html`<button class="stays" role="switch" aria-checked=${on} @click=${() => { haptic(this, "selection"); this.edit((m) => { const x = m.on.find((y) => y.id === s.id)!; if (x.stay) delete x.stay; else x.stay = true; }); }}><b>${t("moment.stay")}</b><i class="sw"></i></button>`;
  }
  /** A new group by hand: tap the lamps, give it a name, done. The groups of the room from the settings are a short cut. */
  private making({ name }: { name: string }) {
    const t = this.t, n = this.some.length, all = this.m.tracks.flatMap((x) => x.lamps), own = (this.s.rooms.find((r) => r.id === this.m.room)?.groups ?? []).map((g) => ({ name: g.name, lamps: g.devices.filter((l) => all.includes(l)) })).filter((g) => g.lamps.length);
    return html`<section class="card insp making"><div class="ih"><button class="round" aria-label=${t("nav.cancel")} title=${t("nav.cancel")} @click=${() => { this._making = undefined; this._lamps = []; }}>${icon("close", 18)}</button><h2>${t("moment.track.add")}</h2></div>
      <p class="note">${t("moment.group.pick")}</p>
      ${own.length ? html`<div><h3 class="lab">${t("moment.group.rooms")}</h3><div class="chips">${own.map((g) => html`<button class="chip" aria-pressed=${g.lamps.length === n && g.lamps.every((l) => this._lamps.includes(l))} @click=${() => { this._lamps = g.lamps; this._making = { name: g.name }; }}>${g.name}</button>`)}</div></div>` : nothing}
      <div class="mk"><input class="field" aria-label=${t("moment.track.name")} placeholder=${this.next} maxlength="80" autocomplete="off" .value=${name} @input=${(e: Event) => { this._making = { name: (e.target as HTMLInputElement).value }; }} @keydown=${(e: KeyboardEvent) => { if (e.key === "Enter" && n) this.make(); }}>
      <button class="btn pri" ?disabled=${!n} @click=${() => this.make()}>${icon("check", 18)}<span class="long">${n > 1 ? t("moment.group.do.n", n) : t("moment.group.do")}</span><span class="short">${t("moment.group.ok")}</span></button></div></section>`;
  }
  private moving(lamps: string[]) {
    const t = this.t, all = this.m.tracks, in_ = all.filter((x) => lamps.some((l) => x.lamps.includes(l))), only = in_.length === 1 ? in_[0] : undefined;
    return html`${this._moved ? html`<div class="chips">${all.filter((x) => x !== only).map((x) => html`<button class="chip" @click=${() => this.put(lamps, { track: x.id })}>${icon("next", 16)}${x.name}</button>`)}${only && only.lamps.length === lamps.length ? nothing : html`<button class="chip" @click=${() => this.put(lamps, { fresh: true })}>${icon("plus", 16)}${t("moment.track.add")}</button>`}</div>` : html`<div class="acts">${lamps.length > 1 && !(only && only.lamps.length === lamps.length) ? html`<button class="chip" @click=${() => { this.put(lamps, { fresh: true }); this.rename(this._track); }}>${icon("group", 16)}${t("moment.group.make")}</button>` : nothing}<button class="chip" @click=${() => (this._moved = true)}>${icon("swap", 16)}${t("moment.lamp.move")}</button><button class="chip" @click=${() => this.out(lamps)}>${icon("hide", 16)}${t("moment.lamp.out")}</button></div>`}`;
  }
  /** Lamps that are not in it yet: those of the room first. For the light of a room only those. */
  private adding() {
    const t = this.t, m = this.m, taken = new Set(m.tracks.flatMap((x) => x.lamps)), s = this.s;
    const free = this.store.inv.devices.filter((d) => isLamp(d, s) && !s.devices[d.id]?.hidden && s.devices[d.id]?.room && !taken.has(d.id) && (m.plays === "button" || s.devices[d.id].room === m.room)).sort((a, b) => +(s.devices[b.id].room === m.room) - +(s.devices[a.id].room === m.room));
    if (!free.length) return nothing;
    const where = (d: Device) => (s.devices[d.id].room === m.room ? "" : s.rooms.find((r) => r.id === s.devices[d.id].room)?.name ?? "");
    return html`<div class="add"><button class="chip" aria-label=${t("moment.lamp.add")} title=${t("moment.lamp.add")} aria-expanded=${this._add} @click=${() => (this._add = !this._add)}>${icon(this._add ? "close" : "plus", 16)}<span>${t("moment.lamp.add")}</span></button>${this._add ? html`<div class="chips pop">${free.map((d) => html`<button class="chip" @click=${() => this.put([d.id], this.track ? { track: this.track.id } : { fresh: true })}>${where(d) ? html`<small>${where(d)}</small>` : nothing}${nameOf(s, d)}</button>`)}</div>` : nothing}</div>`;
  }
  render() {
    const m = this.saved ? this.m : undefined, t = this.t;
    if (!m) return nothing;
    return html`<div class="ed cascade ${this._pic ? "" : "nopic"} ${this._making ? "choosing" : ""}">${this.head()}
      <div class="stage"><tars-moment-pic .inv=${this.store.inv} .s=${this.s} .moment=${m} .on=${this._on} .phase=${this._phase} .light=${this.light} .marked=${this._making ? this.some : this.lamps} .words=${(name: string, now: { on: boolean; level: number }) => `${name}, ${now.on ? `${Math.round(now.level)} %` : t("moment.goal.off")}`} @place=${(e: CustomEvent<Placing>) => this.place(e.detail)} @lamp=${(e: CustomEvent<Tapped>) => this.tapped(e.detail)}></tars-moment-pic>${this.placed ? nothing : html`<p class="note put">${icon("hand", 16)}<span>${t("moment.place")}</span></p>`}${this.times()}</div>
      ${this.panel()}
      <section class="when" aria-label=${t("moment.line")}>${this.bar()}<tars-moment-line .moment=${m} .on=${this._on} .phase=${this._phase} .light=${this.light} .t=${t} .lang=${this.s.language} .track=${this.track?.id ?? ""} .step=${this.step?.id ?? ""} .lamps=${this.some} .picking=${!!this._making} .names=${this.called} @group=${this.begin} @rename=${(e: CustomEvent<string>) => this.rename(e.detail)} @choose=${(e: CustomEvent<Choice>) => this.choose(e.detail)} @shift=${(e: CustomEvent<Shift>) => this.shift(e.detail)} @arrange=${(e: CustomEvent<Drop>) => this.dropped(e.detail)} @seek=${(e: CustomEvent<number>) => this.seek(e.detail)}></tars-moment-line>${this.track ? this.adding() : nothing}</section><p class="sr" role="status">${this._said}</p></div>`;
  }
  static styles = [style, motion, css`
    :host { display: block; container-type: inline-size; } .ed { display: grid; gap: 18px; }
    .top { display: grid; gap: 16px; } header { display: flex; align-items: center; justify-content: space-between; gap: 14px; } .who { display: flex; align-items: center; gap: 14px; flex: 1; min-width: 0; } .who > div { flex: 1; } .who .disc { width: 52px; height: 52px; transition: transform .5s var(--spring); } .who .disc:active { transform: scale(.9); } .undo { display: flex; gap: 8px; } .flip svg { scale: -1 1; }
    input { width: 100%; font: inherit; color: inherit; background: none; border: 0; border-radius: 12px; padding: 2px 8px; margin-left: -8px; text-overflow: ellipsis; } .nm { font-size: clamp(26px, 5cqw, 36px); font-weight: 420; letter-spacing: -.035em; line-height: 1.15; } .nm2 { font-size: 18px; font-weight: 500; letter-spacing: -.015em; min-height: 44px; } @media (hover: hover) { input:hover { background: rgba(255, 255, 255, .06); } }
    .more { display: grid; gap: 14px; justify-items: start; animation: come .4s var(--out); } .icons { display: flex; flex-wrap: wrap; gap: 8px; } .icons .round { width: 48px; height: 48px; } .icons [aria-checked="true"] { background: var(--text); color: var(--ink); } .rm { color: var(--red); }
    .stage { display: grid; gap: 12px; } tars-moment-pic { height: clamp(210px, 44cqw, 300px); border-radius: 26px; box-shadow: var(--edge); }
    .put { display: flex; align-items: center; gap: 8px; margin: -2px 0 0; } .times { display: flex; gap: 6px; overflow-x: auto; scrollbar-width: none; margin: 0 -20px; padding: 2px 20px; } .times::-webkit-scrollbar { display: none; } .times .chip { padding: 0 16px; } .times .ph { position: relative; padding: 0 12px; min-width: 46px; justify-content: center; } .ph[aria-checked="true"] { padding: 0 16px; } .dot { position: absolute; right: 7px; top: 7px; width: 7px; height: 7px; border-radius: 50%; background: var(--warm); } [aria-checked="true"] .dot { background: #b8651d; }
    .insp { display: grid; gap: 16px; align-content: start; } .ih { display: flex; align-items: center; gap: 10px; justify-content: space-between; } .ih h2 { flex: 1; font-size: 18px; font-weight: 500; letter-spacing: -.015em; } .ih .round { background: var(--row-hi); } .mini { padding: 3px; flex: none; } .mini button { min-width: 40px; min-height: 38px; }
    .goal { display: grid; gap: 14px; } .goal > .chip { justify-self: start; } .l2 { display: flex; justify-content: space-between; margin-bottom: 8px; } .l2 b { font-weight: 500; } .lv .note { margin-top: 8px; }
    .only { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 13.5px; line-height: 1.35; color: var(--warm); } .only span { flex: 1 1 150px; } .only button { min-height: 44px; margin: -10px 0; padding: 0 4px; text-decoration: underline; text-underline-offset: 3px; color: var(--text); }
    .sws { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px; } .swatch { width: 44px; height: 44px; border-radius: 50%; background: var(--c); color: #2a1c10; display: grid; place-items: center; box-shadow: inset 0 0 0 1px rgba(255, 255, 255, .2); transition: transform .5s var(--spring), box-shadow .24s; } .swatch:active { transform: scale(.9); transition-duration: .12s; } .swatch[aria-checked="true"], .own { box-shadow: 0 0 0 3px var(--card), 0 0 0 5px var(--text); } .any { color: var(--text); } .any:not(.own) { background: conic-gradient(from 90deg, #c8503c, #c9a13c, #57a35a, #4a94a8, #4f63b5, #a4559a, #c8503c); }
    .own { color: #1b1410; } tars-wheel { animation: come .4s var(--out); padding: 6px 0; } tars-wheel::part(w) { max-width: 240px; }
    .stays { display: flex; align-items: center; justify-content: space-between; gap: 16px; width: 100%; min-height: 56px; padding: 10px 14px 10px 16px; border-radius: 18px; background: var(--row); text-align: left; } .stays b { font-weight: 450; }
    .dials { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; } .dial .lab { margin-bottom: 4px; } .time { display: flex; align-items: center; justify-content: space-between; gap: 2px; } .time .round { background: var(--row-hi); } .time b { font-weight: 450; font-size: 14.5px; letter-spacing: -.02em; text-align: center; line-height: 1.15; white-space: nowrap; } @container (max-width: 340px) { .time b { font-size: 12.5px; white-space: normal; } }
    .acts { display: flex; flex-wrap: wrap; gap: 8px; } .insp .chip:not([aria-pressed="true"]) { background: var(--row-hi); } .chip small { font-size: 12.5px; opacity: .7; margin-right: -2px; }
    .when { display: grid; gap: 14px; } .bar { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 14px; } .go { min-width: 126px; } .live { display: flex; align-items: center; gap: 10px; min-height: 44px; } .fast { font-size: 14px; } .way { flex: 0 0 220px; margin-left: auto; } header .way { display: none; } .add { display: grid; gap: 10px; justify-items: start; } .pop { animation: come .4s var(--out); }
    /* the smallest phones: the buttons go below, so that the name can be read */
    @container (max-width: 330px) { header { flex-wrap: wrap; } .who { flex: 1 1 100%; } }
    @container (max-width: 560px) { .way { flex: 1 1 100%; order: -1; margin: 0; } .ed:not(.choosing) .stage { position: sticky; top: 58px; z-index: 3; margin: 0 -20px; padding: 0 20px 8px; background: var(--bg); } tars-moment-pic { height: 210px; } .when { order: 2; } .insp { order: 3; } }
    /* the name is a field of 44 px for a finger. Nothing moves, what it covers is only text */
    @media (pointer: coarse) { input.nm, input.nm2 { position: relative; } input.nm { padding-block: max(2px, calc(22px - .575em)); margin-block: min(0px, calc(.575em - 20px)); } }
    .up, .x, .gap, .eye, .bar .times, .bar .add { display: none; } .field { margin-left: 0; } .pen { flex: none; color: var(--dim); pointer-events: none; opacity: .7; } .nm2:focus + .pen { opacity: 0; } .join { display: grid; gap: 8px; animation: come .4s var(--out); } .join .lab, .making .lab { margin: 0 0 6px; } .making { animation: come .4s var(--out); }
    /* where the panel is below the list, it stays in sight while lamps are being chosen */
    .mk { display: grid; gap: 14px; } .short { display: none; } tars-moment-line { scroll-margin-top: 74px; }
    @container (max-width: 779px) { .mk { display: flex; gap: 8px; } .mk .btn { width: auto; flex: none; padding: 0 20px 0 14px; } .mk .field { flex: 1; min-width: 0; } .short { display: inline; } .long { display: none; } .making { gap: 12px; padding: 12px; } .choosing .stage { position: relative; top: 0; } .making { position: sticky; bottom: 12px; z-index: 4; box-shadow: var(--edge), 0 -12px 40px rgba(0, 0, 0, .5); } }
    @container (min-width: 780px) { .ed { grid-template-columns: minmax(0, 1fr) 340px; grid-template-rows: auto auto 1fr; column-gap: 20px; } .top { grid-column: 1 / -1; } .insp { grid-column: 2; grid-row: 2 / 4; align-self: start; } .stage, .when { grid-column: 1; } .stage { grid-row: 2; } .when { grid-row: 3; align-content: start; } .times { margin: 0; padding: 2px 0; } tars-moment-pic { height: 292px; }
      header .way { display: grid; } .bar .way { display: none; } .stage { position: relative; } .put { position: absolute; z-index: 1; top: 10px; left: 50%; translate: -50% 0; margin: 0; padding: 5px 11px; border-radius: 12px; background: rgba(20, 15, 12, .55); font-size: 12.5px; letter-spacing: -.01em; line-height: 1.2; white-space: nowrap; pointer-events: none; } .put svg { display: none; } }
    /* The workbench. One line at the top, one with the tools, and all the rest belongs to the lamps. Only their list scrolls. */
    @media ${WORK} {
      :host { height: 100%; overflow: hidden auto; } .up { display: inline-flex; } .x { display: grid; } header { gap: 10px; } .top { gap: 10px; } .who { gap: 10px; } .who .disc { width: 38px; height: 38px; } .nm { font-size: 18px; font-weight: 500; letter-spacing: -.02em; padding-block: 0; line-height: 1.2; } .who .note { font-size: 13px; line-height: 1.25; }
      @container (min-width: 700px) {
        .ed { height: 100%; grid-template-columns: minmax(0, 1fr) 312px; grid-template-rows: auto auto minmax(0, 1fr); gap: 10px 14px; } .top { position: relative; grid-column: 1 / -1; } .more { position: absolute; z-index: 6; top: calc(100% + 6px); left: 0; box-shadow: var(--edge), 0 24px 60px rgba(0, 0, 0, .55); }
        .stage { grid-column: 1; grid-row: 2; position: relative; } tars-moment-pic { height: clamp(150px, 27vh, 270px); border-radius: 18px; } .stage .times, .when > .add { display: none; } .nopic .stage { display: none; } .nopic .when { grid-row: 2 / 4; }
        .insp { grid-column: 2; grid-row: 2 / 4; align-self: start; max-height: 100%; overflow: hidden auto; scrollbar-width: thin; scrollbar-color: rgba(255, 255, 255, .22) transparent; border-radius: 18px; padding: 12px 14px 14px; gap: 14px; } .ih { min-height: 34px; margin-bottom: -4px; } .nm2, .ih h2 { font-size: 15.5px; min-height: 0; line-height: 34px; padding-block: 0; } .goal .seg { grid-auto-columns: auto; } .goal { gap: 12px; } .lv .note { margin-top: 6px; font-size: 12.5px; } .l2 { margin-bottom: 6px; font-size: 12.5px; }
        .when { grid-column: 1; grid-row: 3; gap: 8px; grid-template-rows: auto minmax(0, 1fr); align-content: stretch; min-height: 0; } header .way { display: grid; flex: 0 0 204px; margin: 0; } .bar .way { display: none; } .bar { flex-wrap: nowrap; gap: 8px; min-width: 0; } .bar > * { flex: none; } .go { min-width: 0; } .bar .times { display: flex; flex: 0 1 auto; min-width: 0; margin: -2px 0; padding: 2px 0; gap: 3px; } .gap { display: block; flex: 1; margin-left: -8px; } .eye { display: grid; } .bar .add { display: block; position: relative; } .bar .add > .chip span { display: none; } .bar .add > .chip { padding: 0 8px; min-width: 34px; justify-content: center; } .pop { position: absolute; z-index: 6; right: 0; top: calc(100% + 6px); width: min(440px, 60cqw); max-height: 46vh; overflow: auto; padding: 12px; border-radius: 18px; background: var(--card); box-shadow: var(--edge), 0 24px 60px rgba(0, 0, 0, .55); } .pop .chip { background: var(--row-hi); }
        .fast { font-size: 12.5px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; flex: 0 1 auto !important; }
      }
      /* the names are drawn low here. A finger still finds them on 44 px */
      @media (pointer: coarse) { input.nm { padding-block: calc(22px - .6em); margin-block: calc(.6em - 22px); } input.nm2 { padding-block: 5px; margin-block: -5px; } }
      /* a mouse is exact: everything smaller */
      @media (pointer: fine) {
        /* drawn small and close to each other: reaching out to 44 px would put one over the next */
        .chip, .round, .btn.small { --reach: -2px; } .seg button, button.disc { --reach: 0px; } .times .chip { --reach: -2px -1.5px; }
        .chip { min-height: 34px; padding: 0 13px; font-size: 13px; gap: 7px; } .round, .ih .round, .time .round { width: 34px; height: 34px; } .round svg { width: 19px; height: 19px; } .btn.small { min-height: 34px; padding: 0 15px 0 11px; font-size: 13px; } .seg { padding: 3px; } .seg button { min-height: 30px; font-size: 12.5px; padding: 2px 6px; } .mini button { min-width: 32px; min-height: 28px; } .times .chip { padding: 0 12px; } .times .ph { min-width: 31px; padding: 0 5px; } .goal > .chip { padding: 0 11px; font-size: 12.5px; } .ph[aria-checked="true"] { padding: 0 12px; } .dot { right: 4px; top: 4px; width: 6px; height: 6px; } .live { min-height: 34px; font-size: 13px; gap: 8px; } .live .sw { scale: .82; margin: 0 -4px; }
        .swatch { width: 32px; height: 32px; } .sws { justify-content: flex-start; gap: 11px; } .insp { --slide: 32px; } .dial .lab { font-size: 12.5px; margin-bottom: 2px; } .time b { font-size: 12.5px; } .acts { gap: 6px; } .acts .chip { padding: 0 12px 0 10px; } .field { min-height: 38px; border-radius: 12px; font-size: 12.5px; padding: 0 12px; } .insp .btn { min-height: 40px; font-size: 12.5px; } .icons .round { width: 40px; height: 40px; } .only { font-size: 12.5px; } .only button { min-height: 30px; margin: -4px 0; }
      }
    }
    /* tall windows: the picture as high as what is chosen beside it, and time over the whole width */
    @media (min-width: 900px) and (min-height: 940px) { @container (min-width: 960px) { .ed:not(.nopic) { grid-template-columns: minmax(0, 1fr) 330px; } .ed:not(.nopic) .insp { grid-row: 2; align-self: stretch; min-height: 340px; max-height: 480px; } .ed:not(.nopic) .stage { min-height: 0; } .ed:not(.nopic) tars-moment-pic { height: 100%; min-height: 260px; } .ed:not(.nopic) .when { grid-column: 1 / -1; } } }
  `];
}
if (!customElements.get("tars-moment")) customElements.define("tars-moment", TarsMoment);
