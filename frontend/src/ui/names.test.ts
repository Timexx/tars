import { describe, expect, it } from "vitest";
import overview from "../home/overview.ts?raw";
import page from "../setup/page.ts?raw";
import { artStyle } from "./art";

// The drawings bring their own styles into every page that shows one. A page that uses the same name for something else
// gets its movement as well: once a mark for a choice pulsed like the button of the Hue Bridge.
const names = (css: string) => new Set([...css.replace(/\/\*.*?\*\//gs, "").matchAll(/([^{}]+)\{/g)].flatMap(([, rule]) => rule.split(",")).flatMap((one) => { const m = /^\s*\.([a-z][\w-]*)\s*$/i.exec(one); return m ? [m[1]] : []; }));

describe("names of the drawings", () => {
  const drawn = names(artStyle.cssText);
  it("are found", () => { expect(drawn.has("ring")).toBe(true); });
  for (const [file, text] of Object.entries({ page, overview })) it(`mean nothing else in ${file}`, () => {
    const own = text.split("static styles").at(-1)!;
    // a rule for one drawing in one place is fine, a new meaning for the bare name is not
    expect([...names(own)].filter((name) => drawn.has(name) && name !== "art")).toEqual([]);
  });
  it("are no pages: the name of a page is a class too", () => {
    const pages = ["language", "why", "way", "ai", "rooms", "devices", "hue", "house", "messages", "features", "moments", "others", "overview", "front", "help", "done"];
    // pages may style themselves, but nothing inside a page may be called like one
    const inside = [...page.matchAll(/class="([^"$]*)"/g)].flatMap(([, all]) => all.split(" "));
    expect(pages.filter((name) => inside.includes(name))).toEqual([]);
  });
});
