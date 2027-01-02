import { describe, expect, it } from "vitest";
import { inventory } from "../../preview/homes";
import { flow } from "./flow";
import { minuteAt, xOf } from "./ribbon";
import {
  DAY_START, FEATURES, PHASES, adopt, canDecide, countsAsLamp, cover, devicesIn, dropRoom, homeless, keep, keptLamps, limits, movePhase, needsSecond, outcome, phaseAt, replay, rivals, suggest, takeOver,
  type DayPlan, type Found, type Move, type Phase, type Settings, type Verdict,
} from "./model";
import { Store } from "./store";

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

describe("a socket of Hue", () => {
  const inv = inventory("house", "en"), plug = (name: string) => { const own = structuredClone(inv), d = own.devices.find((x) => x.id === "study_printer")!; d.name = name; return suggest(own, "en"); };
  it("is a lamp as long as nobody says something else, as it is for Hue", () => {
    const d = inv.devices.find((x) => x.id === "study_printer")!, other = inv.devices.find((x) => x.kind === "plug" && !x.hue)!;
    expect([countsAsLamp(d), countsAsLamp(d, {}), countsAsLamp(d, { lamp: false }), countsAsLamp(other), countsAsLamp(other, { lamp: true })]).toEqual([true, true, false, false, true]);
    // Home Assistant shows it as a light, and that counts as well
    expect([countsAsLamp({ ...d, hue: false, entities: { main: "light.plug" } }), countsAsLamp({ ...d, entities: { main: "switch.plug" } })]).toEqual([true, false]);
  });
  it("gets a timer if its name says that it is no lamp", () => {
    for (const [name, lamp] of [["Printer", false], ["TV corner", false], ["Ladegerät", false], ["Hallway", undefined], ["Box lamp", true], ["Christmas tree", true], ["Tannenbaum", true], ["Starter pack", undefined]] as const) {
      const s = plug(name);
      expect([name, s.devices.study_printer.lamp, s.options.timer.devices.includes("study_printer"), s.options.follow.lamps.includes("study_printer")]).toEqual([name, lamp, lamp === false, false]);
    }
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
    expect(s.options.wake).toEqual({ room: "bedroom", lamps: ["bedside_left", "bedside_right"], before: 0, home: true });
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
    // the feature was off: it begins with exactly this one, and what was set there before does not come along
    expect(s.options.motion.rooms).toEqual(["hallway"]);
    expect(outcome(inv, s, by("hue_hallway"))).toBe("replace");
    keep(inv, s, by("hue_hallway"));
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
  const lists = ({ options: o }: Settings) => [o.motion.rooms, o.motion.without, o.wake.lamps, o.evening.on, o.evening.off, o.follow.lamps];
  /** what the features do, whatever the order in the lists and the room that waking up happens to have */
  const settled = (s: Settings) => ({ features: { ...s.features }, lists: lists(s).map((l) => [...l].sort()), minutes: s.options.motion.minutes, when: s.options.evening.when });

  it("keeps its promises with thousands of random homes", () => {
    let seed = 7; const rnd = (n: number) => (seed = (seed * 48271) % 2147483647) % n, some = <T,>(list: readonly T[]) => list[rnd(list.length)];
    const verdicts: Verdict[] = ["clash", "more", "unsure", "hand", "safety", "off", "other"], lamps = inv.devices.filter((d) => d.kind === "light").map((d) => d.id);
    for (let i = 0; i < 4000; i++) {
      const found: Found[] = Array.from({ length: 1 + rnd(5) }, (_, k) => ({ id: `f${k}`, name: "x", verdict: some(verdicts), from: "ha", icon: "help", does: "", lamps: Array.from({ length: rnd(4) }, () => some(lamps)), match: some([undefined, { by: "motion" as const }, { by: "wake" as const }, { by: "curve" as const }, { by: "phase" as const, phase: some(PHASES), ...(rnd(3) ? {} : { until: some(PHASES) }) }]) }));
      const home = { ...inv, found }, s = suggest(home, "en"), yes = new Set<string>();
      for (let k = 0; k < 8; k++) {
        const f = some(found);
        if (rnd(3) === 0) {
          const sure = found.filter((x) => x !== f && outcome(home, s, x) === "replace");
          keep(home, s, f); yes.delete(f.id);
          // a change of mind about one never stops another
          expect(sure.filter((x) => outcome(home, s, x) !== "replace")).toEqual([]);
        }
        else if (rnd(2)) {
          const second = needsSecond(home, s, f), fresh = canDecide(f) && !s.others[f.id]?.brought, before = settled(s);
          takeOver(home, s, f, second);
          if (canDecide(f)) yes.add(f.id);
          // taken back at once, nothing is left of it
          if (fresh) { const back = structuredClone(s); keep(home, back, f); expect(settled(back)).toEqual(before); }
        }
        else if (rnd(2)) s.features[some(FEATURES)] = !!rnd(2);
        else s.house.skip.work = rnd(2) ? [some(PHASES)] : [];
        // Home Assistant refuses a list that names something twice
        for (const list of lists(s)) expect(new Set(list).size).toBe(list.length);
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

describe("a takeover brings what is missing, and keep takes it back", () => {
  const inv = inventory("house", "en"), lamps = (room: string) => inv.devices.filter((d) => d.kind === "light" && suggest(inv, "en").devices[d.id]?.room === room).map((d) => d.id);
  const found = (id: string, match: Found["match"], on: string[]): Found => ({ id, name: id, verdict: "clash", from: "ha", icon: "help", does: "", lamps: on, match, fingerprint: "1" });
  const home = (...all: Found[]) => ({ ...inv, found: all });
  const off = (...features: ("motion" | "evening" | "follow" | "wake")[]) => {
    const s = suggest(inv, "en");
    for (const f of features) s.features[f] = false;
    return s;
  };
  const [bath] = lamps("bathroom"), [hall] = lamps("hallway"), [left, right] = ["bedside_left", "bedside_right"];
  const kitchen = lamps("kitchen");

  it("begins a feature that was off with exactly this one, and puts back what was set", () => {
    for (const [feature, match, chosen] of [
      ["motion", { by: "motion" }, (s: Settings) => [s.options.motion.rooms, s.options.motion.without]],
      ["follow", { by: "curve" }, (s: Settings) => s.options.follow.lamps],
      ["wake", { by: "wake" }, (s: Settings) => s.options.wake.lamps],
      ["evening", { by: "phase", phase: "evening", until: "night" }, (s: Settings) => [s.options.evening.on, s.options.evening.off]],
    ] as const) {
      // a room with a motion sensor for light on motion, the bedroom for the others
      const lamp = feature === "motion" ? kitchen[0] : left, f = found("a", match, [lamp]), h = home(f), s = off(feature);
      s.options.motion.rooms = ["bathroom"]; s.options.motion.without = [bath]; s.options.motion.dark = [];
      const was = structuredClone(s.options);
      takeOver(h, s, f);
      expect(outcome(h, s, f), feature).toBe("replace");
      expect(chosen(s)).toEqual({ motion: [["kitchen"], kitchen.slice(1)], follow: [left], wake: [left], evening: [[left], [left]] }[feature]);
      if (feature === "wake") expect(s.options.wake.room).toBe("bedroom");
      keep(h, s, f);
      expect(s.features[feature]).toBe(false);
      expect(s.options, feature).toEqual(was);
      expect(s.others.a).toEqual({ do: "keep" });
    }
  });
  it("adds to what is on already, and takes a lamp out of `without` for as long", () => {
    const f = found("a", { by: "motion" }, [hall]), h = home(f), s = suggest(inv, "en");
    s.features.motion = true; s.options.motion = { ...s.options.motion, rooms: ["hallway"], without: [hall, bath] };
    takeOver(h, s, f);
    expect(s.options.motion.without).toEqual([bath]);
    expect(s.others.a.brought).toEqual({ rooms: [], without: [], within: [hall] });
    keep(h, s, f);
    expect([...s.options.motion.without].sort()).toEqual([bath, hall].sort());
    expect(s.features.motion).toBe(true);
  });
  it("lets the light follow the day for what only changed how lamps look", () => {
    const f = found("a", { by: "curve" }, kitchen), h = home(f), s = suggest(inv, "en");
    s.features.follow = true; s.options.follow.lamps = [kitchen[0]];
    expect(cover(h, s, f)).toBe("off");
    takeOver(h, s, f);
    expect(cover(h, s, f)).toBe("yes");
    expect(s.others.a.brought).toEqual({ follow: kitchen.slice(1) });
    s.features.follow = false;
    expect([cover(h, s, f), outcome(h, s, f)]).toEqual(["off", "waiting"]);
    s.features.follow = true;
    keep(h, s, f);
    expect(s.options.follow.lamps).toEqual([kitchen[0]]);
  });

  // found by testing, see the report
  it("keeping one does not stop another that was confirmed", () => {
    const a = found("a", { by: "motion" }, [hall]), b = found("b", { by: "motion" }, [bath]), h = home(a, b), s = off("motion");
    takeOver(h, s, a); takeOver(h, s, b);
    keep(h, s, a);
    expect(outcome(h, s, b)).toBe("replace");
  });
  it("keeping one leaves the lamps another one needs as well", () => {
    const a = found("a", { by: "curve" }, [left, right]), b = found("b", { by: "curve" }, [left]), h = home(a, b), s = suggest(inv, "en");
    s.features.follow = true; s.options.follow.lamps = [];
    takeOver(h, s, a); takeOver(h, s, b);
    keep(h, s, a);
    expect(outcome(h, s, b)).toBe("replace");
  });
  it("a second yes to the same one still knows what was brought", () => {
    const f = found("a", { by: "curve" }, [left]), h = home(f), s = off("follow");
    s.options.follow.lamps = [];
    takeOver(h, s, f); takeOver(h, s, f);
    keep(h, s, f);
    expect([s.features.follow, s.options.follow.lamps]).toEqual([false, []]);
  });
  it("keep leaves alone what the person set up after the yes", () => {
    const f = found("a", { by: "motion" }, [hall]), h = home(f), s = off("motion");
    s.options.motion.rooms = [];
    takeOver(h, s, f);
    s.options.motion.rooms.push("kitchen"); // on the settings page, weeks later
    keep(h, s, f);
    expect(s.options.motion.rooms).toContain("kitchen");
  });
  it("whoever is kept last takes back what the first one brought", () => {
    const a = found("a", { by: "motion" }, [kitchen[0]]), b = found("b", { by: "motion" }, [kitchen[1]]), h = home(a, b), s = off("motion"), was = structuredClone(s);
    takeOver(h, s, a); takeOver(h, s, b);
    keep(h, s, a);
    expect([s.options.motion.rooms, s.options.motion.without]).toEqual([["kitchen"], kitchen.slice(2)]);
    keep(h, s, b);
    expect([s.features, s.options]).toEqual([was.features, was.options]);
  });
  it("keep never names a lamp twice, which Home Assistant would refuse to save", () => {
    const f = found("a", { by: "motion" }, [hall]), h = home(f), s = suggest(inv, "en");
    s.features.motion = true; s.options.motion = { ...s.options.motion, rooms: ["hallway"], without: [hall] };
    takeOver(h, s, f);
    s.options.motion.without.push(hall); // the person leaves it out again
    keep(h, s, f);
    expect(s.options.motion.without).toEqual([hall]);
  });
});

describe("a room that goes", () => {
  const inv = inventory("house", "en"), start = () => {
    const s = suggest(inv, "en"), all = s.rooms.map((r) => r.id);
    Object.assign(s.options.motion, { rooms: [...all], dark: [...all] }); s.options.climate.rooms = [...all]; s.options.wake.room = "landing";
    Object.assign(s.options.guests, { rooms: ["study", "landing"], shared: ["kitchen", "landing"], open: { study: ["living_room", "landing"], landing: ["hallway"] } });
    return s;
  };
  it("takes its place in the options with it, and undo brings everything back", () => {
    const before = start(), store = new Store(inv, start(), { page: "rooms", done: true });
    store.change((s) => dropRoom(s, "landing"), "gone");
    const { options: o, ...s } = store.s;
    expect([s.rooms.some((r) => r.id === "landing"), JSON.stringify([s.devices, { ...o, choreo: 0 }]).includes('"landing"')]).toEqual([false, false]);
    expect(o.guests).toMatchObject({ rooms: ["study"], shared: ["kitchen"], open: { study: ["living_room"] } });
    expect([o.motion.rooms.length, "room" in o.wake]).toEqual([before.rooms.length - 1, false]);
    // light moments are the person's work
    expect(o.choreo).toEqual(before.options.choreo);
    store.undo();
    expect(store.s).toEqual(before);
  });
  it("can hand over what is in it to another one", () => {
    const s = start(), had = devicesIn(inv, s, "landing").length + devicesIn(inv, s, "hallway").length;
    s.rooms.find((r) => r.id === "landing")!.groups = [{ id: "g", name: "Stairs", devices: ["landing_ceiling"] }];
    dropRoom(s, "landing", "hallway");
    expect([devicesIn(inv, s, "hallway").length, s.rooms.find((r) => r.id === "hallway")!.groups.at(-1)?.name, s.options.guests.open]).toEqual([had, "Stairs", { study: ["living_room"] }]);
    dropRoom(s, "not_there"); expect(s.rooms).toHaveLength(start().rooms.length - 1);
  });
});
