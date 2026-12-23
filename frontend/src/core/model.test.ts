import { describe, expect, it } from "vitest";
import { inventory } from "../../preview/homes";
import { flow } from "./flow";
import { minuteAt, xOf } from "./ribbon";
import { DAY_START, PHASES, adopt, devicesIn, homeless, limits, movePhase, phaseAt, replay, suggest, type DayPlan, type Move, type Phase } from "./model";

describe("Hue is a step of its own in every home", () => {
  for (const home of ["house", "flat", "empty"] as const)
    it(`comes before the rooms: ${home}`, () => {
      const pages = flow(suggest(inventory(home, "en"), "en"), { page: "language", done: false });
      expect(pages.filter((p) => p === "hue")).toHaveLength(1);
      expect(pages.indexOf("hue")).toBe(pages.indexOf("rooms") - 1);
    });

  it("puts new lamps into the rooms that exist, without a second room", () => {
    const s = suggest(inventory("flat", "en"), "en"), inv = inventory("flat", "en", true), rooms = s.rooms.length;
    adopt(inv, s);
    expect(s.rooms).toHaveLength(rooms);
    expect(devicesIn(inv, s, "living_room").filter((d) => d.hue)).toHaveLength(2);
  });
  it("brings Hue rooms into a home without any", () => {
    const s = suggest(inventory("empty", "en"), "en"), inv = inventory("empty", "en", true);
    adopt(inv, s);
    expect(s.rooms.map((r) => r.name)).toEqual(["Living room", "Kitchen", "Bedroom"]);
    expect(homeless(inv, s).some((d) => d.hue)).toBe(false);
  });
  it("leaves alone what the person arranged", () => {
    const s = suggest(inventory("flat", "en"), "en"), inv = inventory("flat", "en", true);
    s.devices.desk_lamp = { room: "kitchen", name: "Mine" };
    s.rooms[0].name = "Lounge";
    adopt(inv, s);
    adopt(inv, s);
    expect(s.devices.desk_lamp).toEqual({ room: "kitchen", name: "Mine" });
    expect(s.rooms[0].name).toBe("Lounge");
  });
});

describe("the times of the day", () => {
  const { work, free } = suggest(inventory("house", "en"), "en").house.plan;
  const sorted = (p: DayPlan) => PHASES.every((k, i) => i === 0 || p[k] > p[PHASES[i - 1]]) && p.early >= DAY_START && p.night < DAY_START + 1440;
  const to = (phase: Phase, at: number): Move => ({ phase, to: at });

  it("starts with days off like workdays", () => expect(free).toEqual(work));
  it("comes back to exactly the same day after pushing a time through all others", () => {
    for (const p of PHASES) for (const far of [0, 9999]) {
      expect(replay(work, [to(p, far)])).not.toEqual(work);
      expect(replay(work, [to(p, work[p])])).toEqual(work);
    }
  });
  it("lets neighbours return even when another time was touched in between", () => {
    expect(replay(work, [to("waking", 900), to("night", 1500)]).day).toBeGreaterThan(work.day);
    expect(replay(work, [to("night", 1500), to("waking", work.waking)])).toEqual({ ...work, night: 1500 });
  });
  it("never breaks the order, whatever is moved where", () => {
    for (const a of PHASES) for (const b of PHASES) for (let x = 0; x <= 1800; x += 95) for (let y = 0; y <= 1800; y += 95)
      if (!sorted(replay(work, [to(a, x), to(b, y), to(a, y)]))) throw new Error(`${a} ${x}, ${b} ${y}`);
  });
  it("moves only what is in the way", () => {
    expect(movePhase(work, to("evening", work.evening + 30))).toEqual({ ...work, evening: work.evening + 30 });
    expect(movePhase(work, to("waking", work.waking - 15))).toEqual({ ...work, waking: work.waking - 15 });
  });
  it("reaches both ends step by step", () => {
    for (const p of PHASES) {
      let at = work[p];
      for (let i = 0; i < 200; i++) at = replay(work, [to(p, at + 15)])[p];
      expect(at).toBe(limits(p)[1]);
      for (let i = 0; i < 200; i++) at = replay(work, [to(p, at - 15)])[p];
      expect(at).toBe(limits(p)[0]);
    }
  });
  it("lets the time before go on where one is left out", () => {
    expect(phaseAt(work, work.active)).toBe("active");
    expect(phaseAt(work, work.active, ["active"])).toBe("waking");
    expect(phaseAt(work, work.early, ["early"])).toBe("night");
    expect(phaseAt(work, work.night + 60, ["night"])).toBe("winddown");
    expect(phaseAt(work, DAY_START, ["night"])).toBe("winddown");
    expect(phaseAt(work, DAY_START, ["night", "winddown"])).toBe("evening");
  });
  it("draws every minute where it is found again", () => {
    for (let m = DAY_START; m <= DAY_START + 1440; m += 5) expect(minuteAt(xOf(m))).toBeCloseTo(m, 6);
    expect([xOf(DAY_START), xOf(DAY_START + 1440), minuteAt(-1), minuteAt(2)]).toEqual([0, 1, DAY_START, DAY_START + 1440]);
  });
});
