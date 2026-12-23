import { describe, expect, it } from "vitest";
import { inventory } from "../../preview/homes";
import { flow } from "./flow";
import { minuteAt, xOf } from "./ribbon";
import {
  DAY_START, FEATURES, PHASES, adopt, canDecide, cover, devicesIn, homeless, keep, keptLamps, limits, movePhase, needsSecond, outcome, phaseAt, replay, rivals, suggest, takeOver,
  type DayPlan, type Found, type Move, type Phase, type Verdict,
} from "./model";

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

describe("what the home already does becomes the suggestion", () => {
  const inv = inventory("house", "en"), s = suggest(inv, "en");
  it("takes over times, minutes, lamps and quiet hours", () => {
    expect([s.house.plan.work.waking, s.house.plan.work.night, s.options.motion.minutes, s.messages.quiet.from]).toEqual([375, 1365, 4, 1335]);
    expect(s.features.wake).toBe(true);
    expect(s.options.wake).toEqual({ room: "bedroom", lamps: ["bedside_left", "bedside_right"] });
  });
  it("lets people sleep in where the alarm only rang on workdays", () => {
    expect(s.house.skip).toEqual({ work: [], free: ["waking"] });
    expect(s.house.freeOwn).toBe(false);
  });
  it("stays with what suits most people where nothing is found", () => {
    const plain = suggest(inventory("empty", "en"), "en");
    expect([plain.house.plan.work.waking, plain.house.plan.work.night, plain.options.motion.minutes, plain.features.wake]).toEqual([390, 1380, 3, false]);
  });
});

describe("replacing what already switches follows docs/takeover.md", () => {
  const inv = inventory("house", "en"), by = (id: string) => inv.found.find((f) => f.id === id)!;
  it("changes nothing without a yes", () => {
    const s = suggest(inv, "en");
    expect(s.others).toEqual({});
    expect(inv.found.map((f) => outcome(inv, s, f)).every((o) => o === "keep")).toBe(true);
  });
  it("switches on what is needed, and takes it back", () => {
    const s = suggest(inv, "en"), before = () => { const { others: _, ...rest } = s; return structuredClone(rest); };
    s.features.motion = false; s.options.motion.rooms = ["bathroom"];
    const was = before();
    takeOver(inv, s, by("hue_hallway"));
    expect(s.features.motion).toBe(true);
    expect(s.options.motion.rooms).toEqual(["bathroom", "hallway"]);
    expect(outcome(inv, s, by("hue_hallway"))).toBe("replace");
    keep(s, by("hue_hallway"));
    expect(before()).toEqual(was);
  });
  it("leaves it on when TARS stops doing the same later", () => {
    const s = suggest(inv, "en");
    takeOver(inv, s, by("hue_hallway")); takeOver(inv, s, by("wake_up"));
    s.features.motion = false; s.house.skip.work = ["waking"];
    expect([outcome(inv, s, by("hue_hallway")), outcome(inv, s, by("wake_up"))]).toEqual(["waiting", "waiting"]);
    expect(keptLamps(inv, s).has("hallway_ceiling")).toBe(true);
  });
  it("asks twice where more would stop or nobody would do it any more", () => {
    const s = suggest(inv, "en");
    expect(inv.found.filter((f) => canDecide(f) && needsSecond(inv, s, f)).map((f) => f.id)).toEqual(["good_night", "coming_home", "weather"]);
    s.house.skip.work = ["waking"];
    expect(needsSecond(inv, s, by("wake_up"))).toBe(true);
  });
  it("leaves alone the lamps the person names", () => {
    const s = suggest(inv, "en");
    s.others.weather = { do: "keep", lamps: ["arc_lamp"] };
    expect(["living_spot_1", "arc_lamp"].every((id) => keptLamps(inv, s).has(id))).toBe(true);
  });
  it("keeps its promises with thousands of random homes", () => {
    let seed = 7; const rnd = (n: number) => (seed = (seed * 48271) % 2147483647) % n, some = <T,>(list: readonly T[]) => list[rnd(list.length)];
    const verdicts: Verdict[] = ["clash", "more", "unsure", "hand", "safety", "off", "other"], lamps = inv.devices.filter((d) => d.kind === "light").map((d) => d.id);
    for (let i = 0; i < 4000; i++) {
      const found: Found[] = Array.from({ length: 1 + rnd(5) }, (_, k) => ({ id: `f${k}`, name: "x", verdict: some(verdicts), from: "ha", icon: "help", does: "", lamps: Array.from({ length: rnd(4) }, () => some(lamps)), match: some([undefined, { by: "motion" as const }, { by: "wake" as const }, { by: "phase" as const, phase: some(PHASES) }]) }));
      const home = { ...inv, found }, s = suggest(home, "en"), yes = new Set<string>();
      for (let k = 0; k < 8; k++) {
        const f = some(found);
        if (rnd(3) === 0) { keep(s, f); yes.delete(f.id); }
        else if (rnd(2)) { const second = needsSecond(home, s, f); takeOver(home, s, f, second); if (canDecide(f)) yes.add(f.id); }
        else if (rnd(2)) s.features[some(FEATURES)] = !!rnd(2);
        else s.house.skip.work = rnd(2) ? [some(PHASES)] : [];
      }
      const kept = keptLamps(home, s);
      for (const f of found) {
        const o = outcome(home, s, f);
        if (!canDecide(f)) expect(o).toBe("keep"); // safety, by hand and off are never touched
        if (o === "replace") {
          expect(yes.has(f.id)).toBe(true); // never without a yes
          if (f.verdict !== "other" && !s.others[f.id].alone) expect(cover(home, s, f)).toBe("yes"); // never none
          const told = rivals(home, s, f).flatMap((x) => x.lamps);
          expect(f.lamps.every((id) => !kept.has(id) || told.includes(id))).toBe(true); // a lamp TARS stays away from is named
        } else if (canDecide(f)) expect(f.lamps.every((id) => kept.has(id))).toBe(true); // never two at once
      }
    }
  });
});
