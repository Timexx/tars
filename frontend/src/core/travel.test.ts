import { beforeEach, describe, expect, it } from "vitest";
import { USUAL, hears, moves, place, sets, stops } from "./travel";

const at = (seconds: number) => 1_000_000 + seconds * 1000;
let n = 0, id = "";
beforeEach(() => { id = `cover.${n++}`; });
/** closed, the way, seconds left */
const now = (seconds: number, told: number, busy = true) => { const p = place(id, told, busy, at(seconds)); return [Math.round(p.closed), p.way, p.left]; };

describe("where a blind is", () => {
  it("is what it says itself, as long as nobody has sent it", () => {
    expect(now(0, 30)).toEqual([30, undefined, undefined]);
    expect(moves(id)).toBe(false);
  });
  it("is reckoned while it moves, also if it says from the beginning that it is there", () => {
    sets(id, 0, 100, 40, at(0));
    expect(now(0.5, 100)).toEqual([0, "down", 41]);
    expect(now(20.6, 100)).toEqual([50, "down", 20]);
    expect(now(40, 100)).toEqual([99, "down", 1]);
    expect(now(41, 100, false)).toEqual([100, undefined, undefined]);
    expect(moves(id)).toBe(false);
  });
  it("goes the other way from where it really is", () => {
    sets(id, 0, 100, 40, at(0));
    sets(id, 100, 20, 40, at(20.6));
    expect(now(21, 20)).toEqual([50, "up", 13]);
  });
  it("goes on in its way as long as it says that it moves", () => {
    sets(id, 0, 100, USUAL, at(0));
    expect(now(35, 100)).toEqual([100, "down", undefined]);
    expect(now(36, 100, false)).toEqual([100, undefined, undefined]);
    expect(now(200, 100)).toEqual([100, undefined, undefined]); // one that never stops saying so
  });
  it("believes one that tells where it is on the way", () => {
    sets(id, 0, 100, 20, at(0));
    expect(now(5, 0)[0]).toBe(22);
    expect(now(6, 10)).toEqual([10, "down", 18]);
    expect(now(15, 10)[0]).toBe(55);
  });
  it("stays where it was stopped until it knows better", () => {
    sets(id, 0, 100, 40, at(0));
    stops(id, 100, at(20.6));
    expect(now(21, 100)).toEqual([50, undefined, undefined]);
    expect(now(22, 48, false)).toEqual([48, undefined, undefined]);
    expect(moves(id)).toBe(false);
  });
  it("is the same for somebody who only hears of it", () => {
    hears(id, { from: 0, to: 100, seconds: 40, passed: 10.6 }, 100, at(0));
    expect(now(10, 100)).toEqual([50, "down", 20]);
    hears(id, undefined, 100, at(12));
    expect(now(12, 100, false)).toEqual([100, undefined, undefined]);
  });
  it("does not jump when the server says the same a moment later", () => {
    sets(id, 0, 100, 40, at(0));
    hears(id, undefined, 0, at(0.2)); // something else has changed at home
    expect(moves(id)).toBe(true);
    hears(id, { from: 0, to: 100, seconds: 40, passed: 0.1 }, 100, at(0.6));
    expect(now(20.6, 100)).toEqual([50, "down", 20]);
    hears(id, { from: 50, to: 50, seconds: 40, passed: 0, stopped: true }, 100, at(20.6));
    expect(now(21, 100)).toEqual([50, undefined, undefined]);
  });
  it("does not set off for where it is", () => { sets(id, 40, 40, 20, at(0)); expect(moves(id)).toBe(false); });
});
