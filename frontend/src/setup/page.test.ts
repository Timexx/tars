import { describe, expect, it } from "vitest";
import { inventory } from "../../preview/homes";
import { suggest, type Settings } from "../core/model";
import { Store } from "../core/store";
import { say } from "../core/texts";
import { TarsPage } from "./page";

const inv = inventory("house", "en"), t = say("en");
const text = (x: any): string => (x === null || typeof x !== "object" ? (typeof x === "string" ? x : "") : [...(x.strings ?? []), ...(Array.isArray(x) ? x : (x.values ?? []))].map(text).join(""));
/** What a tap on the button with this text does. */
const button = (x: any, label: string): (() => void) | undefined => {
  if (!x || typeof x !== "object") return undefined;
  for (const y of Array.isArray(x) ? x : (x.values ?? [])) { const found = button(y, label); if (found) return found; }
  const i = x.strings?.findIndex((s: string) => s.endsWith("@click=")) ?? -1;
  return i >= 0 && text(x).includes(label) ? x.values[i] : undefined;
};
const open = (change: (s: Settings) => void = () => {}) => {
  const s = suggest(inv, "en"); Object.assign(s.options.guests, { rooms: ["study"], shared: ["landing"], open: { study: ["landing", "living_room"] } }); change(s);
  const el: any = new (TarsPage as any)(); el.store = new Store(inv, s, { page: "rooms", done: true }); el.page = "rooms"; el.inSettings = true; el.later = () => {}; el.act = {}; el._room = "landing";
  return { el, store: el.store as Store };
};
const names = (s: Settings) => JSON.stringify([s.rooms, s.devices, { ...s.options, choreo: 0 }]).includes('"landing"');

describe("the setup takes a room away", () => {
  it.each([["deleted", (el: any) => el.roomSheet(), t("rooms.delete")], ["merged into another one", (el: any) => el.mergeSheet(), "Hallway"], ["with all others", (el: any) => el.rooms(), t("rooms.fresh")]])("%s: the options lose it in the same step, and undo brings it back", (_, sheet, label) => {
    const { el, store } = open(), before = structuredClone(store.s);
    expect(names(before)).toBe(true);
    button(sheet(el), label)!();
    expect(names(store.s)).toBe(false);
    store.undo();
    expect(store.s).toEqual(before);
  });
  it("starting over and taking the suggestion again brings the rooms back into the options", () => {
    const { el, store } = open(), first = suggest(inv, "en");
    button(el.rooms(), t("rooms.fresh"))!(); expect(store.s.options.motion.rooms).toEqual([]);
    button(el.rooms(), t("rooms.suggest"))!();
    expect([store.s.rooms, store.s.options.motion, store.s.options.climate, store.s.options.wake]).toEqual([first.rooms, first.options.motion, first.options.climate, first.options.wake]);
  });
  it("forgets what was marked when the device is gone from Home Assistant", () => {
    const { el, store } = open(); el.page = "devices"; el._sel = new Set(["desk_lamp", "arc_lamp"]); el._sheet = "move";
    store.knows({ ...inv, devices: inv.devices.filter((d) => d.id !== "desk_lamp") }); el.willUpdate(new Map());
    expect([[...el._sel], el._sheet]).toEqual([["arc_lamp"], "move"]);
    store.knows({ ...inv, devices: [] }); el.willUpdate(new Map());
    expect([[...el._sel], el._sheet]).toEqual([[], ""]);
  });
});

describe("what is right without touching it", () => {
  const pages = { "ask:motion": (el: any) => el.ask("motion"), "ask:evening": (el: any) => el.ask("evening"), "ask:wake": (el: any) => el.ask("wake"), house: (el: any) => el.house() };
  const all = (change?: (s: Settings) => void) => open((s) => { for (const f of ["motion", "evening", "wake"] as const) s.features[f] = true; change?.(s); });
  it.each([["ask:evening", "ask.evening.light"], ["ask:wake", "wake.stays"], ["house", "house.dusk"]] as const)("is behind one line on %s, and opens with a tap", (page, key) => {
    const { el } = all(); el.page = page;
    expect([text(pages[page](el)).includes(t("more.title")), text(pages[page](el)).includes(t(key))]).toEqual([true, false]);
    button(pages[page](el), t("more.title"))!();
    expect([text(pages[page](el)).includes(t("more.less")), text(pages[page](el)).includes(t(key))]).toEqual([true, true]);
  });
  it("says from outside that somebody has changed something in there", () => {
    const { el, store } = all(), says = () => text(el.ask("wake")).includes(t("more.changed"));
    expect(says()).toBe(false);
    store.change((s) => (s.options.wake.stays = 45));
    expect(says()).toBe(true);
  });
  it("is asked about one room only behind its name", () => {
    const { el, store } = all(); el._room = "kitchen";
    expect(text(el.ask("motion"))).not.toContain(t("apart.hand"));
    expect(text(el.apartSheet())).toContain(t("apart.hand.back"));
    expect(text(el.apartSheet())).not.toContain(t("apart.lux"));
    button(el.apartSheet(), t("apart.hand.back"))!();
    expect(store.s.options.motion.each).toEqual({ kitchen: { back: { minutes: 20 } } });
    expect(text(el.ask("motion"))).toContain(t("apart.sum.back"));
    button(el.apartSheet(), t("apart.reset"))!();
    expect(store.s.options.motion.each).toEqual({});
  });
  it("is not there at all while TARS is being set up", () => {
    const { el } = all(); el.inSettings = false;
    for (const f of ["motion", "evening", "wake"]) expect(text(el.ask(f))).not.toContain(t("more.title"));
  });
});

describe("when a lamp has power again", () => {
  const house = (lang: "en" | "de", change?: (s: Settings) => void) => { const x = open((s) => { s.language = lang; change?.(s); }); x.el.page = "house"; x.el._finer = new Set(["house"]); return x; };
  const blind = (s: Settings) => { for (const d of inv.devices) if (d.kind === "motion" || d.kind === "presence") s.devices[d.id] = { ...s.devices[d.id], hidden: true }; };
  it.each(["en", "de"] as const)("is asked below what you switch by hand, saved, and says what it means (%s)", (lang) => {
    const { el, store } = house(lang), w = say(lang), shown = () => text(el.house());
    expect(store.s.house.power).toBe("usual");
    expect(shown().indexOf(w("house.power"))).toBeGreaterThan(shown().indexOf(w("house.hold")));
    expect([shown().includes(w("house.power.usual.sub")), shown().includes(w("house.power.stay.sub"))]).toEqual([true, false]);
    button(el.house(), w("house.power.stay"))!();
    expect(store.s.house.power).toBe("stay");
    expect([shown().includes(w("house.power.usual.sub")), shown().includes(w("house.power.stay.sub"))]).toEqual([false, true]);
    button(el.house(), w("house.power.usual"))!();
    expect(store.s.house.power).toBe("usual");
  });
  it("is no question without a sensor in a room", () => {
    for (const change of [blind, (s: Settings) => { for (const d of inv.devices) if (d.kind === "motion" || d.kind === "presence") s.devices[d.id] = {}; }]) {
      const { el } = house("en", change);
      expect([text(el.house()).includes(t("house.hold")), text(el.house()).includes(t("house.power"))]).toEqual([true, false]);
    }
  });
});

describe("the page of waking up", () => {
  const wake = () => { const x = open((s) => { s.options.wake = { room: "bedroom", lamps: ["bedside_left", "bedside_right"] }; s.house.plan.work.waking = 390; }); x.el.page = "ask:wake"; return x; };
  it("lets light begin before the alarm time or with it, and asks for how long only then", () => {
    const { el, store } = wake(), shown = () => text(el.ask("wake"));
    expect(shown()).toContain(t("wake.when.sub", "06:10", "06:30"));
    button(el.ask("wake"), t("wake.when.at"))!();
    expect(store.s.options.wake.before).toBe(0);
    expect(shown()).toContain(t("wake.when.sub", "06:30", "06:50"));
    button(el.ask("wake"), t("wake.when.before"))!();
    expect("before" in store.s.options.wake).toBe(false);
    button(el.ask("wake"), t("ask.minutes", 10))!();
    expect(store.s.options.wake.before).toBe(10);
    expect(shown()).toContain(t("wake.when.sub", "06:20", "06:30"));
  });
  it("keeps More open while a lamp is looked at, and after it", () => {
    const { el } = wake();
    button(el.ask("wake"), t("more.title"))!();
    expect(text(el.ask("wake"))).toContain(t("wake.stays"));
    el.open("waking");
    expect(text(el.ask("wake"))).toContain(t("wake.stays"));
    el.close();
    expect(text(el.ask("wake"))).toContain(t("wake.stays"));
  });
  it("begins the finer part of a sheet closed each time", () => {
    const { el } = wake();
    el._finer = new Set(["motion", "apart"]);
    el.open("apart", "landing");
    expect([...el._finer]).toEqual(["motion"]);
  });
});
