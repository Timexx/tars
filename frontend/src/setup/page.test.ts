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
  const el: any = new (TarsPage as any)(); el.store = new Store(inv, s, { page: "rooms", done: true }); el.page = "rooms"; el.inSettings = true; el.later = () => {}; el._room = "landing";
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
