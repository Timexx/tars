// Messages: a card each, and the way to get rid of them.
import { css, html, nothing } from "lit";
import type { HomeMessage } from "../core/home";
import { icon, type IconName } from "../ui/icons";
import type { Ctx } from "./ctx";
import { hm } from "./parts";

const LOOK: Record<HomeMessage["level"], IconName> = { danger: "alert", urgent: "alert", normal: "bell", quiet: "bell" };
export const dismiss = (ctx: Ctx, ids: string[]) => Promise.all(ids.map((id) => ctx.ask({ type: "tars/home/dismiss", message_id: id }).catch(() => ctx.told(ctx.t("home.failed")))));
const when = (ctx: Ctx, at: string) => {
  const d = new Date(at), same = d.toDateString() === ctx.now.toDateString();
  return same ? hm(d, ctx.lang) : `${d.toLocaleDateString(ctx.lang === "de" ? "de-DE" : "en-GB", { weekday: "short" })} ${hm(d, ctx.lang)}`;
};
export const messageCard = (ctx: Ctx, m: HomeMessage, going: boolean, done: () => void) => html`<div class="msg ${m.level} ${going ? "going" : ""}" data-k=${`msg:${m.id}`}><span class="disc">${icon(LOOK[m.level])}</span><div class="t">${m.title ? html`<b>${m.title}</b>` : nothing}<p>${m.message}</p><small class="num">${when(ctx, m.at)}</small></div>
  <button class="round" aria-label=${ctx.t("msg.dismiss")} @click=${done}>${icon("check", 20)}</button></div>`;
export const messageStyle = css`
  .msg { display: flex; align-items: flex-start; gap: 12px; padding: 14px 12px 14px 14px; border-radius: 22px; background: var(--card); box-shadow: var(--edge); } .msg .t { flex: 1; line-height: 1.35; padding-top: 2px; overflow-wrap: anywhere; } .msg b { display: block; font-weight: 500; } .msg small { display: block; margin-top: 3px; font-size: 14px; color: var(--dim); } .msg .round { background: rgba(255, 255, 255, .08); }
  .msg.urgent, .msg.danger { background: var(--amber-bg); } .msg.urgent .disc { background: var(--amber-bg); color: var(--amber); } .msg.danger { background: var(--red-bg); } .msg.danger .disc { background: var(--red-bg); color: var(--red); }
`;
