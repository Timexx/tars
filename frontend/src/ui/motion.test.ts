import { beforeAll, describe, expect, it, vi } from "vitest";
import { Lasting, flow, glow } from "./motion";

beforeAll(() => { vi.stubGlobal("matchMedia", () => ({ matches: false })); });

describe("flow", () => {
  const places = (s: string) => s.split(";").map((x) => x.slice(x.indexOf(":") + 1));
  it("puts one colour everywhere", () => { expect(places(flow("a", ["red", "red"]))).toEqual(Array(5).fill("red")); });
  it("begins with the first and ends with the last", () => {
    for (const n of [2, 3, 5, 7, 12]) {
      const colors = Array.from({ length: n }, (_, i) => `rgb(${i} 0 0)`), p = places(flow("b", colors));
      expect(p).toHaveLength(5); expect(p[0]).toBe(colors[0]); expect(p[4]).toBe(colors[n - 1]);
    }
  });
  it("mixes between two", () => { expect(places(flow("c", ["red", "blue"]))[2]).toBe("color-mix(in oklab, blue 50%, red)"); });
  it("remembers what a light was, each for itself", () => {
    const on = flow("d", ["red"]);
    expect(flow("d", [])).toBe(on); expect(flow("never seen", [])).toBe("");
  });
});

it("a glow falls off without an edge", () => {
  const shares = [...glow("--x").cssText.matchAll(/var\(--x\) (\d+)%/g)].map((m) => +m[1]);
  expect(shares[0]).toBe(100); expect(shares.at(-1)).toBe(0);
  const steps = shares.slice(1).map((s, i) => shares[i] - s);
  expect(steps.every((s) => s >= 0)).toBe(true);
  // flat where it begins and where it ends
  expect(Math.max(steps[0], steps.at(-1)!)).toBeLessThan(Math.max(...steps) / 3);
});

describe("Lasting", () => {
  const make = (stay: number) => {
    const at = { now: 1000 }, host = { addController: vi.fn(), requestUpdate: vi.fn() }, list = new Lasting<{ id: string }>(host, stay, () => at.now);
    const of = (...ids: string[]) => list.of(ids.map((id) => ({ id }))).map((x) => x.item.id + (x.going ? "!" : "")).join(" ");
    return { at, host, list, of };
  };
  it("keeps who left for a moment, then lets them fade, then lets them go", () => {
    const { at, of } = make(3000);
    expect(of("a", "b")).toBe("a b");
    expect(of("b")).toBe("a b");
    at.now += 2999; expect(of("b")).toBe("a b");
    at.now += 1; expect(of("b")).toBe("a! b");
    at.now += 279; expect(of("b")).toBe("a! b");
    at.now += 1; expect(of("b")).toBe("b");
  });
  it("whoever comes back stays, in the same place", () => {
    const { at, of } = make(3000);
    of("a", "b"); of("b"); at.now += 3100;
    expect(of("b")).toBe("a! b"); expect(of("a", "b")).toBe("a b");
    at.now += 9000; expect(of("a", "b")).toBe("a b");
  });
  it("asks to be drawn again when something is due", () => {
    vi.useFakeTimers();
    const { at, host, of, list } = make(0);
    of("a"); of(); expect(host.requestUpdate).not.toHaveBeenCalled();
    vi.advanceTimersByTime(290); expect(host.requestUpdate).toHaveBeenCalledTimes(1);
    at.now += 290; expect(of()).toBe("");
    of("a"); of(); list.hostDisconnected(); vi.advanceTimersByTime(1000);
    expect(host.requestUpdate).toHaveBeenCalledTimes(1);
    vi.useRealTimers();
  });
  it("knows the newest of what it shows", () => {
    const { list } = make(0);
    list.of([{ id: "a", text: "old" } as { id: string }]);
    expect(list.of([{ id: "a", text: "new" } as { id: string }])[0].item).toMatchObject({ text: "new" });
  });
});
