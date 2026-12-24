// <tars-duo>: temperature and humidity of one place in one picture. The large values are those of right now, or of the
// moment a finger or the pointer is at.
import { LitElement, css, html, nothing, svg } from "lit";
import { dated, hm } from "../core/clock";
import type { Line } from "../core/history";
import type { Lang } from "../core/model";
import type { Say } from "../core/texts";
import { height, hoursOf, scale, soft } from "./chart";
import { style } from "./style";

export interface DuoWish {
  t: Say;
  lang: Lang;
  warm?: { now?: number; line?: Line };
  damp?: { now?: number; line?: Line };
  /** a value with its unit */
  degrees: (v: number) => string;
  percent: (v: number) => string;
  /** the lines are on their way: their place is kept */
  waits: boolean;
}

export class TarsDuo extends LitElement {
  static properties = { wish: { attribute: false }, _at: { state: true } };
  wish!: DuoWish;
  private _at?: number;
  private get lines() { const { warm, damp } = this.wish; return [warm?.line, damp?.line].filter((l): l is Line => !!l); }
  private point(e: PointerEvent) {
    const box = (e.currentTarget as HTMLElement).getBoundingClientRect();
    this._at = Math.min(1, Math.max(0, (e.clientX - box.left) / box.width));
  }
  private keys(e: KeyboardEvent) {
    const now = this._at ?? 1, step = 1 / (this.lines[0]?.points.length ?? 1);
    const to = { ArrowLeft: now - step, ArrowDown: now - step, ArrowRight: now + step, ArrowUp: now + step, PageDown: now - 10 * step, PageUp: now + 10 * step, Home: 0, End: 1 }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    this._at = Math.min(1, Math.max(0, to));
  }
  private read(line: Line | undefined, at: number) { return line?.points[Math.min(line.points.length - 1, Math.floor(at * line.points.length))] ?? undefined; }
  private when(at: number) {
    const { lang } = this.wish, { from, to } = this.lines[0], time = from + at * (to - from);
    return to - from > 86_400_000 ? `${dated(time, lang, { weekday: "short" })} ${hm(time, lang)}` : hm(time, lang);
  }
  private value(kind: "warm" | "damp", name: string, now: number | undefined, line: Line | undefined, format: (v: number) => string) {
    const { t } = this.wish, at = this._at, shown = at === undefined ? now : this.read(line, at);
    if (now === undefined && !line) return nothing;
    return html`<div class="v ${kind}"><b class="num">${shown === undefined ? "–" : format(shown)}</b><span>${name}</span>${line ? html`<small class="num">${t("climate.span", format(line.min), format(line.max))}</small>` : nothing}</div>`;
  }
  render() {
    const { t, lang, warm, damp, degrees, percent, waits } = this.wish, lines = this.lines, at = this._at;
    const ranges = { warm: warm?.line && scale(warm.line.min, warm.line.max, 2), damp: damp?.line && scale(damp.line.min, damp.line.max, 10) };
    const long = lines[0] && lines[0].to - lines[0].from > 86_400_000;
    // the point of right now, or of where the finger is
    const dot = (kind: "warm" | "damp", line?: Line) => {
      const range = ranges[kind];
      if (!line || !range) return nothing;
      const i = at === undefined ? line.points.findLastIndex((v) => v !== null) : Math.min(line.points.length - 1, Math.floor(at * line.points.length)), v = line.points[i];
      return v === null || v === undefined ? nothing : html`<u class="${kind} ${at === undefined ? "live" : ""}" style="left:${((i + 0.5) / line.points.length) * 100}%;top:${(height(v, range) / 32) * 100}%"></u>`;
    };
    const said = lines.length ? [this.when(at ?? 1), ...(["warm", "damp"] as const).flatMap((k) => { const v = this.read((k === "warm" ? warm : damp)?.line, at ?? 0.9999); return v === undefined ? [] : [(k === "warm" ? degrees : percent)(v)]; })].join(" · ") : "";
    return html`<div class="values">${this.value("warm", t("dev.temperature"), warm?.now, warm?.line, degrees)}${this.value("damp", t("dev.humidity"), damp?.now, damp?.line, percent)}</div>
      ${!lines.length ? (waits ? html`<div class="plot"></div>` : nothing) : html`<div class="plot" role="slider" tabindex="0" data-slide aria-label=${t("climate.past")} aria-valuemin="0" aria-valuemax="100" aria-valuenow=${Math.round((at ?? 1) * 100)} aria-valuetext=${said}
        @pointerdown=${this.point} @pointermove=${this.point} @pointerleave=${(e: PointerEvent) => { if (e.pointerType === "mouse") this._at = undefined; }} @blur=${() => (this._at = undefined)} @keydown=${this.keys}>
        <div class="in"><svg viewBox="0 0 100 32" preserveAspectRatio="none" aria-hidden="true">${svg`<defs><linearGradient id="g" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="var(--amber)" stop-opacity=".42"/><stop offset="1" stop-color="var(--amber)" stop-opacity="0"/></linearGradient></defs>
          ${warm?.line ? svg`<path class="under" d=${soft(warm.line.points, ranges.warm!, true)} fill="url(#g)"/>` : nothing}${damp?.line ? svg`<path class="damp" d=${soft(damp.line.points, ranges.damp!)}/>` : nothing}${warm?.line ? svg`<path class="warm" d=${soft(warm.line.points, ranges.warm!)}/>` : nothing}`}</svg>
          ${at === undefined ? nothing : html`<i style="left:${at * 100}%"></i><em class="num" style="--x:${at}">${this.when(at)}</em>`}${dot("damp", damp?.line)}${dot("warm", warm?.line)}</div>
        <div class="hours num" aria-hidden="true">${hoursOf(lines[0], long ? 24 : 6).map((h) => html`<span style="left:${h.x * 100}%">${long ? dated(h.at, lang, { weekday: "short" }) : hm(h.at, lang)}</span>`)}</div></div>`}`;
  }
  static styles = [style, css`
    :host { display: grid; gap: 16px; grid-template-columns: minmax(0, 1fr); }
    .values { display: flex; flex-wrap: wrap; gap: 6px 36px; } .v { min-width: 116px; line-height: 1.35; } .v b { display: block; font-size: 52px; font-weight: 390; letter-spacing: -.05em; line-height: 1.05; margin-left: -2px; } .v span { display: block; } .v small { display: block; font-size: 14px; color: var(--dim); }
    .warm b { color: var(--amber); } .damp b { color: var(--blue); }
    .plot { position: relative; height: 216px; border-radius: 22px; background: var(--row); box-shadow: var(--edge); touch-action: pan-y; cursor: crosshair; -webkit-tap-highlight-color: transparent; user-select: none; -webkit-user-select: none; }
    .plot:focus { outline: none; } .plot:focus-visible { outline: 2px solid var(--text); outline-offset: 3px; }
    .in { position: absolute; inset: 30px 0 34px; } svg { display: block; width: 100%; height: 100%; overflow: visible; animation: draw 1.1s cubic-bezier(.4, 0, .1, 1) backwards; } @keyframes draw { from { clip-path: inset(-40px 100% -40px 0); } to { clip-path: inset(-40px 0 -40px 0); } }
    path { fill: none; stroke-width: 2.5; stroke-linecap: round; stroke-linejoin: round; vector-effect: non-scaling-stroke; } path.under { fill: url(#g); stroke: none; } path.warm { stroke: var(--amber); } path.damp { stroke: var(--blue); stroke-width: 2; opacity: .85; }
    i { position: absolute; top: -30px; bottom: -34px; width: 1px; background: var(--faint); pointer-events: none; }
    em { position: absolute; top: -24px; left: clamp(30px, calc(var(--x) * 100%), calc(100% - 30px)); transform: translateX(-50%); padding: 1px 9px; border-radius: 10px; background: var(--sheet); font-style: normal; font-size: 13px; white-space: nowrap; pointer-events: none; }
    u { position: absolute; width: 9px; height: 9px; margin: -4.5px 0 0 -4.5px; border-radius: 50%; background: var(--c); pointer-events: none; } u.warm { --c: var(--amber); } u.damp { --c: var(--blue); }
    u.warm.live::after { content: ""; position: absolute; inset: -6px; border-radius: 50%; border: 1.5px solid var(--c); opacity: .5; animation: breathe 3.2s ease-in-out infinite; } @keyframes breathe { 50% { transform: scale(1.35); opacity: .12; } }
    .hours { position: absolute; left: 0; right: 0; bottom: 6px; height: 20px; font-size: 12.5px; color: var(--dim); } .hours span { position: absolute; transform: translateX(-50%); white-space: nowrap; }
    @media (prefers-reduced-motion: reduce) { svg, u.warm.live::after { animation: none; } }
  `];
}
if (!customElements.get("tars-duo")) customElements.define("tars-duo", TarsDuo);
declare global { interface HTMLElementTagNameMap { "tars-duo": TarsDuo } }
