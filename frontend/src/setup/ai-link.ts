// What the page about an AI asks of Home Assistant. Used by the settings, and by the home page for a proposal that waits.
import type { Connection, Sync } from "../core/sync";
import type { AiActions } from "./ai";

export function aiActions(link: () => Connection, sync: () => Sync): AiActions {
  const asks = (m: { type: string; [key: string]: unknown }) => link().sendMessagePromise(m).then(() => true, () => false);
  return {
    address: `${location.origin}/api/mcp/tars`,
    // an AI works on what Home Assistant has, so everything has to be there first
    text: async (copy) => ((await sync().settled()) ? (await link().sendMessagePromise<{ text: string }>({ type: "tars/ai", copy })).text : ""),
    open: async () => (await sync().settled()) && asks({ type: "tars/ai/open" }),
    close: () => asks({ type: "tars/ai/close" }),
    allow: (whole) => asks({ type: "tars/ai/allow", whole }),
    paste: async (text) => { await sync().settled(); return link().sendMessagePromise({ type: "tars/proposal/paste", text }); },
    accept: (proposal, parts, seal, label) => sync().accept(proposal, parts, seal, label),
    decline: (proposal) => asks({ type: "tars/proposal/decline", proposal }),
  };
}
