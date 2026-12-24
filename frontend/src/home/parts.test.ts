import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Hand } from "../core/hand";
import type { Home, HomeDevice, HomeMoment, HomeRoom } from "../core/home";
import type { Ent, States } from "../core/live";
import type { Ctx } from "./ctx";
import { began, isLit, momentIcon, momentLamps, switchRooms, toggleRoom } from "./parts";

const ent = (entity_id: string, state: string): Ent => ({ entity_id, state, attributes: {}, last_changed: "", last_updated: "" });
const lamp = (id: string, room = "living"): HomeDevice => ({ id, name: id, kind: "light", room, light: true, entities: { main: `light.${id}` } });
const room = (id: string): HomeRoom => ({ id, name: id, icon: "mdi:sofa", groups: [], scenes: [], automatic: false, tones: [] });
const arrive: HomeMoment = { id: "arrive", name: "Arriving", icon: "arrive", room: "living", plays: "room", on: { low: 0, mid: 400 }, off: { mid: 0, high: 0, low: 1000 } };
const DEVICES = [lamp("low"), lamp("mid"), lamp("high"), lamp("extra"), lamp("sink", "kitchen")];

/** A room with a moment for its light, and one without. `on`: the lamps that are lit. */
function setup(on: string[] = [], moments: HomeMoment[] = [arrive]) {
  const states: States = Object.fromEntries(DEVICES.map((d) => [d.entities.main, ent(d.entities.main, on.includes(d.id) ? "on" : "off")]));
  const sent: [string, string[]][] = [], asked: unknown[] = [], broken = { call: false, ask: false }, failed = vi.fn(), told = vi.fn();
  const hand = new Hand(async (domain, name, _, ids) => { sent.push([`${domain}.${name}`, ids]); if (broken.call) throw new Error("no"); }, () => {}, failed);
  const home = { rooms: [room("living"), room("kitchen")], devices: DEVICES, moments, light: { level: 50, kelvin: 2700 } } as unknown as Home;
  const ctx = (): Ctx => ({ home, hand, states: hand.over(states), t: ((k: string) => k) as Ctx["t"], told, ask: async (m: unknown) => { asked.push(m); if (broken.ask) throw new Error("no"); return null as never; } }) as unknown as Ctx;
  const shown = () => DEVICES.filter((d) => ctx().states[d.entities.main]!.state === "on").map((d) => d.id);
  return { hand, home, ctx, sent, asked, broken, failed, told, shown };
}
const later = (ms = 0) => vi.advanceTimersByTimeAsync(ms);
beforeEach(() => { vi.useFakeTimers({ now: 1_000_000 }); vi.stubGlobal("window", globalThis); });
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

describe("the switch of a room with a light moment", () => {
  it("asks for the moment instead of switching lamps, and the screen plays the same order", async () => {
    const s = setup();
    const done = switchRooms(s.ctx(), DEVICES.slice(0, 4), true);
    expect(s.shown()).toEqual(["low"]);
    expect(isLit(s.ctx(), DEVICES[1])).toBe(true); // the switch is there at once
    expect([await done, s.asked, s.sent]).toEqual([true, [{ type: "tars/home/moment", room: "living", on: true }], []]);
    await later(400);
    expect(s.shown()).toEqual(["low", "mid"]);
  });
  it("goes off the way of the moment, and what the moment does not know of goes off as usual", async () => {
    const s = setup(["low", "mid", "extra"]);
    toggleRoom(s.ctx(), s.home.rooms[0]);
    expect(s.shown()).toEqual(["low"]); // its way off begins with the others
    expect([isLit(s.ctx(), DEVICES[0]), s.sent]).toEqual([false, [["light.turn_off", ["light.extra"]]]]);
    await later(1000);
    expect([s.shown(), s.asked]).toEqual([[], [{ type: "tars/home/moment", room: "living", on: false }]]);
    expect(s.told).toHaveBeenCalledWith("room.off.done", expect.any(Function));
  });
  it("switches the lamps the old way if asking fails, and says nothing of it", async () => {
    const s = setup();
    s.broken.ask = true;
    expect(await switchRooms(s.ctx(), DEVICES.slice(0, 4), true)).toBe(true);
    expect(s.sent).toEqual([["light.turn_on", ["light.low", "light.mid", "light.high", "light.extra"]]]);
    expect([s.shown().length, s.hand.coming("light.mid"), s.failed.mock.calls.length]).toEqual([4, undefined, 0]);
  });
  it("says so only if the old way fails as well", async () => {
    const s = setup(["low", "mid"]);
    s.broken.ask = s.broken.call = true;
    expect(await switchRooms(s.ctx(), DEVICES.slice(0, 2), false)).toBe(false);
    expect([s.failed.mock.calls.length, s.shown()]).toEqual([1, ["low", "mid"]]);
  });
  it("leaves rooms without one as they were", async () => {
    const s = setup(["low", "sink"]);
    await switchRooms(s.ctx(), [DEVICES[0], DEVICES[4]], false);
    expect([s.asked, s.sent]).toEqual([[{ type: "tars/home/moment", room: "living", on: false }], [["light.turn_off", ["light.sink"]]]]);
    const plain = setup([], []);
    await switchRooms(plain.ctx(), DEVICES.slice(0, 4), true);
    expect([plain.asked, plain.sent.length]).toEqual([[], 1]);
  });
});

describe("light moments", () => {
  it("know their lamps", () => {
    expect(momentLamps(setup().home, arrive).map((d) => d.id)).toEqual(["low", "mid", "high"]);
  });
  it("show their icon, and the one for moments if they name none that is there", () => {
    const drawn = (name: string) => JSON.stringify(momentIcon(name).values);
    expect(drawn("film")).not.toBe(drawn("moment"));
    expect(drawn("nothing_like_it")).toBe(drawn("moment"));
  });
  it("keep the time at which the page first heard of a run", async () => {
    const m = { ...arrive, until: "2026-01-06T19:00:00.000Z" }, first = began(m);
    await later(5000);
    expect([began(m), began({ ...m, until: "2026-01-06T20:00:00.000Z" })]).toEqual([first, first + 5000]);
  });
});
