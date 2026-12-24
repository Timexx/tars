import { describe, expect, it } from "vitest";
import { HOLD, Own } from "./own";
import type { Stay } from "./types";

const stay: Stay = {
  room: { id: "guest", name: "Guest room", icon: "mdi:bed" }, now: "2026-03-06T22:40:00+01:00", until: "2026-03-08T18:00:00+01:00",
  light: { on: false, level: 0, scene: null, colour: null },
  off: { on: true, at: "01:00", once: false, by: "" },
  wake: { on: false, at: "08:30", once: true, by: "", kind: "bright", lead: 20, lasts: { bright: 60, begin: 45 }, again: null, skip: false },
  waking: false, waking_until: null, rising: false, rooms: [{ id: "kitchen", name: "Kitchen", icon: "", on: false }, { id: "hall", name: "Hallway", icon: "", on: true }],
  helped: false, dead: false,
};

function fresh() {
  const clock = { now: 1000 };
  return { clock, own: new Own(() => clock.now) };
}

describe("what somebody did", () => {
  it("wins over the report for five seconds", () => {
    const { clock, own } = fresh();
    own.keep("light", { on: true, level: 45 });
    expect(own.over(stay).light).toMatchObject({ on: true, level: 45 });
    clock.now += HOLD - 1;
    expect(own.over(stay).light.on).toBe(true);
    clock.now += 1;
    expect(own.over(stay).light).toEqual(stay.light);
    expect(own.next()).toBeNull();
  });
  it("adds up, and the time begins again", () => {
    const { clock, own } = fresh();
    own.keep("light", { on: true, scene: "cosy", level: 45 });
    clock.now += 4000;
    own.keep("light", { level: 60 });
    clock.now += 4000;
    expect(own.over(stay).light).toMatchObject({ on: true, scene: "cosy", level: 60 });
    expect(own.next()).toBe(1000);
  });
  it("counts from when a late change leaves", () => {
    const { clock, own } = fresh();
    own.keep("off", { at: "23:00" });
    clock.now += 400;
    own.renew("off");
    clock.now += HOLD - 1;
    expect(own.over(stay).off.at).toBe("23:00");
    own.renew("light");
    expect(own.holds("light")).toBe(false);
  });
  it("is kept for each thing on its own", () => {
    const { clock, own } = fresh();
    own.keep("off", { on: false });
    clock.now += 3000;
    own.keep("room:kitchen", { on: true });
    own.keep("blind", { blind: "down" });
    own.keep("rest", { rest: "on" });
    const seen = own.over(stay);
    expect(seen.off).toMatchObject({ on: false, at: "01:00" });
    expect(seen.rooms.map((r) => r.on)).toEqual([true, true]);
    expect(seen).toMatchObject({ blind: "down", rest: "on" });
    clock.now += 2000;
    expect(own.holds("off")).toBe(false);
    expect(own.holds("room:kitchen")).toBe(true);
    expect(stay.rooms[0].on).toBe(false);
  });
  it("covers the alarm and the morning", () => {
    const { own } = fresh();
    own.keep("wake", { wake: { on: true, at: "07:00" } });
    own.keep("wake", { waking: false, wake: { again: "08:40" } });
    const seen = own.over({ ...stay, waking: true });
    expect(seen.waking).toBe(false);
    expect(seen.wake).toMatchObject({ on: true, at: "07:00", again: "08:40", lead: 20 });
  });
  it("leaves the rest alone", () => {
    const { own } = fresh();
    expect(own.over(stay)).toEqual(stay);
    expect("blind" in own.over(stay)).toBe(false);
  });
});
