// <tars-offer>: what an AI suggests, on the home page of those who decide. In a few words, with a yes, and the whole of it one
// tap away. The yes names exactly the result that is shown here, as on the page in the settings.
import { LitElement, css, html, nothing } from "lit";
import { brief, careful } from "../core/brief";
import { moves, review, type Part, type Proposal } from "../core/review";
import type { Store } from "../core/store";
import type { AiActions } from "../setup/ai";
import { icon, type IconName } from "../ui/icons";
import { haptic, motion } from "../ui/motion";
import { style } from "../ui/style";
import type { Ctx } from "./ctx";

/** The settings with the proposal that waits, as Home Assistant has them. Only administrators get them. */
export interface Desk { store: Store; ai: AiActions; settled(): Promise<unknown>; close(): void }
export const PART_ICON: Record<Part, IconName> = { rooms: "home", day: "clock", features: "grid", moments: "moment", page: "palette" };

/** Fetches them only while a proposal waits, and keeps them as long as somebody may still take back their yes. */
export class Offers {
  now?: Desk;
  /** somebody here has just answered */
  answered: "" | "yes" | "no" = "";
  private opening = false;
  private gone = false;
  private timer?: ReturnType<typeof setTimeout>;
  private later = 0;
  constructor(private readonly draw: () => void) {}
  follow(waits: boolean, open?: () => Promise<Desk>) {
    this.gone = false;
    if (waits && open && !this.now && !this.opening && Date.now() > this.later) {
      this.opening = true;
      // as long as it can't be fetched, the page leads to the settings instead
      open().then((d) => this.take(d), () => { this.later = Date.now() + 5000; }).finally(() => { this.opening = false; });
    }
    if (!waits && this.now && !this.answered) this.drop();
  }
  private take(d: Desk) {
    if (this.gone) { d.close(); return; }
    const { accept, decline } = d.ai;
    this.now = { ...d, ai: { ...d.ai,
      accept: async (...a) => { this.answered = "yes"; const how = await accept(...a).catch(() => "failed" as const); if (how !== "ok") this.answered = ""; return how; },
      decline: async (p) => { this.answered = "no"; const ok = await decline(p).catch(() => false); if (!ok) this.answered = ""; return ok; },
    } };
    d.store.addEventListener("change", this.draw); this.draw();
  }
  /** It is saved. For a while there is a way back. */
  undoable(): () => void {
    const d = this.now!;
    clearTimeout(this.timer); this.timer = setTimeout(() => this.drop(), 9000);
    return () => { clearTimeout(this.timer); d.store.undo(); void d.settled().finally(() => this.drop()); };
  }
  drop() {
    clearTimeout(this.timer); const d = this.now;
    this.now = undefined; this.answered = "";
    if (d) { d.store.removeEventListener("change", this.draw); d.close(); }
  }
  leave() { this.gone = true; this.drop(); }
}

export class TarsOffer extends LitElement {
  static properties = { ctx: { attribute: false }, proposal: { attribute: false }, _busy: { state: true }, _told: { state: true } };
  ctx!: Ctx;
  proposal!: Proposal;
  private _busy = false;
  private _told = "";
  private async yes(p: Proposal) {
    const { desk, t, said } = this.ctx;
    this._busy = true; this._told = "";
    const how = await desk!.ai.accept(p.id, p.parts, p.seal!, t("review.done"));
    this._busy = false;
    if (how === "ok") { haptic(this, "success"); said!(); } else { haptic(this, "failure"); this._told = t(how === "changed" ? "review.moved" : "review.failed"); }
  }
  render() {
    const { desk, t, offer } = this.ctx, p = this.proposal, store = desk!.store, s = p.settings;
    const r = s ? review(store.inv, store.s, s, p.scenes) : undefined, room = (id: string) => (s?.rooms.find((x) => x.id === id) ?? store.s.rooms.find((x) => x.id === id))?.name;
    const lines = r ? brief(r, room, t) : [], look = !r || careful(r), fits = !!r && !!p.seal && moves(r);
    return html`<section class="card of"><button class="all" @click=${offer}><span class="disc on">${icon("ai")}</span><span class="t"><h2>${t("review.title")}</h2>${p.say ? html`<p class="quote">${t("review.said", p.say)}</p>` : nothing}</span>${icon("chevron", 18)}</button>
      ${fits ? html`<ul>${lines.map((l) => html`<li>${icon(PART_ICON[l.part], 18)}<span><b>${t(`review.part.${l.part}`)}</b><small>${l.text}</small></span></li>`)}</ul>` : html`<p class="note">${t(r && !r.unseen.length ? "review.nothing" : r ? "review.strange" : "review.old")}</p>`}
      ${this._told ? html`<p class="hint" role="status">${icon("alert")}<span>${this._told}</span></p>` : nothing}
      ${fits && look ? html`<p class="note">${t("offer.careful")}</p>` : nothing}
      <div class="two"><button class="btn ${fits && !look ? "" : "pri"}" ?disabled=${this._busy} @click=${offer}>${t("offer.look")}</button>${fits && !look ? html`<button class="btn pri" ?disabled=${this._busy} @click=${() => void this.yes(p)}>${this._busy ? html`<i class="spin"></i>` : nothing}${t("review.accept")}</button>` : nothing}</div></section>`;
  }
  static styles = [style, motion, css`
    :host { display: block; container-type: inline-size; }
    .of { display: grid; gap: 14px; padding: 16px; background: linear-gradient(115deg, rgba(255, 183, 101, .2), rgba(255, 170, 90, .06) 62%), var(--card); box-shadow: var(--edge), 0 0 34px rgba(255, 178, 104, .1); }
    .all { display: flex; align-items: flex-start; gap: 12px; text-align: left; } .all .t { flex: 1; min-width: 0; display: grid; gap: 4px; padding-top: 7px; } .all > svg { margin-top: 10px; opacity: .6; } h2 { font-size: 17px; font-weight: 500; letter-spacing: -.01em; line-height: 1.25; }
    .quote { display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; font-size: 14px; line-height: 1.4; color: var(--dim); overflow-wrap: anywhere; }
    ul { display: grid; gap: 8px; margin: 0; padding: 0; list-style: none; } @container (min-width: 560px) { ul { grid-template-columns: 1fr 1fr; } li:last-child:nth-child(odd) { grid-column: 1 / -1; } } li { display: flex; gap: 11px; padding: 11px 13px; border-radius: 16px; background: var(--row); line-height: 1.3; } li svg { flex: none; margin-top: 1px; color: var(--warm); } li b { display: block; font-size: 14px; font-weight: 500; } li small { display: block; margin-top: 2px; font-size: 13px; color: var(--dim); overflow-wrap: anywhere; }
    .two { display: flex; gap: 8px; } .two .btn { flex: 1; } @container (min-width: 620px) { .two { justify-content: flex-end; } .two .btn { flex: 0 1 220px; } }
  `];
}
customElements.define("tars-offer", TarsOffer);
