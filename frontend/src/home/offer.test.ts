import { describe, expect, it, vi } from "vitest";
import { proposed, spare } from "../../preview/ai";
import { inventory } from "../../preview/homes";
import { brief, careful } from "../core/brief";
import { suggest, type Settings } from "../core/model";
import { PARTS, review, shows, type Proposal } from "../core/review";
import { Store } from "../core/store";
import { say } from "../core/texts";
import type { AiActions } from "../setup/ai";
import { Offers, TarsOffer, type Desk } from "./offer";

const inv = inventory("house", "en"), t = say("en"), start = () => suggest(inv, "en");
const after = (change: (s: Settings) => void, scenes: Parameters<typeof review>[3] = []) => { const s = start(); change(s); return review(inv, start(), s, scenes); };
const room = (id: string) => start().rooms.find((r) => r.id === id)?.name, lines = (r: ReturnType<typeof review>) => Object.fromEntries(brief(r, room, t).map((l) => [l.part, l.text]));

describe("a proposal in a few words", () => {
  it("has a line for every block that changes something, and never an empty one", () => {
    const now = start(); spare(now); const store = new Store(inv, now, { page: "ai", done: true }), p = proposed(store, "mcp", "en");
    for (const way of [p, ...p.fewer]) {
      const r = review(inv, now, way.settings!, way.scenes), found = brief(r, room, t);
      expect(found.map((l) => l.part)).toEqual(PARTS.filter((x) => shows(r, x)));
      for (const l of found) expect(l.text, l.part).not.toMatch(/^$|undefined|offer\.|fine\.|review\./);
    }
  });
  it.each<[string, (s: Settings) => void, string, string]>([
    ["a new name", (s) => { s.rooms[0].name = "Den"; }, "rooms", "Den"],
    ["a hidden device", (s) => { s.devices.arc_lamp.hidden = true; }, "rooms", "1 device"],
    ["another order", (s) => { s.rooms.reverse(); }, "rooms", "another order"],
    ["the light of the day", (s) => { s.house.curve.night.level = 50; s.house.curve.day.level = 50; }, "day", "The light of your day"],
    ["a feature that goes off", (s) => { s.features.motion = false; }, "features", "goes off"],
    ["a finer point of one", (s) => { s.options.motion.each.kitchen = { after: 9 }; }, "features", t("feature.motion")],
    ["a mode that goes", (s) => { s.look.picture = "sea"; }, "page", "Cover picture"],
  ])("%s", (_, change, part, text) => { expect(lines(after(change))[part]).toContain(text); });
  it("names the rooms whose scenes change", () => { expect(lines(after(() => {}, [{ room: "kitchen", name: "Kitchen", new: ["A"], gone: [], light: [], names: [] }]))).toEqual({ page: "Scenes in Kitchen" }); });
});

describe("who has to read it first", () => {
  it.each<[string, boolean, (s: Settings) => void]>([
    ["light on motion", false, (s) => { s.options.motion.minutes = 9; }],
    ["a camera", true, (s) => { s.features.camera = true; }],
    ["who may see the cameras", true, (s) => { s.options.camera.people = [inv.people[0].id]; }],
    ["guests", true, (s) => { s.options.guests.shared = ["kitchen"]; }],
    ["who gets messages", true, (s) => { s.messages.people[inv.people[0].id] = []; }],
    ["something nobody can show", true, (s) => { s.huePaired = !s.huePaired; }],
  ])("%s: %s", (_, yes, change) => { expect(careful(after(change))).toBe(yes); });
});

const flat = (x: any): string => (x === null || x === undefined || ["symbol", "function", "boolean"].includes(typeof x) ? "" : typeof x !== "object" ? String(x) : Array.isArray(x) ? x.map(flat).join("") : x.strings ? x.strings.map((s: string, i: number) => s + (i < x.values.length ? flat(x.values[i]) : "")).join("") : "");
const handlers = (x: any): ((...a: unknown[]) => unknown)[] => (!x || typeof x !== "object" ? [] : Array.isArray(x) ? x.flatMap(handlers) : x.strings ? x.values.flatMap((v: unknown) => (typeof v === "function" ? [v] : handlers(v))) : []);
const waiting = (change: (s: Settings) => void): { store: Store; p: Proposal } => { const now = start(), s = structuredClone(now); change(s); const p: Proposal = { id: "p", way: "mcp", at: "", say: "Calmer", settings: s, scenes: [], parts: ["features"], seal: "seal", fewer: [] }, store = new Store(inv, now, { page: "done", done: true }); store.hears(p); return { store, p }; };
function card(change: (s: Settings) => void) {
  const { store, p } = waiting(change), accept = vi.fn(async () => "ok" as const), said = vi.fn(), offer = vi.fn(), el: any = new (TarsOffer as any)();
  el.ctx = { t, offer, said, desk: { store, ai: { accept } } }; el.proposal = p; el.dispatchEvent = () => true;
  const tree = el.render(); return { html: flat(tree), does: handlers(tree), accept, said, offer };
}
describe("the card on the home page", () => {
  it("says what it is about, opens all of it, and takes the yes for exactly this result", async () => {
    const c = card((s) => { s.features.motion = false; });
    expect(c.html).toContain("Calmer"); expect(c.html).toContain(t("offer.off", t("feature.motion"))); expect(c.html).toContain(t("review.accept"));
    c.does[0](); expect(c.offer).toHaveBeenCalledOnce();
    await c.does.at(-1)!(); await new Promise((r) => setTimeout(r));
    expect(c.accept).toHaveBeenCalledWith("p", ["features"], "seal", t("review.done")); expect(c.said).toHaveBeenCalledOnce();
  });
  it("has no yes as long as somebody should read it first", () => {
    for (const change of [(s: Settings) => { s.features.camera = true; }, (s: Settings) => { s.backup = !s.backup; }, () => {}]) {
      const c = card(change); expect(c.html).not.toContain(t("review.accept")); expect(c.html).toContain(t("offer.look"));
      c.does.forEach((f) => f()); expect(c.accept).not.toHaveBeenCalled();
    }
  });
});

describe("the settings behind it", () => {
  const desk = (): { d: Desk; close: ReturnType<typeof vi.fn> } => { const { store } = waiting((s) => { s.options.motion.minutes = 9; }), close = vi.fn(); return { close, d: { store, settled: async () => {}, close, ai: { accept: async () => "ok", decline: async () => true } as unknown as AiActions } }; };
  const soon = () => new Promise((r) => setTimeout(r));
  it("are fetched only while a proposal waits, once, and let go afterwards", async () => {
    const { d, close } = desk(), open = vi.fn(async () => d), o = new Offers(() => {});
    o.follow(false, open); expect(open).not.toHaveBeenCalled();
    o.follow(true, undefined); // somebody who may not decide
    o.follow(true, open); o.follow(true, open); await soon();
    expect([open.mock.calls.length, !!o.now]).toEqual([1, true]);
    o.follow(false, open); expect([close.mock.calls.length, o.now]).toEqual([1, undefined]);
  });
  it("stay after a yes, so that it can be taken back", async () => {
    const { d, close } = desk(), o = new Offers(() => {}); o.follow(true, async () => d); await soon();
    await o.now!.ai.accept("p", ["features"], "seal", ""); d.store.accepted(d.store.proposal!.settings!, "x"); d.store.hears(null);
    const back = o.undoable(); o.follow(false); expect([!!o.now, close.mock.calls.length, d.store.s.options.motion.minutes]).toEqual([true, 0, 9]);
    back(); await soon(); expect([o.now, close.mock.calls.length, d.store.s.options.motion.minutes === 9]).toEqual([undefined, 1, false]);
  });
  it("are closed when the page has gone in the meantime, and are not asked for again and again", async () => {
    const { d, close } = desk(), o = new Offers(() => {}); o.follow(true, async () => d); o.leave(); await soon(); expect([o.now, close.mock.calls.length]).toEqual([undefined, 1]);
    const fails = vi.fn(async () => { throw new Error("no"); }), again = new Offers(() => {}); again.follow(true, fails); await soon(); again.follow(true, fails); expect(fails).toHaveBeenCalledOnce();
  });
});
