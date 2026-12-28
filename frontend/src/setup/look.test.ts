import { describe, expect, it } from "vitest";
import { inventory } from "../../preview/homes";
import { SECTIONS } from "../core/flow";
import { PICTURES, suggest } from "../core/model";
import { Store } from "../core/store";
import { TEXTS } from "../core/texts";
import { TarsLook } from "./look";

const inv = inventory("house", "en"), text = (x: any): string => (x === null || typeof x !== "object" ? (typeof x === "string" ? x : "") : [...(x.strings ?? []), ...(Array.isArray(x) ? x : (x.values ?? []))].map(text).join(""));
const open = () => { const el: any = new (TarsLook as any)(); el.store = new Store(inv, suggest(inv, "en"), { page: "picture", done: true }); return el; };

describe("choosing a cover picture", () => {
  it("begins without one, and with animals", () => expect(open().store.s.look).toEqual({ picture: "none", animals: true }));
  it("is the second entry of the settings", () => expect(SECTIONS.map((s) => s.id).slice(0, 3)).toEqual(["rooms", "picture", "devices"]));
  it("has a name, a feeling and a sentence for each in both languages", () => {
    for (const p of PICTURES) for (const key of [`look.${p}`, `look.${p}.feel`, `look.${p}.say`]) expect((TEXTS as Record<string, readonly string[]>)[key]?.every(Boolean), key).toBe(true);
  });
  it("offers all of them, keeps the choice and can take it back", () => {
    const el = open(), shown = text(el.render());
    for (const p of PICTURES) expect(shown).toContain(TEXTS[`look.${p}`][0]);
    el.pick("sea"); expect(el.store.s.look).toEqual({ picture: "sea", animals: true });
    el.pick("none"); expect(el.store.s.look.picture).toBe("none");
  });
  it("shows the northern lights at night, at any time of the day", () => {
    const el = open(); el._shown = "day"; el.pick("sea"); expect(el._shown).toBe("day"); el.pick("aurora"); expect(el._shown).toBe("dark");
    el._shown = "snow"; el.pick("aurora"); expect(el._shown).toBe("snow");
  });
  it("asks about animals only where there are some, and about snow only outside", () => {
    const el = open(), has = (key: keyof typeof TEXTS) => text(el.render()).includes(TEXTS[key][0]);
    for (const [p, animals, snow] of [["none", false, false], ["forest", true, true], ["door", true, false], ["arc", false, false]] as const) { el.pick(p); expect([p, has("look.animals"), has("look.snow")]).toEqual([p, animals, snow]); }
  });
});
