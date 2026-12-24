// Pairing with the Hue Bridge, as Home Assistant does it: "The bridge" in docs/moments.md.
import type { Connection } from "./sync";

/** How it went. "late": nobody pressed the button · "failed": no answer · "old": the round bridge can't do this · "busy": somebody
 *  else is pairing right now · "off": given up */
export type Paired = "paired" | "late" | "failed" | "old" | "busy" | "off";
export interface Pairing { done: Promise<Paired>; cancel(): void }
type News = { state: "waiting"; left: number } | { state: "paired" | "late" | "failed" };

/** Home Assistant says something every second. After this long without a word, the connection is gone. */
const SILENCE = 8000;

/** Waits for the button. `left` hears how many seconds remain. */
export function pair(link: Connection, left: (seconds: number) => void): Pairing {
  let end!: (how: Paired) => void, over = false, stop: (() => Promise<void>) | undefined, timer = 0;
  const done = new Promise<Paired>((r) => (end = r));
  const finish = (how: Paired) => {
    if (over) return;
    over = true; clearTimeout(timer); end(how);
    void stop?.().catch(() => {});
  };
  const listen = () => { clearTimeout(timer); timer = globalThis.setTimeout(() => finish("failed"), SILENCE) as unknown as number; };
  listen();
  // after a lost connection it must not begin again by itself: nobody may be standing at the bridge any more
  link.subscribeMessage<News>((e) => { if (over) return; if (e.state === "waiting") { listen(); left(e.left); } else finish(e.state); }, { type: "tars/hue/pair" }, { resubscribe: false }).then(
    (off) => { stop = off; if (over) void off().catch(() => {}); },
    (e: { code?: string }) => finish(e?.code === "old_bridge" ? "old" : e?.code === "busy" ? "busy" : "failed"),
  );
  return { done, cancel: () => finish("off") };
}
