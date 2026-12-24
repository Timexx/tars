import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { pair } from "./bridge";
import type { Connection } from "./sync";

/** A connection with one subscription that the test speaks through. */
function link(refuse?: string) {
  const off = vi.fn(async () => {}), asked: unknown[][] = [];
  let hear: (e: unknown) => void = () => {};
  const connection = { subscribeMessage: (callback: (e: unknown) => void, ...rest: unknown[]) => { hear = callback; asked.push(rest); return refuse ? Promise.reject({ code: refuse }) : Promise.resolve(off); } } as unknown as Connection;
  return { connection, off, asked, say: (e: unknown) => hear(e) };
}

describe("pairing with the bridge", () => {
  beforeEach(() => { vi.useFakeTimers(); });
  afterEach(() => { vi.useRealTimers(); });
  it("counts down, and is done when the button was pressed", async () => {
    const l = link(), left: number[] = [], p = pair(l.connection, (s) => left.push(s));
    l.say({ state: "waiting", left: 30 }); l.say({ state: "waiting", left: 29 }); l.say({ state: "paired" }); l.say({ state: "waiting", left: 28 });
    expect(await p.done).toBe("paired"); await vi.advanceTimersByTimeAsync(0);
    expect(left).toEqual([30, 29]); expect(l.off).toHaveBeenCalledTimes(1);
    expect(l.asked).toEqual([[{ type: "tars/hue/pair" }, { resubscribe: false }]]);
  });
  it("tells why it did not work", async () => {
    for (const [code, how] of [["old_bridge", "old"], ["busy", "busy"], ["no_bridge", "failed"], ["unknown_error", "failed"]]) expect(await pair(link(code).connection, () => {}).done).toBe(how);
    const l = link(), p = pair(l.connection, () => {}); l.say({ state: "late" }); expect(await p.done).toBe("late");
  });
  it("gives up when asked to, even before Home Assistant has answered", async () => {
    const l = link(), p = pair(l.connection, () => {}); p.cancel();
    expect(await p.done).toBe("off"); await vi.advanceTimersByTimeAsync(0); expect(l.off).toHaveBeenCalledTimes(1);
  });
  it("does not wait for a connection that is gone", async () => {
    const l = link(), p = pair(l.connection, () => {}); await vi.advanceTimersByTimeAsync(5000); l.say({ state: "waiting", left: 25 }); await vi.advanceTimersByTimeAsync(7000);
    let how = ""; void p.done.then((x) => (how = x)); await vi.advanceTimersByTimeAsync(0); expect(how).toBe(""); await vi.advanceTimersByTimeAsync(1500); expect(how).toBe("failed");
  });
});
