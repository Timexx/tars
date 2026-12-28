// <tars-reports>: the one dialog of the cameras. On top the live picture or the recording of a report (from 1000 px on
// beside the list), then the reports, and for administrators the export. The storage is set in the settings. docs/cameras.md
import { LitElement, css, html, nothing, type PropertyValues } from "lit";
import { keyed } from "lit/directives/keyed.js";
import { repeat } from "lit/directives/repeat.js";
import type { Camera, Cameras, Export, Report, Take } from "../core/camera";
import { dated, dayOf, hm } from "../core/clock";
import { icon, type IconName } from "../ui/icons";
import { sizeOf } from "../ui/keep";
import { cover } from "../ui/live";
import { Glide, Lasting, haptic, motion } from "../ui/motion";
import "../ui/sheet";
import "../ui/span";
import type { Span } from "../ui/span";
import "../ui/stretch";
import type { Mark, Stretch } from "../ui/stretch";
import { style } from "../ui/style";
import { cameraOfNews, dayName, filmsWords, lacks, recorded, refused, saidOf, spanOf, thumb, thumbStyle, tickOff, titleOf } from "./camera";
import type { Ctx } from "./ctx";

const seconds = (ms: number) => Math.round(ms / 1000);
/** How many are fetched at once, and how many an export of reports shows at most. */
const PAGE = 40, MOST = 500;
type Page = "reports" | "export";
interface Question { text: string; yes: string; act: () => void }
/** What changes in it says that the list has to be asked for again. */
const stampOf = (c: Cameras) => {
  const said = (r: Report) => `${r.id}${r.done ? "d" : ""}${r.until ?? ""}${r.takes.map((t) => `${t.state}${t.photos.length}${t.video ? "v" : ""}`).join(".")}`;
  return `${c.total},${c.openCount},${c.open.map(said).join(",")},${c.last ? said(c.last) : ""},${c.keep?.space.takes ?? ""}`;
};

export class TarsReports extends LitElement {
  static properties = {
    ctx: { attribute: false }, report: {}, eye: {},
    _page: { state: true }, _list: { state: true }, _more: { state: true }, _onlyOpen: { state: true }, _sel: { state: true }, _one: { state: true }, _unknown: { state: true },
    _live: { state: true }, _cam: { state: true }, _take: { state: true }, _photo: { state: true }, _picking: { state: true }, _picked: { state: true }, _question: { state: true },
    _kind: { state: true }, _span: { state: true }, _inSpan: { state: true }, _off: { state: true }, _video: { state: true }, _stretch: { state: true }, _wide: { state: true },
  };
  ctx!: Ctx;
  /** the report the address names */
  report?: string;
  /** the camera whose live picture was tapped */
  eye?: string;
  private _page: Page = "reports";
  private _list?: Report[];
  private _more = false;
  private _onlyOpen = false;
  private _sel = "";
  private _one?: Report;
  private _unknown = false;
  private _live = true;
  private _cam = "";
  private _take = 0;
  private _photo = 0;
  private _picking = false;
  private _picked = new Set<string>();
  private _question?: Question;
  private _kind: "reports" | "video" = "reports";
  private _span?: Span;
  private _inSpan?: { reports: Report[]; more: boolean };
  private _off = new Set<string>();
  private _video = "";
  private _stretch?: Stretch;
  private _wide = false;

  private asked = 0;
  private stamp = "";
  private suggested = 0;
  private release?: () => void;
  /** the addresses a video was begun with: a newly signed one must not start it anew */
  private urls = new Map<string, string>();
  private query?: MediaQueryList;
  private widened = () => { this._wide = !!this.query?.matches; };
  private glide = new Glide(this);
  private stay = new Lasting<Report>(this, 420);

  connectedCallback() {
    super.connectedCallback();
    this.release = cover();
    this.query = window.matchMedia("(min-width: 1000px)");
    this.query.addEventListener("change", this.widened);
    this.widened();
  }
  disconnectedCallback() {
    super.disconnectedCallback();
    this.release?.();
    this.query?.removeEventListener("change", this.widened);
  }

  // ------------------------------------------------------------------ what is asked

  protected willUpdate(changed: PropertyValues) {
    if (changed.has("report" as never) && this.report) this.open(this.report);
    else if (changed.has("eye" as never) && this.eye) { this._live = true; this._cam = this.eye; }
    const c = this.ctx.cameras;
    if (!c) return;
    const stamp = stampOf(c);
    if (stamp !== this.stamp) { this.stamp = stamp; void this.load(); }
  }
  private ask<T>(message: { type: string; [key: string]: unknown }) { return this.ctx.ask<T>(message); }
  private failed = (error: unknown) => refused(this.ctx, error);
  private async load() {
    const round = ++this.asked, had = this._list ?? [], count = Math.min(200, Math.max(PAGE, had.length));
    try {
      const found = await this.ask<{ reports: Report[]; more: boolean }>({ type: "tars/camera/list", count, ...(this._onlyOpen ? { open: true } : {}) });
      if (round !== this.asked) return;
      // what was fetched further back stays
      const last = found.reports.at(-1), older = had.length > count && last ? had.filter((r) => Date.parse(r.at) < Date.parse(last.at)) : [];
      this._list = [...found.reports, ...older];
      this._more = older.length ? this._more : found.more;
    } catch {
      if (round === this.asked) this._list ??= [];
    }
    if (this._sel && !this._list?.some((r) => r.id === this._sel)) void this.fetchOne(this._sel);
  }
  private async older() {
    const last = this._list?.at(-1);
    if (!last) return;
    const round = this.asked;
    try {
      const found = await this.ask<{ reports: Report[]; more: boolean }>({ type: "tars/camera/list", before: seconds(Date.parse(last.at)), count: PAGE, ...(this._onlyOpen ? { open: true } : {}) });
      if (round !== this.asked) return;
      this._list = [...this._list!, ...found.reports];
      this._more = found.more;
    } catch (error) { this.failed(error); }
  }
  private async fetchOne(id: string) {
    try {
      const one = await this.ask<Report | null>({ type: "tars/camera/one", report: id });
      if (!one) throw new Error();
      if (this._sel === id) this._one = one;
    } catch {
      if (this._sel !== id) return;
      this._sel = ""; this._one = undefined; this._live = true; this._unknown = true;
    }
  }
  private open(id: string) {
    this._sel = id; this._live = false; this._unknown = false; this._take = 0; this._photo = 0; this._page = "reports"; this._question = undefined;
    if (!this._list?.some((r) => r.id === id)) void this.fetchOne(id);
  }
  private selected(): Report | undefined {
    const c = this.ctx.cameras;
    return this._list?.find((r) => r.id === this._sel) ?? (this._one?.id === this._sel ? this._one : c?.open.find((r) => r.id === this._sel));
  }

  // ------------------------------------------------------------------ what is done

  private select(id: string, row: HTMLElement) {
    haptic(this, "selection");
    // on a phone what is said about it stands above the list: who is further down must not have the list move under the finger
    const before = row.getBoundingClientRect().top;
    this.open(id);
    if (!this._wide) void this.updateComplete.then(() => this.renderRoot.querySelector("tars-sheet")?.hold(row.getBoundingClientRect().top - before));
  }
  private question(q?: Question) {
    this._question = q;
    if (q) void this.updateComplete.then(() => this.renderRoot.querySelector<HTMLElement>(".ask .btn")?.focus());
  }
  private askDelete(ids: string[]) {
    const t = this.ctx.t;
    this.question({ text: t(ids.length === 1 ? "cam.ask.delete.1" : "cam.ask.delete.n", ids.length), yes: t("cam.delete"), act: () => {
      haptic(this, "success");
      this._picking = false; this._picked = new Set();
      void this.ask<{ count: number }>({ type: "tars/camera/delete", ids }).then(({ count }) => { this.ctx.told(t(count === 1 ? "cam.deleted.1" : "cam.deleted.n", count)); this.urls.clear(); void this.load(); }, this.failed);
    } });
  }
  private exportIt(what: { ids: string[] } | { camera: string; since: number; until: number }) {
    haptic(this, "light");
    void this.ask({ type: "tars/camera/export", ...what }).then(() => {
      // what was chosen stays chosen as long as nothing has come of it
      this._picking = false; this._picked = new Set();
      this.ctx.told(this.ctx.t("cam.export.started"));
      this._page = "export";
      this.renderRoot.querySelector("tars-sheet")?.top();
    }, this.failed);
  }
  private again(id: string) {
    haptic(this, "light");
    void this.ask<{ ok: boolean }>({ type: "tars/camera/again", report: id }).then(({ ok }) => { this.ctx.told(this.ctx.t(ok ? "cam.again.done" : "cam.again.nothing")); this.urls.clear(); void this.load(); }, this.failed);
  }
  // ------------------------------------------------------------------ the stage

  private empty(name: IconName | "wait", title: string, sub = "") {
    return html`<div class="empty">${name === "wait" ? html`<span class="spin"></span>` : icon(name, 26)}<b>${title}</b>${sub ? html`<small>${sub}</small>` : nothing}</div>`;
  }
  private liveCamera(c: Cameras): Camera | undefined { return c.cameras.find((x) => x.id === this._cam) ?? cameraOfNews(c); }
  private recording(c: Cameras, r: Report) {
    const t = this.ctx.t, index = Math.min(this._take, r.takes.length - 1), take = r.takes[index] as Take | undefined;
    if (!take) return this.empty("camera", t("cam.rec.nocamera"));
    if (take.state === "deleted") return this.empty("trash", t("cam.rec.deleted"));
    const photo = Math.min(this._photo, take.photos.length - 1), key = `${r.id}|${take.camera}`;
    if (take.video) {
      if (!this.urls.has(key)) this.urls.set(key, take.video);
      return keyed(key, html`<video src=${this.urls.get(key)!} poster=${take.photos[0] ?? nothing} controls autoplay muted playsinline .muted=${true} aria-label=${t("cam.video.of", saidOf(this.ctx, r))}
        @error=${() => { if (this.urls.get(key) !== take.video) { this.urls.delete(key); this.requestUpdate(); } }}></video>`);
    }
    if (take.photos.length) return html`<img src=${take.photos[photo]} alt=${take.photos.length > 1 ? t("cam.photo.n", photo + 1, take.photos.length) : t("cam.photo.of", saidOf(this.ctx, r))}>
      ${take.state === "waiting" && this.ctx.cameras!.cameras.find((x) => x.id === take.camera)?.how !== "photos" ? html`<span class="coming">${icon("clock", 15)}${t("cam.video.coming")}</span>` : nothing}
      ${take.photos.length > 1 ? html`<div class="strip" data-slide>${take.photos.map((url, i) => html`<button aria-label=${t("cam.photo.n", i + 1, take.photos.length)} aria-pressed=${i === photo} @click=${() => { haptic(this, "selection"); this._photo = i; }}><img src=${url} alt=""></button>`)}</div>` : nothing}`;
    return take.state === "waiting" ? this.empty("wait", t("cam.rec.coming"), c.problem ? t(`cam.problem.${c.problem}`) : "") : this.empty("noPicture", t("cam.rec.missing"), take.lost ? "" : c.problem ? t(`cam.problem.${c.problem}`) : "");
  }
  private stage(c: Cameras, r?: Report) {
    const { ctx } = this, t = ctx.t, live = this._live || !r, cam = live ? this.liveCamera(c) : undefined, several = live ? c.cameras.length > 1 : r!.takes.length > 1;
    // on a phone the picture stays at the top while one goes through the reports; the export needs the room
    return html`<div class="stagebox ${this._page === "reports" ? "stays" : ""}" slot=${this._wide ? "side" : nothing}>
      <div class="stage" data-slide>${live
        ? cam ? keyed(cam.id, html`<tars-live front .camera=${cam} .ent=${ctx.states[cam.entity]} .ask=${ctx.ask} .listen=${ctx.listen} .t=${t} .lang=${ctx.lang}></tars-live>`) : this.empty("camera", t("cam.rec.nocamera"))
        : html`${this.recording(c, r!)}${c.cameras.length ? html`<button class="golive" @click=${() => { haptic(this, "selection"); this._cam = r!.takes[this._take]?.camera ?? this._cam; this._live = true; }}>${icon("camera", 17)}${t("cam.live.picture")}</button>` : nothing}`}</div>
      ${several ? html`<div class="chips which" role="radiogroup" aria-label=${t("cam.choose.camera")} data-slide>${live
        ? c.cameras.map((x) => html`<button class="chip" role="radio" aria-checked=${x.id === cam?.id} @click=${() => { haptic(this, "selection"); this._cam = x.id; }}>${x.name}</button>`)
        : r!.takes.map((x, i) => html`<button class="chip" role="radio" aria-checked=${i === Math.min(this._take, r!.takes.length - 1)} @click=${() => { haptic(this, "selection"); this._take = i; this._photo = 0; }}>${x.name}</button>`)}</div>` : nothing}
    </div>`;
  }
  private detail(c: Cameras, r?: Report) {
    if (this._live || !r) return nothing;
    const { ctx } = this, t = ctx.t, waiting = r.takes.some((x) => x.state === "waiting" && c.cameras.find((y) => y.id === x.camera)?.how !== "photos");
    const lost = r.takes.some((x) => x.state === "missing") || (waiting && !!c.problem), has = recorded(r);
    const why = t(`cam.why.${r.why}`), by = r.done ? t("cam.ticked.by", r.done.by) : "";
    // which camera it was, if there is more than one and the title does not say it already
    const lens = c.cameras.length > 1 && r.takes.length === 1 && r.takes[0].name !== titleOf(ctx, r) ? r.takes[0].name : "";
    return html`<div class="detail" slot=${this._wide ? "side" : nothing}>
      <div class="what"><h3>${titleOf(ctx, r)}</h3><p class="num">${dayName(ctx, r.at)}, ${spanOf(ctx, r)}</p><p class="note">${[lens, why, by].filter(Boolean).join(" · ")}</p>${r.takes[Math.min(this._take, r.takes.length - 1)]?.lost ? html`<p class="hint lost">${icon("mute", 18)}<span>${t("cam.rec.lost")}</span></p>` : nothing}</div>
      <div class="acts">
        ${r.done ? html`<span class="pill">${t("cam.ticked.state")}</span>` : html`<button class="btn small pri" @click=${() => { haptic(this, "success"); void tickOff(ctx, [r.id]).then(() => this.load()); }}>${icon("check", 18)}${t("cam.tick")}</button>`}
        ${lost ? html`<button class="btn small" @click=${() => this.again(r.id)}>${t("cam.again")}</button>` : nothing}
        ${c.keep && has ? html`<button class="btn small" @click=${() => this.exportIt({ ids: [r.id] })}>${icon("download", 18)}${t("cam.export")}</button>
          <button class="round" aria-label=${t("cam.delete.rec")} @click=${() => this.askDelete([r.id])}>${icon("trash", 18)}</button>` : nothing}
      </div></div>`;
  }

  // ------------------------------------------------------------------ the reports

  private row(r: Report, going: boolean) {
    const { ctx } = this, t = ctx.t, picking = this._picking, picked = this._picked.has(r.id), current = !picking && !this._live && r.id === this._sel, gone = lacks(ctx, r);
    const toggle = () => { haptic(this, "selection"); const next = new Set(this._picked); if (!next.delete(r.id)) next.add(r.id); this._picked = next; };
    return html`<li class="line ${going ? "going" : ""}" data-k=${r.id}>
      <span class="mark" aria-hidden="true">${picking ? html`<i class="box ${picked ? "on" : ""}">${picked ? icon("check", 13) : nothing}</i>` : html`<i class="dot ${r.done ? "" : "open"}"></i>`}</span>
      <button class="report ${current || picked ? "on" : ""}" aria-pressed=${picking ? picked : current} @click=${picking ? toggle : (e: Event) => this.select(r.id, e.currentTarget as HTMLElement)}>
        ${thumb(r)}<span class="t"><b>${titleOf(ctx, r)}</b><small class="num">${spanOf(ctx, r)}${gone ? ` · ${gone}` : ""}${r.done ? html`<span class="sr">, ${t("cam.ticked.word")}</span>` : nothing}</small></span></button></li>`;
  }
  private days() {
    const rows = this.stay.of((this._list ?? []).filter((r) => !this._onlyOpen || !r.done)), days: { day: number; at: string; rows: typeof rows }[] = [];
    for (const x of rows.sort((a, b) => Date.parse(b.item.at) - Date.parse(a.item.at))) {
      const day = dayOf(x.item.at);
      if (days.at(-1)?.day !== day) days.push({ day, at: x.item.at, rows: [] });
      days.at(-1)!.rows.push(x);
    }
    this.glide.expect(rows.map((x) => x.item.id));
    return days;
  }
  private reportsPage(c: Cameras) {
    const { ctx } = this, t = ctx.t;
    if (!this._list) return html`<div class="busy"><span class="spin"></span></div>`;
    // before the first report there is nothing to count, choose or filter
    const first = !c.total, days = this.days(), filter = (only: boolean) => { if (only === this._onlyOpen) return; haptic(this, "selection"); this._onlyOpen = only; this._list = undefined; this._more = false; void this.load(); };
    return html`
      ${this._unknown ? html`<p class="hint calm" role="status">${icon("help", 18)}<span>${t("cam.unknown")}</span></p>` : nothing}
      ${c.problem && !(c.problem === "sound" && !this._live && this.selected()?.takes.some((x) => x.lost)) ? html`<p class="hint">${icon("alert", 18)}<span>${t(`cam.problem.${c.problem}`)}</span></p>` : nothing}
      ${c.doors.length ? html`<div class="doors">${c.doors.map((d) => html`<div class="r"><span class="disc ${d.open ? "on" : ""}">${icon(d.what === "window" ? (d.open ? "open" : "contact") : d.open ? "doorOpen" : "doorClosed")}</span>
        <span class="t"><b>${d.name}</b><small class="num">${d.open === null ? t("cam.gone") : t(d.open ? "cam.door.open" : "cam.door.closed", hm(d.since, ctx.lang))}</small></span></div>`)}</div>` : nothing}
      ${first ? nothing : html`<div class="listhead"><p class="num">${c.openCount ? t("cam.reports.sub", c.total, c.openCount) : t("cam.reports.sub.done", c.total)}</p>
        ${c.keep ? html`<button class="btn small line" aria-pressed=${this._picking} @click=${() => { this._picking = !this._picking; this._picked = new Set(); }}>${this._picking ? t("nav.done") : t("cam.select")}</button>` : nothing}</div>
      ${this._picking ? html`<p class="note">${t("cam.choose")}</p>` : html`<div class="filter">
        <div class="chips" role="radiogroup" aria-label=${t("cam.filter")}><button class="chip" role="radio" aria-checked=${!this._onlyOpen} @click=${() => filter(false)}>${t("cam.all")}</button><button class="chip" role="radio" aria-checked=${this._onlyOpen} @click=${() => filter(true)}>${t("cam.notticked")}</button></div>
        ${c.openCount ? html`<button class="chip" @click=${() => { haptic(this, "success"); void tickOff(ctx).then(() => this.load()); }}>${icon("checkAll", 18)}${t("cam.tick.all")}</button>` : nothing}</div>`}`}
      ${days.length ? html`<div class="timeline cascade">${repeat(days, (d) => d.day, (d) => html`<section><h4 class="lab">${dayName(ctx, d.at)}</h4><ul>${repeat(d.rows, (x) => x.item.id, (x) => this.row(x.item, x.going))}</ul></section>`)}</div>`
        : html`<p class="note quiet">${t(this._onlyOpen ? "cam.none.open" : "cam.none")}</p>`}
      ${this._more ? html`<button class="btn small" @click=${() => void this.older()}>${t("cam.older")}</button>` : nothing}
      ${this.storageRow(c)}`;
  }

  // ------------------------------------------------------------------ export

  private exportRow(x: Export) {
    const t = this.ctx.t, lang = this.ctx.lang;
    const name = t("cam.export.from", dayOf(x.at) === dayOf(this.ctx.now) ? hm(x.at, lang) : `${dated(x.at, lang, { day: "numeric", month: "short" })}, ${hm(x.at, lang)}`);
    const gaps = x.gaps ? ` · ${t(x.gaps === 1 ? "cam.export.gaps.1" : "cam.export.gaps.n", x.gaps)}` : "";
    return html`<li class="r export" data-k=${x.id}><span class="disc ${x.state === "ready" ? "on" : ""}">${x.state === "running" ? html`<span class="spin"></span>` : icon(x.state === "failed" ? "alert" : "download")}</span>
      <span class="t">${x.state === "running" ? html`<b>${t("cam.export.packing")}</b><small>${t("cam.export.wait")}</small>`
        : x.state === "failed" ? html`<b>${t("cam.export.failed")}</b><small>${x.problem ? t(`cam.problem.${x.problem}`) : name}</small>`
        : html`<b class="num">${name}</b><small class="num">${t("cam.export.zip", sizeOf(x.bytes, lang))}${gaps}</small>`}</span>
      ${x.state === "ready" && x.url ? html`<a class="btn small pri" href=${x.url} download=${x.name} aria-label=${t("cam.export.load.name", name)}>${t("cam.export.load")}</a>` : nothing}</li>`;
  }
  private times = (since: number, until: number) => this.ask<{ times: string[] }>({ type: "tars/camera/times", since: seconds(since), until: seconds(until) }).then((r) => r.times.map((x) => Date.parse(x)));
  private marks = (since: number, until: number): Promise<Mark[]> => this.ask<{ reports: Report[] }>({ type: "tars/camera/list", since: seconds(since), before: seconds(until), count: 30 })
    .then((r) => r.reports.map((x) => ({ at: Date.parse(x.at), place: x.place })).reverse());
  private async spanned(span: Span) {
    this._span = span; this._inSpan = undefined; this._off = new Set();
    try {
      const found = await this.ask<{ reports: Report[]; more: boolean }>({ type: "tars/camera/list", since: seconds(span.since), before: seconds(span.until), count: MOST });
      if (this._span === span) this._inSpan = found;
    } catch { if (this._span === span) this._inSpan = { reports: [], more: false }; }
  }
  private chosen(): Report[] { return (this._inSpan?.reports ?? []).filter((r) => !this._off.has(r.id)); }
  private exportPage(c: Cameras) {
    const t = this.ctx.t, exports = c.keep!.exports, recorders = c.cameras.filter((x) => x.how === "recorder" && !x.resting), video = this._kind === "video" && recorders.length > 0;
    const camera = recorders.find((x) => x.id === this._video) ?? recorders[0], found = this._inSpan?.reports ?? [];
    const kind = (k: "reports" | "video") => { haptic(this, "selection"); this._kind = k; if (k === "video") this.suggested = this.selected() ? Date.parse(this.selected()!.at) - 120_000 : 0; };
    return html`
      ${exports.length ? html`<section><h4>${t("cam.exports")}</h4><ul class="stack">${repeat(exports, (x) => x.id, (x) => this.exportRow(x))}</ul></section>` : nothing}
      <section><h4>${t("cam.export.what")}</h4>
        ${recorders.length ? html`<div class="seg" role="radiogroup" aria-label=${t("cam.export.what")}><button role="radio" aria-checked=${!video} @click=${() => kind("reports")}>${t("cam.export.reports")}</button><button role="radio" aria-checked=${video} @click=${() => kind("video")}>${t("cam.export.video")}</button></div>` : nothing}
        <p class="note">${t(video ? "cam.export.video.sub" : "cam.export.reports.sub")}</p></section>
      ${video ? html`
        ${recorders.length > 1 ? html`<div class="chips" role="radiogroup" aria-label=${t("cam.choose.camera")}>${recorders.map((x) => html`<button class="chip" role="radio" aria-checked=${x.id === camera.id} @click=${() => { this._video = x.id; }}>${x.name}</button>`)}</div>` : nothing}
        <tars-stretch .start=${this.suggested} .now=${this.ctx.now.getTime()} .marks=${this.marks} .t=${t} .lang=${this.ctx.lang} @change=${(e: CustomEvent<Stretch>) => { this._stretch = e.detail; }}></tars-stretch>
        <button class="btn pri" ?disabled=${!this._stretch || this._stretch.until <= this._stretch.since} @click=${() => this.exportIt({ camera: camera.id, since: seconds(this._stretch!.since), until: seconds(this._stretch!.until) })}>${icon("download", 18)}${t("cam.export.video.go")}</button>` : html`
        <tars-span .times=${this.times} .now=${this.ctx.now.getTime()} .t=${t} .lang=${this.ctx.lang} @change=${(e: CustomEvent<Span>) => void this.spanned(e.detail)}></tars-span>
        ${this._span && this._inSpan ? html`
          <div class="listhead"><p class="num">${this._span.text}</p>
            ${found.length ? html`<button class="btn small line" @click=${() => { this._off = this._off.size ? new Set() : new Set(found.map((r) => r.id)); }}>${t(this._off.size ? "cam.selectall" : "cam.deselect")}</button>` : nothing}</div>
          ${this._inSpan.more ? html`<p class="note">${t("cam.export.newest", found.length)}</p>` : nothing}
          ${found.length ? html`<ul class="stack">${repeat(found, (r) => r.id, (r) => {
            const on = !this._off.has(r.id), gone = lacks(this.ctx, r);
            return html`<li><button class="r pick" role="checkbox" aria-checked=${on} @click=${() => { haptic(this, "selection"); const next = new Set(this._off); if (!next.delete(r.id)) next.add(r.id); this._off = next; }}>
              <i class="box ${on ? "on" : ""}">${on ? icon("check", 13) : nothing}</i>${thumb(r)}<span class="t"><b>${titleOf(this.ctx, r)}</b><small class="num">${dated(r.at, this.ctx.lang, { day: "numeric", month: "short" })}, ${spanOf(this.ctx, r)}${gone ? ` · ${gone}` : ""}</small></span></button></li>`;
          })}</ul>` : html`<p class="note">${t("cam.count.0")}</p>`}` : html`<div class="busy"><span class="spin"></span></div>`}`}
      <p class="note">${t("cam.export.note")}</p>
      ${this.storageRow(c)}`;
  }

  // ------------------------------------------------------------------ the way to the storage

  /** How long recordings stay is set in one place only, the settings. Here is what is used, and the way there. */
  private storageRow(c: Cameras) {
    const { t, lang, settings } = this.ctx;
    if (!c.keep || !settings) return nothing;
    const s = c.keep.space;
    return html`<button class="r store" @click=${() => settings("cameras")}><span class="disc ${s.low ? "low" : ""}">${icon("disk")}</span><span class="t"><b>${t("cam.storage.row")}</b><small class="num ${s.low ? "low" : ""}">${s.total ? t("cam.storage.used", sizeOf(s.bytes, lang), sizeOf(s.free, lang)) : t("cam.storage.how")}</small></span>${icon("chevron", 18)}</button>`;
  }

  // ------------------------------------------------------------------ the whole

  private foot(c: Cameras) {
    const t = this.ctx.t, q = this._question;
    if (q) return html`<div class="foot ask" slot="foot" role="alertdialog" aria-label=${t("cam.ask")} aria-describedby="ask" @keydown=${(e: KeyboardEvent) => { if (e.key === "Escape") { e.preventDefault(); this.question(); } }}>
      <p id="ask">${q.text}</p><div class="two"><button class="btn" @click=${() => this.question()}>${t("nav.cancel")}</button><button class="btn danger" @click=${() => { this.question(); q.act(); }}>${q.yes}</button></div></div>`;
    if (this._page === "reports" && this._picking && c.keep) {
      const ids = [...this._picked];
      return html`<div class="foot" slot="foot"><p class="num" role="status">${ids.length ? t("cam.chosen", ids.length) : t("cam.chosen.none")}</p>
        <div class="two"><button class="btn" ?disabled=${!ids.length} @click=${() => this.askDelete(ids)}>${icon("trash", 18)}${t("cam.delete")}</button><button class="btn pri" ?disabled=${!ids.length} @click=${() => this.exportIt({ ids })}>${icon("download", 18)}${t("cam.export")}</button></div></div>`;
    }
    if (this._page === "export" && c.keep && this._kind === "reports" && this._inSpan?.reports.length) {
      const chosen = this.chosen(), bytes = chosen.reduce((sum, r) => sum + r.takes.reduce((n, x) => n + x.bytes, 0), 0);
      return html`<div class="foot" slot="foot"><p class="num" role="status">${chosen.length ? `${t("cam.chosen", chosen.length)} · ${bytes ? sizeOf(bytes, this.ctx.lang) : t("cam.no.rec")}` : t("cam.chosen.none")}</p>
        <button class="btn pri" ?disabled=${!chosen.length} @click=${() => this.exportIt({ ids: chosen.map((r) => r.id) })}>${icon("download", 18)}${t("cam.export.together")}</button></div>`;
    }
    return nothing;
  }
  render() {
    const c = this.ctx.cameras, t = this.ctx.t;
    if (!c) return nothing;
    const r = this.selected(), page: Page = c.keep ? this._page : "reports", tab = (p: Page) => { haptic(this, "selection"); this._page = p; this._question = undefined; };
    return html`<tars-sheet wide heading=${c.cameras.length === 1 ? c.cameras[0].name : t("cam.title")} sub=${filmsWords(this.ctx, c)} label=${t("nav.close")}
      @leaving=${() => this.dispatchEvent(new Event("leaving"))} @close=${() => this.dispatchEvent(new Event("close"))}>
      ${this.stage(c, r)}${this.detail(c, r)}
      ${c.keep ? html`<div class="seg tabs3" role="radiogroup" aria-label=${t("cam.tabs")}>${(["reports", "export"] as const).map((p) => html`<button role="radio" aria-checked=${page === p} @click=${() => tab(p)}>${t(`cam.tab.${p}`)}</button>`)}</div>` : nothing}
      ${keyed(page, html`<div class="content">${page === "export" ? this.exportPage(c) : this.reportsPage(c)}</div>`)}
      ${this.foot(c)}</tars-sheet>`;
  }

  static styles = [style, motion, thumbStyle, css`
    :host { display: contents; }
    /* on a phone the stage stays at the top while the list goes on below it */
    .stagebox { display: grid; gap: 8px; margin: -4px -20px 14px; padding: 4px 20px 8px; background: var(--sheet); }
    @media (min-height: 620px) { .stagebox.stays:not([slot]) { position: sticky; top: -4px; z-index: 3; } }
    @media (min-width: 900px) { .stagebox { margin: -4px -26px 14px; padding: 4px 26px 8px; } }
    /* never so high that nothing of the list is left below it */
    .stage { position: relative; aspect-ratio: 16 / 9; width: min(100%, max(288px, 44vh * 16 / 9)); margin: 0 auto; border-radius: 18px; overflow: hidden; background: #0f0e0d; }
    .stage > tars-live, .stage > video, .stage > img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain; }
    .stage > img { animation: appear .3s var(--out); } @keyframes appear { from { opacity: 0; } }
    .empty { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 8px; padding: 16px; text-align: center; color: var(--dim); animation: appear .3s var(--out); }
    .empty b { font-weight: 500; color: var(--text); text-wrap: balance; } .empty small { font-size: 12.5px; text-wrap: balance; }
    .golive { position: absolute; left: 8px; top: 8px; display: flex; align-items: center; gap: 7px; min-height: 36px; padding: 0 14px 0 12px; border-radius: 18px; background: rgba(0, 0, 0, .62); color: #fff; font-size: 13px; z-index: 1; transition: transform .5s var(--spring); }
    .golive::before { content: ""; position: absolute; inset: -4px; } .golive:active { transform: scale(.95); transition-duration: .12s; }
    .coming { position: absolute; right: 8px; top: 8px; display: flex; align-items: center; gap: 6px; max-width: calc(100% - 150px); min-height: 28px; padding: 4px 12px 4px 10px; border-radius: 14px; background: rgba(0, 0, 0, .62); color: #fff; font-size: 12.5px; line-height: 1.25; }
    .strip { position: absolute; left: 0; right: 0; bottom: 8px; display: flex; justify-content: center; gap: 6px; padding: 0 8px; }
    .strip button { flex: 0 1 72px; height: 44px; min-width: 44px; border-radius: 8px; overflow: hidden; box-shadow: 0 0 0 1px rgba(255, 255, 255, .25); background: #000; }
    .strip button[aria-pressed="true"] { box-shadow: 0 0 0 2px #fff; } .strip img { width: 100%; height: 100%; object-fit: cover; display: block; }
    .which { flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; padding: 2px; margin: -2px; } .which::-webkit-scrollbar { display: none; } .which .chip { min-height: 44px; border-radius: 22px; }
    .detail { display: flex; flex-wrap: wrap; align-items: flex-start; justify-content: space-between; gap: 12px; margin-bottom: 18px; animation: appear .3s var(--out); }
    .what { flex: 1 1 200px; } h3 { font-size: 20px; font-weight: 450; letter-spacing: -.02em; line-height: 1.2; overflow-wrap: anywhere; }
    .acts { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; } .acts .btn.small { min-height: 44px; border-radius: 22px; } .acts .round { width: 44px; height: 44px; }
    [slot="side"].stagebox { margin: 0; padding: 22px 22px 8px; background: none; } [slot="side"] .stage { width: min(100%, max(360px, (100vh - 270px) * 16 / 9)); margin: 0 auto; } [slot="side"].stagebox .which { justify-content: safe center; }
    [slot="side"].detail { padding: 8px 22px 22px; margin: 0; }
    .tabs3 { margin-bottom: 16px; } .tabs3 button { min-height: 44px; }
    .content { display: grid; grid-template-columns: minmax(0, 1fr); gap: 14px; animation: rise .4s var(--out); }
    section { display: grid; grid-template-columns: minmax(0, 1fr); gap: 10px; }
    h4 { margin: 0; font-size: 14.5px; font-weight: 500; } h4.lab { margin: 0; font-weight: 400; }
    .doors { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 8px; }
    .listhead { display: flex; align-items: center; justify-content: space-between; gap: 12px; min-height: 44px; } .listhead p { color: var(--dim); font-size: 13.5px; } .listhead .btn.small { flex: none; min-height: 44px; border-radius: 22px; }
    .filter { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px; } .filter .chip, .content .chips .chip { min-height: 44px; border-radius: 22px; }
    .quiet { padding: 14px 0; } .busy { display: grid; place-items: center; min-height: 120px; color: var(--dim); }
    .timeline { display: grid; grid-template-columns: minmax(0, 1fr); gap: 16px; }
    ul { display: grid; grid-template-columns: minmax(0, 1fr); gap: 8px; }
    .line { display: flex; align-items: center; gap: 8px; position: relative; }
    .mark { flex: none; width: 20px; display: grid; place-items: center; align-self: stretch; position: relative; }
    /* the line of the days, through the dots */
    .mark::before { content: ""; position: absolute; left: 50%; top: -4px; bottom: -4px; width: 2px; margin-left: -1px; background: var(--line); } .line:first-child .mark::before { top: 50%; } .line:last-child .mark::before { bottom: 50%; }
    .dot { position: relative; width: 10px; height: 10px; border-radius: 50%; background: #7d7a73; box-shadow: 0 0 0 4px var(--sheet); transition: background-color .4s; } .dot.open { background: var(--amber); }
    .box { position: relative; flex: none; width: 20px; height: 20px; border-radius: 6px; background: var(--sheet); box-shadow: inset 0 0 0 1.5px rgba(242, 239, 233, .45); display: grid; place-items: center; transition: background-color .24s var(--out), box-shadow .24s; }
    .box.on { background: var(--text); box-shadow: none; color: var(--ink); }
    .report { flex: 1; display: flex; align-items: center; gap: 12px; min-height: 60px; padding: 8px; border-radius: 16px; background: var(--card); box-shadow: var(--edge); transition: transform .5s var(--spring), background-color .24s var(--out), box-shadow .24s; }
    .report:active { transform: scale(.985); transition-duration: .12s; } .report.on { background: var(--row-hi); box-shadow: inset 0 0 0 1.5px var(--text); }
    .t { flex: 1; line-height: 1.3; } .report .t b { display: block; font-weight: 500; overflow-wrap: anywhere; } .report .t small { display: block; font-size: 12.5px; color: var(--dim); }
    .export .spin { width: 18px; height: 18px; border-width: 2px; } a.btn { text-decoration: none; min-height: 44px; border-radius: 22px; flex: none; }
    .pick { text-align: left; } .pick .thumb { width: 64px; height: 40px; }
    .store { margin-top: 6px; background: var(--card); box-shadow: var(--edge); border-radius: 20px; min-height: 62px; padding-right: 14px; } .store > svg { color: var(--dim); } .store .low { color: var(--amber); } .store .disc.low { background: var(--amber-bg); }
    .foot { display: grid; grid-template-columns: minmax(0, 1fr); gap: 10px; padding: 14px 20px calc(14px + env(safe-area-inset-bottom)); border-top: 1px solid var(--line); animation: rise .3s var(--out); }
    @media (min-width: 900px) { .foot { padding: 14px 26px 18px; } }
    .foot > p:not(#ask) { color: var(--dim); font-size: 13.5px; text-align: center; } .two { display: flex; flex-wrap: wrap; gap: 8px; } .two .btn { flex: 1 1 auto; width: auto; padding: 0 16px; white-space: nowrap; }
    .btn.danger { background: var(--red-bg); color: var(--red); }
    @media (hover: hover) and (pointer: fine) { .report:not(.on):hover { background: var(--row); } }
  `];
}
if (!customElements.get("tars-reports")) customElements.define("tars-reports", TarsReports);
declare global { interface HTMLElementTagNameMap { "tars-reports": TarsReports } }
