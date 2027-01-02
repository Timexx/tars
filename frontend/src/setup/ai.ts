// <tars-ai>: setting up with an AI, see docs/ai.md. What it sees, the way in or the text to copy, and then what it suggests:
// one block for each part, and nothing happens before a person says yes. `next` tells that they did.
import { LitElement, css, html, nothing } from "lit";
import { keyed } from "lit/directives/keyed.js";
import { DAY_START, PHASES, clock, countsAsLamp, nameOf, type DayPlan, type Device, type Moment, type Phase, type Room, type RoomMode, type Settings } from "../core/model";
import { Follow } from "../core/follow";
import { PHASE_COLOR, xOf } from "../core/ribbon";
import { PARTS, leads, moves, review, shows, type FeatureChange, type OptionChange, type Part, type Proposal, type Review, type SceneChange } from "../core/review";
import type { Changed, Detail } from "../core/review-finer";
import { asMoment, endOf } from "../core/room-mode";
import type { Store } from "../core/store";
import { listed, say, type Key, type Say } from "../core/texts";
import { modeIcon } from "../home/room-mode";
import "../moments/pic";
import { copyText } from "../ui/copy";
import { tone } from "../ui/curve";
import { icon, roomIcon, type IconName } from "../ui/icons";
import { Glide, haptic } from "../ui/motion";
import { style } from "../ui/style";
import { wayStyle } from "../ui/way";

/** What only Home Assistant can do. The preview plays it. */
export interface AiActions {
  /** where an AI reaches TARS */
  address: string;
  /** what a person gives to their AI. Empty: it could not be fetched */
  text(copy: boolean): Promise<string>;
  open(): Promise<boolean>;
  close(): Promise<boolean>;
  /** whether an AI may also see and set people, guests and cameras */
  allow(whole: boolean): Promise<boolean>;
  paste(text: string): Promise<{ ok: boolean; readable: boolean; problems: string[] }>;
  /** `seal`: the result the person saw when they said yes */
  accept(proposal: string, parts: Part[], seal: string, label: string): Promise<"ok" | "changed" | "failed">;
  decline(proposal: string): Promise<boolean>;
}

const ICONS: Record<string, IconName> = { motion: "motion", evening: "evening", follow: "day", wake: "waking", timer: "clock", climate: "air", simulation: "home", guard: "guard", choreo: "moment", guests: "group", sound: "bell", camera: "camera" };

export class TarsAi extends LitElement {
  static properties = { store: { attribute: false }, ai: { attribute: false }, inSettings: { type: Boolean }, sheet: { type: Boolean }, _way: { state: true }, _text: { state: true }, _busy: { state: true }, _told: { state: true }, _copied: { state: true }, _wrong: { state: true }, _off: { state: true }, _done: { state: true } };
  store!: Store;
  ai!: AiActions;
  inSettings = false;
  /** it lies over the home page, which has given it a title already */
  sheet = false;
  private _way: "" | "open" | "copy" = "";
  private _text = { open: "", copy: "" };
  private _busy: "" | "open" | "close" | "allow" | "yes" | "no" | "check" = "";
  private _told?: { key: Key; calm: boolean };
  /** what was copied last, and "!" when the browser did not allow it */
  private _copied = "";
  /** what does not fit in a pasted answer, for the AI. Empty list: it could not be read at all */
  private _wrong?: string[];
  private _off = new Set<Part>();
  private _done = false;
  private shown?: Proposal;
  /** what the whole proposal changes */
  private changes?: Review;
  /** the settings that are being drawn: names are those of this result */
  private drawn?: Settings;
  /** what the last choice changed along with it. It stays while the card closes */
  private along: unknown;
  private glide = new Glide(this);
  private timer = 0;
  protected follow = new Follow(this, () => this.store, () => this.requestUpdate());
  private get t(): Say { return say(this.store.s.language); }

  disconnectedCallback() { super.disconnectedCallback(); clearTimeout(this.timer); }
  willUpdate() {
    // taken back, here or in the message at the bottom: this page must not go on saying that it was accepted
    if (this._done && this.store.undone === this.t("review.done")) { this._done = false; this._way = ""; this._told = { key: "review.undone", calm: true }; }
    // what is being answered stays in sight until the answer has arrived
    if (this._busy !== "yes" && this._busy !== "no") {
      const next = this.store.proposal;
      if (next?.id !== this.shown?.id) { if (next && this.shown) this._told = { key: "review.newer", calm: true }; else if (next) this._told = undefined; this._off = new Set(); this.along = undefined; if (next) { this._done = false; this._wrong = undefined; } }
      this.shown = next;
    }
    const s = this.shown?.settings;
    this.changes = s ? review(this.store.inv, this.store.s, s, this.shown!.scenes) : undefined;
    this.glide.expect([...this._off]); // a block that goes on or off may get another height
    const way = this.view; if ((way === "open" || way === "copy") && !this._text[way]) void this.fetch(way);
  }
  private get view(): "done" | "review" | "copy" | "open" | "ask" {
    if (this._done) return "done";
    if (this.shown) return "review";
    if (this._way === "copy") return "copy";
    return this.store.ai.entrance === "open" && (this._way === "open" || this.store.ai.ours) ? "open" : "ask";
  }
  private fetching = "";
  private async fetch(way: "open" | "copy") {
    if (this.fetching === way) return;
    this.fetching = way;
    const text = await this.ai.text(way === "copy").catch(() => "");
    this.fetching = "";
    if (text) this._text = { ...this._text, [way]: text }; else this._told = { key: "ai.notext", calm: false };
  }
  private async copy(what: string, text: string) {
    this._copied = (await copyText(text, this.renderRoot as ShadowRoot)) ? what : `${what}!`;
    haptic(this, this._copied === what ? "success" : "failure");
    clearTimeout(this.timer); this.timer = window.setTimeout(() => (this._copied = ""), 2600);
  }
  private async does(busy: typeof this._busy, work: () => Promise<boolean>, failed: Key) {
    this._busy = busy; this._told = undefined;
    const ok = await work().catch(() => false);
    this._busy = ""; if (!ok) this._told = { key: failed, calm: false };
    return ok;
  }

  // ------------------------------------------------------------------ before there is a proposal

  private head(title: string, lead?: string) { return this.sheet ? (lead ? html`<p class="note">${lead}</p>` : nothing) : html`<header><h1 class="h">${title}</h1>${lead ? html`<p class="lead">${lead}</p>` : nothing}</header>`; }
  private told() { return this._told ? html`<p class="hint ${this._told.calm ? "calm" : ""}" role="status">${icon(this._told.calm ? "check" : "alert")}<span>${this.t(this._told.key)}</span></p>` : nothing; }
  /** Always in sight before something is opened or copied. */
  private sees() {
    const t = this.t, list = (title: Key, ok: boolean, ...lines: Key[]) => html`<div class="card sees"><span class="lab">${t(title)}</span><ul>${lines.map((l) => html`<li class=${ok ? "ok" : "no"}>${icon(ok ? "check" : "close", 16)}<span>${t(l)}</span></li>`)}</ul></div>`;
    const whole = !!this.store.ai.whole, flip = () => { void this.does("allow", () => this.ai.allow(!whole), "ai.whole.failed").then((ok) => { if (ok) { this._text = { open: "", copy: "" }; haptic(this, "selection"); this.requestUpdate(); } }); };
    return html`<aside>${list("ai.sees", true, "ai.sees.1", "ai.sees.2", "ai.sees.3", ...(whole ? ["ai.sees.4"] as const : []))}${list("ai.never", false, "ai.never.1", whole ? "ai.never.2.whole" : "ai.never.2", "ai.never.3", "ai.never.4")}
      <button class="r whole ${whole ? "on" : ""}" role="switch" aria-checked=${whole} ?disabled=${this._busy === "allow"} @click=${flip}><span class="disc ${whole ? "on" : ""}">${icon("group")}</span><span class="t"><b>${t("ai.whole")}</b><small>${t("ai.whole.sub")}</small></span><span class="sw"></span></button><p class="hint calm only">${icon("guard")}<span>${t("ai.only")}</span></p></aside>`;
  }
  private copyBtn(what: string, text: string, main = false) {
    const t = this.t, mine = this._copied.replace("!", "") === what, bad = this._copied === `${what}!`;
    return html`<button class="btn ${main ? "pri" : ""}" ?disabled=${!text} @click=${() => this.copy(what, text)}>${icon(mine && !bad ? "check" : "copy", 18)}<span aria-live="polite">${t(mine ? (bad ? "ai.nocopy" : "ai.copied") : "ai.copy")}</span></button>`;
  }
  private field(text: string) { return text ? html`<textarea class="field code" readonly rows="6" aria-label=${this.t("ai.text")} .value=${text} @focus=${(e: Event) => (e.target as HTMLTextAreaElement).select()}></textarea>` : html`<div class="field code soon" role="status"><i class="spin"></i></div>`; }

  private ask() {
    const t = this.t, there = this.store.ai.entrance, busy = this._busy === "open";
    const open = async () => { if (there === "open") { this._way = "open"; return; } if (await this.does("open", () => this.ai.open(), "ai.noentrance")) this._way = "open"; };
    return html`${this.head(t(there === "unavailable" ? "ai.title.copy" : "ai.title"), t(there === "unavailable" ? "ai.lead.copy" : there === "open" ? "ai.lead.there" : "ai.lead"))}${this.told()}
      ${this.sees()}
      <div class="stack acts">${there === "unavailable" ? nothing : html`<button class="btn pri" ?disabled=${busy} @click=${open}>${busy ? html`<i class="spin"></i>${t("ai.enabling")}` : t(there === "open" ? "ai.use" : "ai.enable")}</button>`}
        <button class="btn ${there === "unavailable" ? "pri" : ""}" ?disabled=${busy} @click=${() => { this._told = undefined; this._way = "copy"; }}>${t(there === "unavailable" ? "ai.copystart" : "ai.copyway")}</button></div>`;
  }
  private opened() {
    const t = this.t, https = this.ai.address.startsWith("https:");
    return html`${this.head(t("ai.title.on"), t("ai.on.lead"))}${this.told()}
      <div class="way"><div class="steps">
        <section><h2><i>1</i>${t("ai.address")}</h2><p class="note">${t("ai.address.sub")}</p><code class="field code">${this.ai.address}</code>${this.copyBtn("address", this.ai.address)}</section>
        <section><h2><i>2</i>${t("ai.trust")}</h2><p class="note">${t(https ? "ai.trust.sub" : "ai.cloud")}</p></section>
        <section><h2><i>3</i>${t("ai.step1")}</h2>${this.field(this._text.open)}${this.copyBtn("open", this._text.open, true)}</section>
        <p class="wait" role="status"><i></i><span>${t("ai.wait")}</span></p>
      </div><div class="side">${this.sees()}${this.gate()}<button class="btn" @click=${() => { this._told = undefined; this._way = "copy"; }}>${t("ai.copyway")}</button></div></div>`;
  }
  /** The entrance TARS has opened can be closed here again. Any other is not its business. */
  private gate() {
    const t = this.t, { entrance, ours } = this.store.ai;
    if (entrance !== "open") return nothing;
    return ours ? html`<div class="r gate on"><span class="disc">${icon("ai")}</span><span class="t"><b>${t("ai.gate")}</b><small>${t("ai.gate.sub")}</small></span><button class="btn small" ?disabled=${this._busy === "close"} @click=${async () => { if (await this.does("close", () => this.ai.close(), "ai.noclose")) { this._way = ""; this._told = { key: "ai.closed", calm: true }; } }}>${t("ai.gate.close")}</button></div>`
      : html`<p class="note">${t("ai.gate.theirs")}</p>`;
  }
  private byHand() {
    const t = this.t, wrong = this._wrong, answer = () => this.renderRoot.querySelector<HTMLTextAreaElement>("#answer")!;
    const check = async () => {
      const text = answer().value.trim(); if (!text || this._busy) return;
      this._busy = "check"; this._told = undefined; this._wrong = undefined;
      const r = await this.ai.paste(text).catch(() => undefined);
      this._busy = "";
      if (!r) this._told = { key: "review.failed", calm: false }; else if (!r.ok) { this._wrong = r.readable ? r.problems : []; this.updateComplete.then(() => this.renderRoot.querySelector(".wrong")?.scrollIntoView({ block: "nearest", behavior: "smooth" })); }
    };
    return html`${this.head(t("ai.title.copy"), t("ai.lead.copy"))}${this.told()}
      <div class="way"><div class="steps">
        <section><h2><i>1</i>${t("ai.step1")}</h2>${this.field(this._text.copy)}${this.copyBtn("copy", this._text.copy, wrong === undefined)}</section>
        <section><h2><i>2</i>${t("ai.step2")}</h2><p class="note">${t("ai.step2.sub")}</p><textarea id="answer" class="field code" rows="5" spellcheck="false" aria-label=${t("ai.step2")} placeholder=${t("ai.paste")} @paste=${() => window.setTimeout(check, 60)}></textarea>
          ${wrong ? html`<div class="hint wrong" role="alert">${icon("alert")}<div><p>${t(wrong.length ? "ai.wrong" : "ai.bad")}</p>${wrong.length ? this.copyBtn("wrong", `${t("ai.wrong.intro")}\n\n${wrong.map((x) => `- ${x}`).join("\n")}`) : nothing}</div></div>` : nothing}
          <button class="btn" ?disabled=${this._busy === "check"} @click=${check}>${this._busy === "check" ? html`<i class="spin"></i>` : nothing}${t("ai.check")}</button></section>
      </div><div class="side">${this.sees()}${this.store.ai.entrance === "unavailable" ? nothing : html`<button class="btn" @click=${() => { this._told = undefined; this._way = ""; }}>${t("ai.directly")}</button>`}</div></div>`;
  }

  // ------------------------------------------------------------------ the proposal

  /** A device by its name: the one it gets, the one it has, or none if it is missing right now. */
  private named(id: string) {
    const d = this.store.inv.devices.find((x) => x.id === id), after = this.drawn;
    return d ? nameOf(after ?? this.store.s, d) : (after?.devices[id]?.name ?? this.store.s.devices[id]?.name ?? this.t("review.missing"));
  }
  /** Two lamps can have the same name. In a list without rooms it then says which one is meant. */
  private exact(id: string) {
    const name = this.named(id), twin = this.store.inv.devices.some((d) => d.id !== id && this.named(d.id) === name), room = twin && (this.room(this.drawn?.devices[id]?.room) ?? this.room(this.store.s.devices[id]?.room));
    return room ? this.t("review.in", name, room) : name;
  }
  private room(id?: string) { return (this.drawn?.rooms.find((r) => r.id === id) ?? this.store.s.rooms.find((r) => r.id === id))?.name; }
  private pic(id: string, size = 16) {
    const d = this.store.inv.devices.find((x) => x.id === id) as Device | undefined, lamp = !!d && countsAsLamp(d, this.drawn?.devices[id]);
    return icon(!d ? "bulb" : d.kind === "light" && d.can === "gradient" ? "strip" : d.kind === "plug" && lamp ? "bulb" : (d.kind as IconName), size);
  }
  private chip(id: string, sub = "", how: "" | "in" | "out" = "") { return html`<span class="dev ${how}">${this.pic(id)}<span>${this.named(id)}${sub ? html`<small>${sub}</small>` : nothing}</span></span>`; }
  private line(title: string, body: unknown, how = "") { return html`<div class="line ${how}"><h3>${title}</h3><div class="devs">${body}</div></div>`; }

  private rooms({ rooms: r }: Review) {
    const t = this.t, floor = (id?: string) => this.store.s.floors.find((f) => f.id === id)?.name ?? "";
    const card = (room: Room, tag: Key | "", body: unknown, sub = "", how = "", groups?: { name: string; devices: string[] }[]) => html`<div class="room ${how}"><h3>${roomIcon(room.icon, 18)}<b>${room.name}</b>${tag ? html`<span class="pill ${how === "gone" ? "amber" : "warm"}">${t(tag)}</span>` : nothing}</h3>${body}${groups ? html`<p class="note">${groups.length ? groups.map((g) => html`<span class="grp"><b>${g.name}</b> ${g.devices.map((d) => this.named(d)).join(", ")}</span>`) : t("review.groups.none")}</p>` : nothing}${sub ? html`<p class="note">${sub}</p>` : nothing}</div>`;
    return html`${r.changed.length + r.gone.length ? html`<div class="cards">${r.changed.map((c) => card(c.room, c.fresh ? "review.new" : c.was ? "review.renamed" : c.kind ? "review.sign" : c.groups ? "review.changed" : "", c.came.length ? html`<div class="devs">${c.came.map((d) => this.chip(d.id, d.from ? t("review.from", this.room(d.from) ?? "") : t("review.loose"), "in"))}</div>` : nothing, [c.was ? t("review.was", c.was) : "", c.floor ? floor(c.floor) : "", c.stay ? t(c.stay === 1 ? "review.stay.1" : "review.stay", c.stay) : ""].filter(Boolean).join(" · "), "", c.groups))}
        ${r.gone.map((x) => card(x, "review.gone", nothing, "", "gone"))}</div>` : nothing}
      ${r.guests.length ? html`<p class="hint">${icon("group")}<span>${t("review.guests", listed(r.guests.map((d) => this.exact(d)), this.store.s.language))}</span></p>` : nothing}
      ${r.homeless.length ? this.line(t("review.homeless"), r.homeless.map((d) => this.chip(d.id, d.from ? t("review.from", this.room(d.from) ?? "") : "", "out"))) : nothing}
      ${r.names.length ? this.line(t("review.names"), r.names.map((n) => { const d = this.store.inv.devices.find((x) => x.id === n.id); return html`<span class="dev in">${this.pic(n.id)}<span>${n.is ?? d?.name ?? ""}<small>${t("review.was", n.was ?? d?.name ?? "")}</small></span></span>`; })) : nothing}
      ${([["lamps", ""], ["sockets", ""], ["hidden", "out"], ["shown", "in"], ["places", ""]] as const).map(([k, how]) => (r[k].length ? this.line(t(`review.${k}`), r[k].map((d) => this.chip(d, "", how))) : nothing))}
      ${r.order ? html`<p class="note">${t("review.order")}</p>` : nothing}`;
  }
  /** One day as a band of its light, from three in the morning on. */
  private band(plan: DayPlan, skip: Phase[], label: string, on = false) {
    const real = PHASES.filter((p) => !skip.includes(p)), ends = [DAY_START, ...real.map((p) => plan[p]), DAY_START + 1440], colours = [PHASE_COLOR.night, ...real.map((p) => PHASE_COLOR[p])];
    return html`<div class="band ${on ? "is" : ""}" aria-hidden="true"><small>${label}</small><span>${colours.map((c, i) => html`<i style="flex:${Math.max(0, xOf(ends[i + 1]) - xOf(ends[i])).toFixed(4)};background:${c}"></i>`)}</span></div>`;
  }
  private day({ day: d }: Review) {
    const t = this.t, a = this.store.s.house, b = this.drawn!.house, lang = this.store.s.language;
    const weekday = (n: number) => new Intl.DateTimeFormat(lang, { weekday: "short", timeZone: "UTC" }).format(Date.UTC(2024, 0, 1 + n)), days = (l: number[]) => (l.length ? [...l].sort((x, y) => x - y).map(weekday).join(", ") : t("review.none"));
    const turn = (was: unknown, is: unknown) => html`<span class="turn"><s>${was}</s>${icon("chevron", 14)}<b class="num">${is}</b></span>`;
    return html`${d.plans.map((p) => { const k = p.kind === "free" ? "free" : "work"; return html`<div class="plan"><h3>${t(p.kind === "all" ? "review.alldays" : `house.${k}`)}</h3>${this.band(a.plan[k], a.skip[k], t("review.before"))}${this.band(b.plan[k], b.skip[k], t("review.after"), true)}
        <div class="devs">${p.times.map((x) => html`<span class="dev time"><i class="dot" style="background:${PHASE_COLOR[x.phase]}"></i><span>${t(`phase.${x.phase}`)}</span>${turn(x.was === undefined ? t("review.none") : clock(x.was), x.is === undefined ? t("review.none") : clock(x.is))}</span>`)}</div></div>`; })}
      ${d.days ? this.line(t("house.freedays"), html`<span class="dev time">${turn(days(d.days.was), days(d.days.is))}</span>`) : nothing}
      ${d.quiet ? this.line(t("review.quiet"), html`<span class="dev time">${turn(t("review.span", clock(d.quiet.was.from), clock(d.quiet.was.to)), t("review.span", clock(d.quiet.is.from), clock(d.quiet.is.to)))}</span>`) : nothing}
      ${d.modes.length ? html`<div class="rows">${d.modes.map((m) => html`<div class="r"><span class="t"><b>${t(`mode.${m.mode}`)}</b><small>${t(m.on ? "review.mode.on" : "review.mode.off")}</small></span>${icon(m.on ? "check" : "close", 18)}</div>`)}</div>` : nothing}
      ${this.fine(d.finer)}`;
  }
  private person(id: string) { return this.store.inv.people.find((p) => p.id === id)?.name ?? this.t("review.somebody"); }
  /** What a finer setting says, in words. Missing is what everybody has. */
  private worth(d: Detail, v: unknown): unknown {
    const t = this.t, n = v as number, list = (names: string[], none: Key) => (names.length ? names.join(", ") : t(none));
    if (d.unit === "where") return v === undefined ? t("review.never") : list((v as string[]).map((x) => this.room(x) ?? t("review.missing")), "cameras.everywhere");
    if (d.unit === "flag") return t(v ? "review.yes" : "review.no");
    if (d.unit === "rooms") return list(((v ?? []) as string[]).map((x) => this.room(x) ?? t("review.missing")), "review.none");
    if (d.unit === "devices") return list(((v ?? []) as string[]).map((x) => this.exact(x)), "review.none");
    if (d.unit === "people") return list(((v ?? []) as string[]).map((x) => this.person(x)), "review.none");
    if (d.unit === "levels") return list(((v ?? []) as string[]).map((x) => t(`level.${x}` as Key)), "review.none");
    if (v === undefined || v === "") return t(d.unit === "text" || d.unit === "room" ? "review.none" : "review.usual");
    switch (d.unit) {
      case "seconds": return n % 60 ? t("fine.seconds", n) : t("ask.minutes", n / 60);
      case "minutes": return t("ask.minutes", n);
      case "percent": return `${n} %`;
      case "lux": return t("apart.lx", n);
      case "clock": return v === "light" ? t("review.light") : clock(n);
      case "kelvin": return html`<i class="dot" style="background:${tone(n)}"></i>${t(`warmth.${([2100, 2400, 2900, 3600, 4500].findIndex((k) => n <= k) + 1 || 6) as 1 | 2 | 3 | 4 | 5 | 6}`)} <small>${n} K</small>`;
      case "months": return n === 0 ? t("review.forever") : n === 1 ? t("fine.month") : t("fine.months", n);
      case "room": return this.room(v as string) ?? t("review.missing");
      case "hold": return t(`house.hold.${v}` as Key);
      case "power": return t(`house.power.${v}` as Key);
      case "picture": return t(`look.${v}` as Key);
      case "language": return v === "de" ? "Deutsch" : "English";
      default: return String(v);
    }
  }
  private about(d: Detail) {
    const a = d.about; if (!a) return "";
    return a.of === "room" ? (this.room(a.id) ?? this.t("review.missing")) : a.of === "device" ? this.exact(a.id) : a.of === "person" ? this.person(a.id) : this.t((a.of === "phase" ? `phase.${a.id}` : `fine.evening.${a.id}`) as Key);
  }
  /** One finer setting: what it was, struck through, and what it will be. */
  private row(d: Detail) {
    const about = this.about(d), label = this.t(`fine.${d.key}` as Key);
    return html`<li data-k=${`${d.key}/${d.about?.id ?? ""}`}><span>${about ? this.t("review.about", about, label) : label}</span>${JSON.stringify(d.was) === JSON.stringify(d.is) ? html`<span class="num">${this.worth(d, d.is)}</span>` : html`<span class="turn"><s>${this.worth(d, d.was)}</s>${icon("chevron", 14)}<b class="num">${this.worth(d, d.is)}</b></span>`}</li>`;
  }
  private fine(list: Detail[]) { return list.length ? html`<ul class="fine">${list.map((d) => this.row(d))}</ul>` : nothing; }
  private state(on?: boolean) { return html`<span class="pill ${on === undefined ? "" : on ? "warm" : "amber"}">${this.t(on === undefined ? "review.changed" : on ? "review.on" : "review.off")}</span>`; }
  private option(o: OptionChange) {
    const t = this.t, label = t(`opt.${o.feature}.${o.option}` as Key), name = (id: string) => (o.kind === "rooms" ? (this.room(id) ?? t("review.missing")) : this.exact(id));
    const value = (v: unknown) => (o.kind === "room" ? (this.room(v as string) ?? t("review.noroom")) : o.kind === "minutes" ? t("ask.minutes", v as number) : o.kind === "percent" ? `${v} %` : o.kind === "flag" ? t(v ? "review.yes" : "review.no") : t(`opt.when.${v}` as Key));
    if (o.order && !o.stay.length) return html`<li><span>${label}</span><span>${t("review.reordered")}</span></li>`;
    if (o.kind === "rooms" || o.kind === "devices") return html`<li><span>${label}</span><span class="list">${o.added.map((x) => html`<b>+ ${name(x)}</b>`)}${o.stay.map((x) => html`<span>${name(x)}</span>`)}${o.gone.map((x) => html`<s>${name(x)}</s>`)}</span></li>`;
    if (o.was === o.is) return html`<li><span>${label}</span><span class="num">${value(o.is)}</span></li>`;
    return html`<li><span>${label}</span><span class="turn"><s>${value(o.was)}</s>${icon("chevron", 14)}<b class="num">${value(o.is)}</b></span></li>`;
  }
  private features({ features: list }: Review) {
    const t = this.t, row = (f: FeatureChange) => html`<div class="feat ${f.on === false ? "off" : ""}"><div class="fh"><span class="disc ${f.on === false ? "" : "on"}">${icon(ICONS[f.feature])}</span><span class="t"><b>${t(`feature.${f.feature}`)}</b><small>${t(`feature.${f.feature}.sub`)}</small></span>${this.state(f.on)}</div>${f.options.length + f.finer.length ? html`<ul>${f.options.map((o) => this.option(o))}${f.finer.map((d) => this.row(d))}</ul>` : nothing}</div>`;
    return html`<div class="feats">${list.map(row)}</div>`;
  }
  /** Light moments and room modes: as they will be, with their light. */
  private moments({ moments: { moments, modes } }: Review) {
    const t = this.t, lang = this.store.s.language, s = this.drawn!;
    const card = <T extends Moment | RoomMode>(c: Changed<T>, pic: (x: T) => Moment, sign: unknown, facts: (x: T) => string[]) => {
      const x = (c.is ?? c.was)!, tag: Key = !c.was ? "review.new" : !c.is ? "review.gone" : "review.changed", what = [...new Set(c.what.map((k) => t(`review.what.${k}` as Key)))];
      return html`<div class="room show ${c.is ? "" : "gone"}">${c.is ? html`<tars-moment-pic small .inv=${this.store.inv} .s=${s} .moment=${pic(x)}></tars-moment-pic>` : nothing}<h3>${sign}<b>${x.name}</b><span class="pill ${c.is ? "warm" : "amber"}">${t(tag)}</span></h3>
        ${what.length ? html`<p class="diff">${t("review.different", listed(what, lang))}</p>` : nothing}<p class="note">${[this.room(x.room) ?? t("review.missing"), ...(c.was && c.is && c.was.name !== x.name ? [t("review.was", c.was.name)] : []), ...(c.is ? facts(x) : [])].join(" · ")}</p></div>`;
    };
    const many = (n: number) => t(n === 1 ? "review.lamps.1" : "review.lamps.n", n);
    const long = (m: Moment) => { const sec = Math.round(Math.max(0, ...m.on.map((x) => x.at + x.len)) / 1000); return sec < 120 ? t("review.takes.s", sec) : t("review.takes.min", Math.round(sec / 60)); };
    return html`<div class="cards">${moments.map((c) => card(c, (m) => m, icon("moment", 18), (m) => [t(`moment.plays.${m.plays}`), many(m.tracks.flatMap((x) => x.lamps).length), long(m)]))}
      ${modes.map((c) => card(c, asMoment, modeIcon(c.is ?? c.was!, 18), (m) => [many(Object.keys(m.light).length), endOf(m, t), t(m.motion === "use" ? "rmode.comes" : "rmode.still")]))}</div>`;
  }
  private page({ page: p }: Review) {
    const t = this.t, lang = this.store.s.language;
    const card = (c: SceneChange) => html`<div class="room"><h3>${roomIcon(this.drawn!.rooms.find((r) => r.id === c.room)?.icon ?? "", 18)}<b>${this.room(c.room) ?? c.name}</b></h3>
      ${c.new.length + c.gone.length + c.light.length + c.names.length ? html`<div class="devs">${c.new.map((x) => this.scene(x, t("review.new"), "in"))}${c.names.map((x) => this.scene(x.is, t("review.was", x.was), "in"))}${c.light.map((x) => this.scene(x, t("review.scene.light"), "in"))}${c.gone.map((x) => this.scene(x, t("review.gone"), "out"))}</div>` : nothing}
      ${c.top ? html`<p class="note">${t("review.scene.top", c.top.length ? listed(c.top, lang) : t("review.none"))}</p>` : nothing}${c.more?.length ? html`<p class="note">${t("review.scene.more", listed(c.more, lang))}</p>` : nothing}</div>`;
    return html`${this.fine(p.finer)}${p.scenes.length ? html`<div class="cards">${p.scenes.map(card)}</div>` : nothing}`;
  }
  private scene(name: string, sub: string, how: string) { return html`<span class="dev ${how}">${icon("palette", 16)}<span>${name}<small>${sub}</small></span></span>`; }
  /** One part of a review, with the names of the result it belongs to. */
  private draw(part: Part, r: Review, after: Settings) { this.drawn = after; return part === "rooms" ? this.rooms(r) : part === "day" ? this.day(r) : part === "moments" ? this.moments(r) : part === "page" ? this.page(r) : this.features(r); }
  /** The parts that are off and without which this one brings nothing. */
  private needs(p: Proposal, on: Part[], part: Part): Part[] {
    const off = p.parts.filter((x) => !on.includes(x)), one = off.find((x) => { const r = leads(p, [...on, x]); return r && shows(review(this.store.inv, this.store.s, r.settings, r.scenes), part); });
    return one ? [one] : off;
  }
  /** What is shown is always the difference between the settings now and exactly what this choice of switches leads to. */
  private look() {
    const t = this.t, p = this.shown!, all = this.changes, busy = this._busy === "yes" || this._busy === "no", title = (part: Part) => t(`review.part.${part}`);
    const calm = !!all && !all.unseen.length && !moves(all), empty = !all || !p.parts.length || calm;
    const no = html`<button class="btn" ?disabled=${busy} @click=${async () => { if (await this.does("no", () => this.ai.decline(p.id), "review.failed")) this._told = { key: "review.declined", calm: true }; }}>${t(empty ? "review.away" : "review.decline")}</button>`;
    const say = p.say ? html`<blockquote class="said"><span class="disc on">${icon("ai")}</span><p>${t("review.said", p.say)}</p></blockquote>` : nothing;
    if (empty) return html`${this.head(t("review.title"))}${say}${this.told()}<p class="hint ${all ? "calm" : ""}">${icon(all ? "check" : "alert")}<span>${t(all ? "review.nothing" : "review.old")}</span></p><div class="stack acts">${no}</div>`;
    const on = p.parts.filter((x) => !this._off.has(x)), result = leads(p, on), r = result && (on.length === p.parts.length ? all : review(this.store.inv, this.store.s, result.settings, result.scenes)), strange = !!r?.unseen.length;
    const flip = (part: Part) => { const next = new Set(this._off); if (!next.delete(part)) next.add(part); this._off = next; haptic(this, "selection"); };
    const body = (part: Part, takes: boolean) => {
      if (takes && r && shows(r, part)) return this.draw(part, r, result!.settings);
      if (!shows(all, part)) return html`<p class="note">${t("review.small")}</p>`;
      return takes ? html`<p class="note">${t("review.with", listed(this.needs(p, on, part).map(title), this.store.s.language))}</p>` : this.draw(part, all, p.settings!);
    };
    const block = (part: Part, name: IconName) => { if (!p.parts.includes(part)) return nothing; const takes = on.includes(part); return html`<section class="card block ${takes ? "" : "out"}" data-k=${part}>
      <button class="bh" role="switch" aria-checked=${takes} ?disabled=${busy} aria-label=${t("review.take", title(part))} @click=${() => flip(part)}><span class="disc ${takes ? "on" : ""}">${icon(name)}</span><h2>${title(part)}<small>${t(takes ? "review.takes" : "review.leaves")}</small></h2><span class="sw"></span></button>
      <div class="body" ?inert=${!takes}>${body(part, takes)}</div></section>`; };
    // what this choice changes where nobody has a switch for it
    const more = r ? PARTS.filter((x) => !on.includes(x) && shows(r, x)) : [];
    if (more.length) this.along = more.map((x) => this.draw(x, r!, result!.settings));
    const yes = async () => {
      this._busy = "yes"; this._told = undefined;
      const how = await this.ai.accept(p.id, on, result!.seal, t("review.done")).catch(() => "failed" as const);
      this._busy = "";
      if (how !== "ok") { this._told = { key: how === "changed" ? "review.moved" : "review.failed", calm: false }; this.updateComplete.then(() => this.scrollIntoView({ block: "start", behavior: "smooth" })); return; }
      haptic(this, "success"); this._text = { open: "", copy: "" };
      if (this.inSettings) this._done = true; else this.dispatchEvent(new Event("next"));
    };
    return keyed(p.id, html`${this.head(t("review.title"), t("review.lead"))}${say}${this.told()}
      <div class="blocks">${block("rooms", "home")}${block("day", "clock")}${block("features", "grid")}${block("moments", "moment")}${block("page", "palette")}
        <div class="along ${more.length ? "on" : ""}" ?inert=${!more.length}><div>${this.along ? html`<section class="card block"><div class="bh"><span class="disc on">${icon("swap")}</span><h2>${t("review.along")}</h2></div><div class="body">${this.along}</div></section>` : nothing}</div></div>
        ${strange ? html`<p class="hint" role="status">${icon("alert")}<span>${t("review.strange")}</span></p>` : nothing}</div>
      <div class="end"><p class="note">${t("review.undo")}</p><div class="two">${no}<button class="btn pri" ?disabled=${busy || !r || !moves(r) || strange} @click=${yes}>${this._busy === "yes" ? html`<i class="spin"></i>` : nothing}${t("review.accept")}</button></div></div>`);
  }
  private finished() {
    const t = this.t;
    return html`<div class="fin"><span class="ok">${icon("check", 34)}</span>${this.head(t("review.done"), t("review.done.lead"))}</div>${this.told()}${this.gate()}
      <div class="stack acts"><button class="btn" @click=${() => { this._done = false; this._way = ""; }}>${t("review.again")}</button>${this.store.last === t("review.done") ? html`<button class="btn" @click=${() => { this.store.undo(); haptic(this, "selection"); }}>${icon("undo")}${t("nav.undo")}</button>` : nothing}</div>`;
  }
  render() {
    if (!this.store) return nothing;
    const view = this.view;
    return keyed(view, html`<div class="pg ${view}">${view === "review" ? this.look() : view === "done" ? this.finished() : view === "copy" ? this.byHand() : view === "open" ? this.opened() : this.ask()}</div>`);
  }

  static styles = [style, wayStyle, css`
    header { display: grid; gap: 10px; max-width: 46em; } h2, h3 { font-weight: 500; } .acts { max-width: 460px; } .btn .spin, .soon .spin { width: 18px; height: 18px; }
    .wait { display: flex; gap: 14px; align-items: center; padding: 14px 16px; border-radius: 18px; background: var(--card); box-shadow: var(--edge); line-height: 1.35; } .wait i { flex: none; width: 12px; height: 12px; margin: 0 6px; border-radius: 50%; background: var(--warm); box-shadow: 0 0 18px 4px rgba(255, 178, 104, .5); animation: breathe 2.8s ease-in-out infinite; } @keyframes breathe { 50% { opacity: .35; scale: .72; box-shadow: 0 0 6px 0 rgba(255, 178, 104, .2); } }
    .gate { background: var(--card); box-shadow: var(--edge); flex-wrap: wrap; } .gate .t { flex: 1 1 140px; } .gate .btn { flex: none; } .wrong > div { display: grid; gap: 10px; } .wrong .btn { background: rgba(255, 255, 255, .12); }
    .said { margin: 0; display: flex; gap: 12px; align-items: flex-start; max-width: 46em; } .said p { padding: 12px 16px; border-radius: 6px 20px 20px 20px; background: linear-gradient(110deg, rgba(255, 183, 101, .26), rgba(255, 170, 90, .14)); line-height: 1.45; overflow-wrap: anywhere; } .said .disc { box-shadow: 0 0 22px rgba(255, 178, 104, .28); }
    .blocks { display: flex; flex-direction: column; gap: 14px; } .block { padding: 0; overflow: hidden; transition: background-color .4s, box-shadow .4s; } .bh { width: 100%; display: flex; align-items: center; gap: 12px; padding: 12px 16px 12px 12px; } .bh h2 { flex: 1; font-size: 15.5px; line-height: 1.3; } .bh small { display: block; font-size: 12.5px; font-weight: 400; color: var(--dim); } .bh:focus-visible { outline-offset: -3px; border-radius: 22px; }
    .body { display: grid; gap: 14px; padding: 4px 16px 18px; transition: opacity .4s var(--out), filter .4s; } .out .body { opacity: .34; filter: saturate(.2); } .out .bh h2 { color: var(--dim); }
    .along { display: grid; grid-template-rows: 0fr; margin-top: -14px; opacity: 0; transition: grid-template-rows .5s var(--out), margin-top .5s var(--out), opacity .4s; } .along.on { grid-template-rows: 1fr; margin-top: 0; opacity: 1; } .along > div { overflow: hidden; min-height: 0; } .along .bh { min-height: 64px; }
    .cards { display: grid; gap: 8px; grid-template-columns: repeat(auto-fit, minmax(min(100%, 250px), 1fr)); } .room { display: grid; gap: 10px; align-content: start; padding: 13px 14px; border-radius: 18px; background: var(--row); } .room h3 { display: flex; align-items: center; gap: 9px; } .room h3 svg { color: var(--warm); } .room h3 b { flex: 1; font-weight: 500; overflow-wrap: anywhere; } .gone h3 b { text-decoration: line-through; text-decoration-color: var(--faint); color: var(--dim); } .gone h3 svg { color: var(--dim); } .room .note { font-size: 12.5px; }
    .devs { display: flex; flex-wrap: wrap; gap: 6px; } .dev { display: inline-flex; align-items: center; gap: 8px; min-height: 36px; max-width: 100%; padding: 5px 13px 5px 11px; border-radius: 14px; background: var(--row-hi); font-size: 13px; line-height: 1.2; overflow-wrap: anywhere; } .dev svg { opacity: .8; } .dev small { display: block; margin-top: 1px; font-size: 11.5px; color: var(--dim); } .dev.in svg { color: var(--warm); opacity: 1; } .dev.out { color: var(--dim); } .body > .line .dev, .plan .dev { background: var(--row); }
    .grp { display: block; } .grp + .grp { margin-top: 3px; } .grp b { color: var(--text); font-weight: 500; } .room .diff { font-size: 13px; line-height: 1.35; } .show tars-moment-pic { height: 128px; margin: -3px -4px 0; border-radius: 14px; }
    .fine { display: grid; gap: 8px; grid-template-columns: repeat(auto-fit, minmax(min(100%, 250px), 1fr)); margin: 0; padding: 0; list-style: none; font-size: 14px; line-height: 1.35; } .fine li { display: grid; gap: 3px; align-content: start; padding: 11px 14px 12px; border-radius: 18px; background: var(--row); overflow-wrap: anywhere; } .fine li > span:first-child { color: var(--dim); font-size: 12.5px; } .turn .dot, .num .dot { display: inline-block; margin-right: 6px; } .turn small { color: var(--dim); font-size: 11.5px; }
    .whole { grid-column: 1 / -1; width: 100%; background: var(--card); box-shadow: var(--edge); } .whole .t { flex: 1; text-align: left; }
    .line { display: grid; gap: 8px; } h3 { font-size: 13.5px; } .line h3, .plan h3 { color: var(--dim); font-weight: 400; } .pill.warm { background: var(--warm-bg); color: var(--warm); }
    .plan { display: grid; gap: 7px; } .plan .devs { margin-top: 5px; } .band { display: grid; grid-template-columns: 50px minmax(0, 1fr); align-items: center; gap: 8px; } .band small { font-size: 12.5px; color: var(--dim); } .band span { display: flex; height: 12px; border-radius: 6px; overflow: hidden; opacity: .5; } .band.is small { color: var(--text); } .band.is span { height: 20px; border-radius: 10px; opacity: 1; transform-origin: left; animation: spread .9s .25s var(--out) backwards; } @keyframes spread { from { clip-path: inset(0 100% 0 0 round 10px); } to { clip-path: inset(0 0 0 0 round 10px); } }
    .dot { width: 9px; height: 9px; border-radius: 50%; flex: none; } .turn { display: inline-flex; align-items: center; flex-wrap: wrap; gap: 3px 5px; } .turn s, .list s { color: var(--dim); text-decoration-color: rgba(242, 239, 233, .4); } .turn b, .list b { font-weight: 500; } .turn svg { opacity: .5; }
    .rows, .feats { display: grid; gap: 8px; grid-template-columns: repeat(auto-fit, minmax(min(100%, 320px), 1fr)); } .rows .r { padding-left: 16px; } .rows .r > svg { color: var(--dim); } .feat { border-radius: 18px; background: var(--row); padding: 10px 14px 12px 10px; } .fh { display: flex; align-items: center; gap: 12px; } .fh .t { flex: 1; line-height: 1.3; } .fh b { font-weight: 500; } .fh small { display: block; font-size: 12.5px; color: var(--dim); text-wrap: pretty; } .feat ul { display: grid; gap: 7px; margin: 10px 0 0 48px; padding-top: 10px; border-top: 1px solid var(--line); font-size: 13px; line-height: 1.35; } .feat li { display: grid; gap: 1px; } .feat li > span:first-child { color: var(--dim); font-size: 12.5px; } .list { display: flex; flex-wrap: wrap; gap: 2px 12px; overflow-wrap: anywhere; }
    .end { position: sticky; bottom: 0; z-index: 2; display: grid; gap: 10px; margin: 0 -20px; padding: 26px 20px calc(16px + env(safe-area-inset-bottom)); background: linear-gradient(transparent, var(--bg) 26px); } .end .note { text-align: center; } .two { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.5fr); gap: 8px; }
    .fin { display: grid; gap: 18px; } .ok:not(li) { width: 68px; height: 68px; border-radius: 50%; display: grid; place-items: center; background: var(--green-bg); animation: pop .7s var(--spring) backwards; box-shadow: 0 0 40px rgba(127, 214, 164, .2); } @keyframes pop { from { scale: .4; opacity: 0; } }
    :host([sheet]) .end { --under: calc(26px + env(safe-area-inset-bottom)); bottom: calc(-1 * var(--under)); margin-bottom: calc(-1 * var(--under)); padding-bottom: calc(18px + env(safe-area-inset-bottom)); }
    /* the sheet stands free there, with round corners */
    @media (min-width: 900px) { :host([sheet]) .end { margin-inline: -26px; padding-inline: 26px; border-radius: 0 0 28px 28px; } }
    @container (min-width: 760px) { .end { grid-template-columns: minmax(0, 1fr) auto; align-items: center; } .end .note { text-align: left; } .two { grid-template-columns: 160px 240px; } }
    @container (max-width: 330px) { .feat ul { margin-left: 4px; } .fh { flex-wrap: wrap; } .fh .t { flex-basis: 60%; } }
  `];
}
if (!customElements.get("tars-ai")) customElements.define("tars-ai", TarsAi);
