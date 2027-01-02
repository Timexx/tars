import { describe, expect, it } from "vitest";
import { inventory } from "../../preview/homes";
import { dropRoom, suggest, type Moment, type RoomMode, type Settings } from "./model";
import { moves, review, same, shows, type Review } from "./review";
import { say, type Key } from "./texts";

const inv = inventory("house", "en"), start = () => { const s = suggest(inv, "en"); s.features.guests = true; s.options.guests.rooms = ["study"]; return s; };
const after = (change: (s: Settings) => void) => { const s = start(); change(s); return review(inv, start(), s); };
const lampIn = (s: Settings, room: string) => inv.devices.find((d) => d.kind === "light" && s.devices[d.id]?.room === room)!.id;

describe("a proposal shows everything it changes", () => {
  it("says nothing about what stays", () => {
    const r = after(() => {});
    expect([r.unseen, shows(r, "rooms"), shows(r, "day"), shows(r, "features")]).toEqual([[], false, false, false]);
    // the order of fields and a missing one are no change
    expect(same({ a: 1, b: undefined, c: [1, { d: 2 }] }, { c: [1, { d: 2 }], a: 1 })).toBe(true);
  });
  it("shows where a device comes from, new rooms, and rooms that go", () => {
    const s = start(), lamp = lampIn(s, "living_room"), bath = Object.keys(s.devices).filter((d) => s.devices[d].room === "bathroom");
    const r = after((s) => { s.rooms.push({ id: "nook", name: "Nook", icon: "mdi:sofa", groups: [] }); s.devices[lamp].room = "nook"; for (const x of s.rooms) for (const g of x.groups) g.devices = g.devices.filter((d) => d !== lamp); s.rooms = s.rooms.filter((x) => x.id !== "bathroom"); for (const d of bath) delete s.devices[d].room; for (const f of ["motion", "climate"] as const) s.options[f].rooms = s.options[f].rooms.filter((x) => x !== "bathroom"); s.options.motion.dark = s.options.motion.dark.filter((x) => x !== "bathroom"); });
    expect(r.unseen).toEqual([]);
    expect(r.rooms.changed).toMatchObject([{ fresh: true, room: { name: "Nook" }, came: [{ id: lamp, from: "living_room" }], stay: 0 }]);
    expect(r.rooms.gone.map((x) => x.id)).toEqual(["bathroom"]);
    expect(r.rooms.homeless.map((x) => x.id).sort()).toEqual(bath.sort());
    expect(r.features.flatMap((f) => f.options).some((o) => o.gone.includes("bathroom"))).toBe(true);
  });
  it("shows a room with another name as the same room", () => {
    const old = start().rooms[0].name, r = after((s) => { s.rooms[0].name = "Den"; });
    expect([r.rooms.gone, r.rooms.changed.map((c) => [c.fresh, c.was, c.room.name]), r.unseen]).toEqual([[], [[false, old, "Den"]], []]);
  });
  it("shows a room that becomes another kind, so that its new icon is no surprise", () => {
    const r = after((s) => { s.rooms[0].icon = "mdi:bed"; });
    expect([r.unseen, shows(r, "rooms"), r.rooms.changed.map((c) => [c.fresh, c.was, c.kind, c.room.icon])]).toEqual([[], true, [[false, undefined, true, "mdi:bed"]]]);
    expect(after((s) => { s.rooms[0].name = "Den"; }).rooms.changed[0].kind).toBeUndefined();
  });
  it("says when guests could switch more than before", () => {
    const lamp = lampIn(start(), "living_room");
    expect(after((s) => { s.devices[lamp].room = "study"; }).rooms.guests).toEqual([lamp]);
    const plug = inv.devices.find((d) => d.kind === "plug")!.id;
    expect(after((s) => { s.devices[plug] = { ...s.devices[plug], room: "study", lamp: true }; }).rooms.guests).toEqual([plug]);
    expect(after((s) => { s.devices[lamp].room = "study"; s.features.guests = false; }).rooms.guests).toEqual([]);
  });
  it("names every lamp when guest access itself goes on, and the rooms that are dark at night from then on", () => {
    const a = start(); a.features.guests = false; a.options.guests.shared = ["kitchen"]; a.options.guests.open = { study: ["living_room", "gone_long_ago"], landing: ["hallway"] };
    const b = structuredClone(a); b.features.guests = true;
    const r = review(inv, a, b), lamps = inv.devices.filter((d) => d.kind === "light" && ["study", "kitchen"].includes(a.devices[d.id]?.room ?? "")).map((d) => d.id);
    expect(lamps.length).toBeGreaterThan(2);
    expect([r.rooms.guests, r.unseen]).toEqual([lamps, []]);
    // only what is open to a room for guests, and only if it is still there
    expect(r.features[0].options.map((o) => [o.option, o.stay])).toEqual([["rooms", ["study"]], ["shared", ["kitchen"]], ["open", ["living_room"]]]);
    expect(review(inv, b, a).rooms.guests).toEqual([]);
  });
  it("never names a lamp guests can't switch: a room without a door only rests at night", () => {
    const lamp = lampIn(start(), "kitchen"), a = start(); a.options.guests.open = { study: ["living_room"] };
    const moved = (room: string) => { const b = structuredClone(a); b.devices[lamp].room = room; return review(inv, a, b).rooms.guests; };
    expect([moved("living_room"), moved("study")]).toEqual([[], [lamp]]);
    a.options.guests.shared = ["living_room"];
    expect(moved("living_room")).toEqual([lamp]);
  });
  it("expects of a room that goes what Home Assistant does, also when another one went long ago", () => {
    const a = start(); a.options.guests.open = { study: ["deleted_dining_area", "landing", "living_room"] };
    const b = structuredClone(a); dropRoom(b, "landing");
    expect(b.options.guests.open).toEqual({ study: ["deleted_dining_area", "living_room"] });
    const r = review(inv, a, b);
    expect([r.unseen, r.features.find((f) => f.feature === "guests")!.options.map((o) => [o.option, o.gone])]).toEqual([[], [["open", ["landing"]]]]);
    // anything else about it is a row of its own
    b.options.guests.open.study.pop();
    expect(review(inv, a, b).features.find((f) => f.feature === "guests")!.finer).toEqual([{ key: "guests.open", unit: "rooms", about: { of: "room", id: "study" }, was: ["deleted_dining_area", "living_room"], is: ["deleted_dining_area"] }]);
  });
  it("says when a list only gets another order", () => {
    expect(after((s) => { s.options.motion.rooms.reverse(); }).features).toMatchObject([{ feature: "motion", options: [{ option: "rooms", order: true, added: [], gone: [] }] }]);
  });
  it("shows names, hidden devices and sockets with a lamp", () => {
    const [x, y] = inv.devices.map((d) => d.id), r = after((s) => { s.devices[x].name = "New"; s.devices[y].hidden = true; s.rooms.reverse(); });
    expect(r.rooms).toMatchObject({ names: [{ id: x, is: "New" }], hidden: [y], order: true });
  });
  it("shows the day: once for all days, or for each kind", () => {
    const later = (s: Settings, ...kinds: ("work" | "free")[]) => { for (const k of kinds) s.house.plan[k].evening += 30; };
    // as long as days off have no times of their own
    const plain = start(); plain.house.freeOwn = false; plain.house.plan.free = { ...plain.house.plan.work }; plain.house.skip.free = [...plain.house.skip.work];
    const both = structuredClone(plain); later(both, "work", "free");
    expect(review(inv, plain, both).day.plans.map((p) => p.kind)).toEqual(["all"]);
    const r = after((s) => { later(s, "free"); s.house.freeOwn = true; s.house.freeDays = [0]; s.house.modes.party = !s.house.modes.party; s.messages.quiet.from = 1200; });
    expect(r.day.plans.map((p) => [p.kind, p.times.map((t) => t.phase)])).toEqual([["free", ["evening"]]]);
    expect([r.day.days?.is, r.day.modes.length, r.day.quiet?.is.from, r.unseen]).toEqual([[0], 1, 1200, []]);
  });
  it("shows features and each of their options", () => {
    const r = after((s) => { s.features.guard = !s.features.guard; s.options.guard.sensors = []; s.options.guard.calm = 77; s.options.motion.minutes = 9; });
    expect(r.features.map((f) => [f.feature, f.on === undefined, f.options.map((o) => o.option)])).toEqual([["motion", true, ["minutes"]], ["guard", false, ["sensors", "robot", "calm"]]]);
  });
  it("shows everything a feature works with as soon as it goes on", () => {
    const had = start().options.follow.lamps; expect(had.length).toBeGreaterThan(1); expect(start().features.follow).toBe(false);
    const on = after((s) => { s.features.follow = true; s.options.follow.lamps = [...had.slice(1), "new"]; }).features;
    expect(on).toMatchObject([{ feature: "follow", on: true, options: [{ option: "lamps", added: ["new"], gone: [had[0]], stay: had.slice(1) }] }]);
    // nobody needs that for one that stays on or goes off
    expect(after((s) => { s.features.motion = false; }).features).toEqual([{ feature: "motion", on: false, options: [], finer: [] }]);
  });
});

const MOMENT: Moment = { id: "film", name: "Film", icon: "film", room: "living_room", plays: "button", tracks: [{ id: "g", name: "1", lamps: ["sofa_strip"] }], on: [{ id: "s", track: "g", at: 0, len: 1000, to: "look" }], looks: { all: { sofa_strip: { bri: 10 } } } };
const MODE: RoomMode = { id: "bath", name: "Bath", icon: "bath", room: "bathroom", light: { bathroom_mirror: { bri: 20 } }, candle: [], motion: "ignore" };

describe("every setting an AI can propose has words", () => {
  const person = inv.people[0].id, finer = (r: Review) => [...r.day.finer, ...r.page.finer, ...r.features.flatMap((f) => f.finer)];
  const cases: [string, string | undefined, (s: Settings) => void][] = [
    ["language", undefined, (s) => { s.language = "de"; }], ["look.picture", undefined, (s) => { s.look.picture = "sea"; }], ["look.animals", undefined, (s) => { s.look.animals = !s.look.animals; }],
    ["messages.people", person, (s) => { s.messages.people[person] = ["quiet"]; }],
    ["house.curve.level", "night", (s) => { s.house.curve.night.level = 99; }], ["house.curve.kelvin", "day", (s) => { s.house.curve.day.kelvin = 5000; }],
    ["house.hold", undefined, (s) => { s.house.hold = s.house.hold === "hour" ? "night" : "hour"; }], ["house.power", undefined, (s) => { s.house.power = "stay"; }], ["house.dusk", undefined, (s) => { s.house.dusk = !s.house.dusk; }],
    ["motion.each.after", "kitchen", (s) => { s.options.motion.each.kitchen = { after: 30 }; }], ["motion.each.back.minutes", "kitchen", (s) => { s.options.motion.each.kitchen = { back: { minutes: 9 } }; }], ["motion.each.away", "kitchen", (s) => { s.options.motion.each.kitchen = { away: true }; }],
    ["evening.level", undefined, (s) => { s.options.evening.level = 30; }], ["evening.offAt", "work", (s) => { s.options.evening.offAt = { work: 1380, free: 1380 }; }], ["evening.morning.until", undefined, (s) => { s.options.evening.morning = { from: 300, until: "light", lamps: [] }; }],
    ["wake.each.most", "bedside_left", (s) => { s.options.wake.each = { bedside_left: { most: 40 } }; }], ["wake.stays", undefined, (s) => { s.options.wake.stays = 20; }],
    ["guests.wifi", undefined, (s) => { s.options.guests.wifi = "x"; }], ["guests.open", "study", (s) => { s.options.guests.open.study = ["kitchen"]; }],
    ["camera.cameras", "hallway_camera", (s) => { s.options.camera.cameras = [{ id: "hallway_camera", rooms: [] }]; }], ["camera.sound", undefined, (s) => { s.options.camera.sound = !s.options.camera.sound; }], ["camera.people", undefined, (s) => { s.options.camera.people = [person]; }],
  ];
  it.each(cases)("%s", (key, id, change) => {
    const r = after(change), row = finer(r).find((d) => d.key === key && d.about?.id === id);
    expect([r.unseen, moves(r), !!row]).toEqual([[], true, true]);
    for (const d of finer(r)) expect(say("en")(`fine.${d.key}` as Key)).not.toBe(`fine.${d.key}`);
  });
  it("up, groups, places", () => {
    expect(after((s) => { s.house.up = { rooms: ["bathroom"], from: 300 }; }).day.finer.map((d) => d.key)).toEqual(expect.arrayContaining(["house.up.rooms"]));
    expect(after((s) => { s.rooms[0].groups = [...s.rooms[0].groups, { id: "g", name: "G", devices: [] }]; }).rooms.changed[0].groups!.at(-1)).toEqual({ name: "G", devices: [] });
    const first = Object.keys(start().devices)[0]; expect(after((s) => { s.devices[first].at = [1, 2]; }).rooms.places).toEqual([first]);
  });
  it("light moments and room modes: new, changed, gone", () => {
    expect(after((s) => { s.options.choreo.moments.push(MOMENT); s.roomModes.push(MODE); }).moments).toMatchObject({ moments: [{ is: MOMENT, what: [] }], modes: [{ is: MODE, what: [] }] });
    const a = start(); a.options.choreo.moments = [MOMENT]; a.roomModes = [MODE]; const b = structuredClone(a); b.options.choreo.moments[0].on[0].len = 5; b.roomModes = [];
    const r = review(inv, a, b); expect([r.unseen, r.moments.moments.map((m) => m.what), r.moments.modes]).toEqual([[], [["on"]], [{ was: MODE, what: [] }]]);
    // a room that goes takes its mode with it, and that is said
    const c = structuredClone(a); dropRoom(c, "bathroom"); expect(review(inv, a, c).moments.modes).toEqual([{ was: MODE, what: [] }]);
  });
  it("scenes come from Home Assistant, and alone are enough for a yes", () => {
    const r = review(inv, start(), start(), [{ room: "living_room", name: "Living room", new: ["Warm"], gone: [], light: [], names: [] }]);
    expect([shows(r, "page"), moves(r), r.unseen]).toEqual([true, true, []]);
  });
});

describe("what can't be shown is never silent", () => {
  const cases: [string, (s: Settings) => void][] = [
    ["others", (s) => { s.others.x = { do: "replace" }; }], ["huePaired", (s) => { s.huePaired = !s.huePaired; }], ["backup", (s) => { s.backup = !s.backup; }], ["floors", (s) => { s.floors = []; }],
    // somebody this home does not know
    ["messages.people.unknown", (s) => { s.messages.people.somebody = ["danger"]; }], ["camera.people.unknown", (s) => { s.options.camera.people = ["somebody"]; }],
    ["moments.something", (s) => { s.options.choreo.moments = [{ ...MOMENT, something: 1 } as never]; }], ["roomModes.something", (s) => { s.roomModes = [{ ...MODE, something: 1 } as never]; }],
    ["motion.each.something", (s) => { s.options.motion.each.kitchen = { something: 1 } as never; }], ["house.curve.something", (s) => { (s.house.curve.night as unknown as Record<string, unknown>).something = 1; }],
    ["something", (s) => { (s as unknown as Record<string, unknown>).something = 1; }], ["house.something", (s) => { (s.house as unknown as Record<string, unknown>).something = 1; }], ["motion.something", (s) => { (s.options.motion as unknown as Record<string, unknown>).something = 1; }],
  ];
  it.each(cases)("%s", (name, change) => { expect(after(change).unseen).toEqual([name]); });
  it("a device this page does not know gets a room, a name or a sign", () => {
    for (const given of [{ room: "study" }, { name: "Lamp" }, { lamp: true }, { hidden: true }]) expect(after((s) => { s.devices.stranger = given; }).unseen).toEqual(["devices.unknown"]);
    // one that is missing right now loses its room when the room goes, that is no gift
    const a = start(); a.devices.stranger = { room: "landing", name: "Lamp" }; const b = structuredClone(a); dropRoom(b, "landing");
    expect(review(inv, a, b)).toMatchObject({ unseen: [], rooms: { homeless: expect.arrayContaining([{ id: "stranger", from: "landing" }]) } });
  });
  it("something no block has a word for", () => {
    expect(after((s) => { s.house.freeOwn = !s.house.freeOwn; }).unseen).toEqual(["anything"]);
    // but not what makes no difference to anybody
    const plug = inv.devices.find((d) => d.kind === "plug" && !start().devices[d.id].lamp)!.id;
    const r = after((s) => { s.devices[plug].lamp = false; }); expect([r.unseen, moves(r)]).toEqual([[], false]);
  });
});
