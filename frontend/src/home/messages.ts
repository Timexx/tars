// Messages: a card each, and the way to get rid of them.
import { css, html, nothing } from "lit";
import { dated, dayOf, hm } from "../core/clock";
import type { HomeMessage } from "../core/home";
import { icon, type IconName } from "../ui/icons";
import type { Ctx } from "./ctx";

const LOOK: Record<HomeMessage["level"], IconName> = { danger: "alert", urgent: "alert", normal: "bell", quiet: "bell" };
export const dismiss = (ctx: Ctx, ids: string[]) => Promise.all(ids.map((id) => ctx.ask({ type: "tars/home/dismiss", message_id: id }).catch(() => ctx.told(ctx.t("home.failed")))));
const when = (ctx: Ctx, at: string) => {
  return dayOf(at) === dayOf(ctx.now) ? hm(at, ctx.lang) : `${dated(at, ctx.lang, { weekday: "short" })} ${hm(at, ctx.lang)}`;
};
export const messageCard = (ctx: Ctx, m: HomeMessage, going: boolean, done: () => void) => html`<div class="msg ${m.level} ${going ? "going" : ""}" data-k=${`msg:${m.id}`}><span class="disc">${icon(LOOK[m.level])}</span><div class="t">${m.title ? html`<b>${m.title}</b>` : nothing}<p>${m.message}</p><small class="num">${when(ctx, m.at)}</small>
  ${m.report ? html`<button class="btn" @click=${() => ctx.go(`camera/${m.report}`)}>${ctx.t("home.look")}</button>` : nothing}</div>
  <button class="round" aria-label=${ctx.t("msg.dismiss")} @click=${done}>${icon("check", 18)}</button></div>`;
export const messageStyle = css`
  .msg { display: flex; align-items: flex-start; gap: 12px; padding: 14px 12px 14px 14px; border-radius: 22px; background: var(--card); box-shadow: var(--edge); } .msg .t { flex: 1; line-height: 1.35; padding-top: 2px; overflow-wrap: anywhere; } .msg b { display: block; font-weight: 500; } .msg small { display: block; margin-top: 3px; font-size: 12.5px; color: var(--dim); } .msg .btn { width: auto; min-height: 40px; margin-top: 10px; padding: 0 16px; } .msg .round { background: rgba(255, 255, 255, .08); }
  .msg.urgent, .msg.danger { background: var(--amber-bg); } .msg.urgent .disc { background: var(--amber-bg); color: var(--amber); } .msg.danger { background: var(--red-bg); } .msg.danger .disc { background: var(--red-bg); color: var(--red); }
`;
