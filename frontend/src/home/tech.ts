// <tars-tech>: what needs somebody, doors and windows, sockets and other devices, batteries, and the way to the settings.
import { LitElement, css, html, nothing, type TemplateResult } from "lit";
import { roomNamed, type HomeDevice } from "../core/home";
import { LOW, busy, lost, weak } from "../core/live";
import { icon, type IconName } from "../ui/icons";
import { motion } from "../ui/motion";
import { style } from "../ui/style";
import { camerasSection, sectionStyle } from "./camera";
import type { Ctx } from "./ctx";
import { extrasAt } from "./extras";
import { gone, powerOf, stateWords, switchPlug, watts, when } from "./device";
import { grid, percent } from "./parts";

/** how many unreachable devices and batteries are shown before unfolding */
const LOST = 5, BATTERIES = 4, LONG = 30 * 60_000;

export class TarsTech extends LitElement {
  static properties = { ctx: { attribute: false }, _lost: { state: true }, _batteries: { state: true } };
  ctx!: Ctx;
  private _lost = false;
  private _batteries = false;

  private text(d: HomeDevice, words: string) {
    return html`<span class="t"><b>${d.name}</b><small class="num">${[roomNamed(this.ctx.home, d.room), words].filter(Boolean).join(" · ")}</small></span>`;
  }
  private row(d: HomeDevice, name: IconName, tint: "" | "on" | "amber", words: string, end: TemplateResult | typeof nothing = nothing) {
    return html`<button class="r" @click=${() => this.ctx.show(d.id)}><span class="disc ${tint}">${icon(name)}</span>${this.text(d, words)}${end}</button>`;
  }
  private section(title: string, rows: unknown[], after: TemplateResult | typeof nothing = nothing) {
    return rows.length ? html`<section><h2 class="lab">${title}</h2><div class="grid">${rows}</div>${after}</section>` : nothing;
  }
  private needs() {
    const { home, states, t } = this.ctx, away = lost(home, states), empty = weak(home, states).filter((w) => w.left <= LOW && !away.includes(w.d));
    if (!away.length && !empty.length) return html`<p class="fine">${icon("check")}<span>${t("tech.reach.ok")}</span></p>`;
    const shown = this._lost ? away : away.slice(0, LOST);
    return this.section(t("tech.needs"), [
      ...shown.map((d) => this.row(d, d.light ? "light" : d.kind, "amber", t("tech.lost"))),
      ...empty.map(({ d, left }) => this.row(d, "battery", "amber", t("tech.weak", percent(Math.round(left))))),
    ], away.length > shown.length ? html`<button class="chip more" @click=${() => (this._lost = true)}>${t("tech.more", away.length - shown.length)}</button>` : nothing);
  }
  private openings() {
    const { home, states, t, now } = this.ctx;
    const rows = home.devices.filter((d) => d.kind === "contact").map((d) => { const e = states[d.entities.main]; return { d, e, open: e?.state === "on", since: e ? Date.parse(e.last_changed) : 0 }; })
      // open ones first, the longest at the top
      .sort((a, b) => +b.open - +a.open || (a.open ? a.since - b.since : 0));
    return this.section(t("tech.openings"), rows.map(({ d, e, open, since }) =>
      this.row(d, "contact", open && now.getTime() - since > LONG ? "amber" : "", gone(e) ? t("tech.lost") : open ? t("tech.since", when(this.ctx, since)) : t("tech.closed"))));
  }
  private others() {
    const { home, states, t, lang } = this.ctx;
    const list = home.devices.filter((d) => !d.light && (d.kind === "plug" || d.kind === "media" || d.kind === "vacuum"));
    return this.section(t("tech.others"), list.map((d) => {
      const e = states[d.entities.main];
      if (d.kind !== "plug") {
        const title = d.kind === "media" && e?.state === "playing" ? (e.attributes.media_title as string | undefined) : undefined;
        return this.row(d, d.kind, busy(d, states) ? "on" : "", [stateWords(this.ctx, d), title].filter(Boolean).join(" · "), html`<span class="go">${icon("chevron", 18)}</span>`);
      }
      const on = e?.state === "on", power = powerOf(this.ctx, d);
      return html`<div class="r plug"><button class="open" @click=${() => this.ctx.show(d.id)}><span class="disc ${on ? "on" : ""}">${icon("plug")}</span>${this.text(d, gone(e) ? t("tech.lost") : power === undefined ? "" : watts(lang, power))}</button>
        <button class="swb" role="switch" aria-checked=${on} aria-label=${d.name} ?disabled=${gone(e)} @click=${() => void switchPlug(this.ctx, d, !on)}><i class="sw"></i></button></div>`;
    }));
  }
  private batteries() {
    const { home, states, t } = this.ctx, all = weak(home, states).filter((w) => w.left > LOW), shown = this._batteries ? all : all.slice(0, BATTERIES);
    return this.section(t("tech.battery"), shown.map(({ d, left }) => this.row(d, "battery", left <= LOW ? "amber" : "", "", html`<span class="left num">${percent(Math.round(left))}</span>`)),
      all.length > shown.length ? html`<button class="chip more" @click=${() => (this._batteries = true)}>${t("tech.all")}</button>` : nothing);
  }
  /** What extras have noticed. */
  private warnings() {
    const warn = this.ctx.extras?.data.warn ?? [];
    return warn.length ? html`<section><div class="grid">${warn.map((w) => html`<div class="r"><span class="disc amber">${icon("alert")}</span><span class="t"><b>${w.text}</b><small>${w.extra}</small></span></div>`)}</div></section>` : nothing;
  }
  render() {
    const { home, t, settings } = this.ctx;
    return html`<div class="wrap cascade">${extrasAt(this.ctx, "tech", true)}${camerasSection(this.ctx)}
      ${home.devices.length ? html`${this.warnings()}${this.needs()}${this.openings()}${this.others()}${this.batteries()}` : html`<div class="none"><h2>${t("tech.empty.title")}</h2><p class="note">${t("tech.empty.lead")}</p></div>`}
      ${extrasAt(this.ctx, "tech", false)}${settings ? html`<div class="grid"><button class="r settings" @click=${() => settings()}><span class="disc">${icon("cog")}</span><span class="t"><b>${t("settings.title")}</b><small>${t("settings.sub")}</small></span><span class="go">${icon("chevron", 18)}</span></button></div>` : nothing}</div>`;
  }
  static styles = [style, grid, motion, sectionStyle, css`
    :host { display: block; } .wrap { display: grid; gap: 26px; } .wrap .lab { margin-bottom: 12px; } .camhead { margin-bottom: 8px; } .wrap .camhead .lab { margin: 0; } section > .hint { margin-bottom: 10px; } .none h2 { font-size: 20px; font-weight: 450; margin-bottom: 6px; }
    .fine { display: flex; align-items: center; gap: 10px; min-height: 40px; color: var(--green); }
    .disc.amber { background: var(--amber-bg); color: var(--amber); }
    .more { margin-top: 10px; } .go { color: var(--dim); } .left { color: var(--dim); flex: none; }
    .grid > .r { background: var(--card); box-shadow: var(--edge); border-radius: 20px; } .plug { padding-right: 6px; } .open { flex: 1; display: flex; align-items: center; gap: 12px; align-self: stretch; }
    .swb { display: grid; place-items: center; width: 56px; height: 40px; border-radius: 18px; flex: none; } .swb:disabled { opacity: .4; cursor: default; } .swb .sw { display: block; }
    .settings { min-height: 68px; }
  `];
}
if (!customElements.get("tars-tech")) customElements.define("tars-tech", TarsTech);
declare global { interface HTMLElementTagNameMap { "tars-tech": TarsTech } }
