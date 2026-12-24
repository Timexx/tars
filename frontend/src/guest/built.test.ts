// Looks at the finished folder, if `npm run build` has made one. It builds nothing.
import { describe, expect, it } from "vitest";

const files = Object.fromEntries(
  Object.entries(import.meta.glob("../../../custom_components/tars/guests/page/*", { query: "?raw", import: "default", eager: true }) as Record<string, string>)
    .map(([path, text]) => [path.slice(path.lastIndexOf("/") + 1), text]),
);
/** As in FILES of guests/door.py. */
const NAMES = ["index", "start", "camera", "app", "font", "icon-180", "icon-192", "icon-512", "manifest-en", "manifest-de"];
const TELLING = /tars|home|assistant|light|lamp|room|guest|remote|licht|lampe|zimmer|gast|gäste|steuer|fernbed|zuhause/gi;
/** What can't be helped: the address they are at, the header the door asks for, and a name the browser gave. */
const UNAVOIDABLE = /\/guest\b|X-Guest-Page|Uint8ClampedArray/g;

describe.skipIf(!Object.keys(files).length)("the built page", () => {
  it("is exactly the files the server knows", () => { expect(Object.keys(files).sort()).toEqual([...NAMES].sort()); });
  it.each(["index", "start", "camera"])("gives nothing away in %s", (name) => {
    expect(files[name].replace(UNAVOIDABLE, "").match(TELLING)).toBeNull();
  });
  it("keeps the first part small", () => { expect(new TextEncoder().encode(files.start).length).toBeLessThan(6 * 1024); });
  it("asks for nothing but its own files", () => {
    expect([...files.start.matchAll(/import\(`?"?\.\/(\w+)/g)].map((m) => m[1]).sort()).toEqual(["app", "camera"]);
    for (const name of ["start", "camera", "app"]) expect(files[name], name).not.toMatch(/sourceMappingURL|^import[ {]|from["'`]\.\//m);
  });
  it("has a manifest for both languages", () => {
    for (const [name, title] of [["manifest-en", "My room"], ["manifest-de", "Mein Zimmer"]]) expect(JSON.parse(files[name])).toMatchObject({ name: title, display: "standalone", start_url: "/guest", scope: "/guest" });
  });
});
