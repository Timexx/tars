// Messages: a card each, and the way to get rid of them.
import { css, html, nothing } from "lit";
import { dated, dayOf, hm } from "../core/clock";
import type { HomeMessage } from "../core/home";
import { icon, type IconName } from "../ui/icons";
import type { Ctx } from "./ctx";

const LOOK: Record<HomeMessage["level"], IconName> = { danger: "alert", urgent: "alert", normal: "bell", quiet: "bell" };
export const dismiss = (ctx: Ctx, ids: string[]) => Promise.all(ids.map((id) => ctx.ask({ type: "tars/home/dismiss", message_id: id }).catch(() => ctx.told(ctx.t("home.failed")))));
/** A page of TARS, of Home Assistant, or one on the internet. */
function openPage(ctx: Ctx, address: string) {
  const ours = /^\/tars(?:\/([^?#]*))?$/.exec(address);
  if (ours) ctx.go(ours[1] ?? "");
  else if (/^\/(?![/\\])/.test(address)) { history.pushState(null, "", address); window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } })); }
  else if (/^https?:\/\//.test(address)) window.open(address, "_blank", "noopener,noreferrer");
}
const answer = (ctx: Ctx, m: HomeMessage, button: number, done: () => void) => void ctx.ask({ type: "tars/home/press", message_id: m.id, button }).then(() => { ctx.told(ctx.t("msg.answered")); done(); }, () => ctx.told(ctx.t("msg.late")));
const when = (ctx: Ctx, at: string) => {
  return dayOf(at) === dayOf(ctx.now) ? hm(at, ctx.lang) : `${dated(at, ctx.lang, { weekday: "short" })} ${hm(at, ctx.lang)}`;
};
export const messageCard = (ctx: Ctx, m: HomeMessage, going: boolean, done: () => void) => html`<div class="msg ${m.level} ${going ? "going" : ""}" data-k=${`msg:${m.id}`}><span class="disc">${icon(LOOK[m.level])}</span><div class="t">${m.title ? html`<b>${m.title}</b>` : nothing}<p>${m.message}</p><small class="num">${when(ctx, m.at)}</small>
  ${m.report ? html`<button class="btn" @click=${() => ctx.go(`camera/${m.report}`)}>${ctx.t("home.look")}</button>` : nothing}${m.buttons?.length || m.open ? html`<div class="does">${m.buttons?.map((b, i) => html`<button class="btn ${i ? "" : "pri"}" @click=${() => answer(ctx, m, i, () => {})}>${b.title}</button>`)}${m.open ? html`<button class="btn" @click=${() => openPage(ctx, m.open!)}>${ctx.t("msg.open")}</button>` : nothing}</div>` : nothing}</div>
  <button class="round" aria-label=${ctx.t("msg.dismiss")} @click=${done}>${icon("check", 18)}</button></div>`;
export const messageStyle = css`
  .does { display: flex; flex-wrap: wrap; gap: 8px; } .does .btn:not(.pri) { background: rgba(255, 255, 255, .12); }
  .msg { display: flex; align-items: flex-start; gap: 12px; padding: 14px 12px 14px 14px; border-radius: 22px; background: var(--card); box-shadow: var(--edge); } .msg .t { flex: 1; line-height: 1.35; padding-top: 2px; overflow-wrap: anywhere; } .msg b { display: block; font-weight: 500; } .msg small { display: block; margin-top: 3px; font-size: 12.5px; color: var(--dim); } .msg .btn { width: auto; min-height: 40px; margin-top: 10px; padding: 0 16px; } .msg .round { background: rgba(255, 255, 255, .08); }
  .msg.urgent, .msg.danger { background: var(--amber-bg); } .msg.urgent .disc { background: var(--amber-bg); color: var(--amber); } .msg.danger { background: var(--red-bg); } .msg.danger .disc { background: var(--red-bg); color: var(--red); }
`;
