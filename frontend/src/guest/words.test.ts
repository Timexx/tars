import { describe, expect, it } from "vitest";
import { langOf, named, NEUTRAL, neutral, WORDS, words, type Word } from "./words";

const all = Object.entries({ ...NEUTRAL, ...WORDS }) as [string, readonly [string, string]][];
const holes = (text: string) => [...text.matchAll(/\{\d\}/g)].map((m) => m[0]).sort().join();

describe("words", () => {
  it("are complete in both languages", () => {
    for (const [key, pair] of all) {
      expect(pair, key).toHaveLength(2);
      for (const text of pair) expect(text.trim(), key).not.toBe("");
      expect(holes(pair[1]), key).toBe(holes(pair[0]));
      expect(pair.join(), key).not.toMatch(/\p{Extended_Pictographic}/u);
    }
  });
  it("say nothing about what this is, as long as strangers can read them", () => {
    for (const [key, pair] of Object.entries(NEUTRAL)) expect(pair.join(" "), key).not.toMatch(/tars|assistant|home|light|lamp|room|guest|host|remote|licht|lampe|zimmer|gast|gäste|steuer|fernbed|zuhause/i);
  });
  it("are German for a German phone only", () => {
    expect(["de", "de-AT", "DE-de", "en-GB", "fr", undefined].map(langOf)).toEqual(["de", "de", "de", "en", "en", "en"]);
  });
  it("are filled in", () => {
    expect(words("de")("step.of", 2, 3)).toBe("Schritt 2 von 3");
    expect(named("en")("greet.morning", "Kim")).toBe("Good morning, Kim.");
    expect(neutral("de")("title")).toBe("Verbinden");
  });
  it("read well without a name, and take any name as it is", () => {
    for (const key of ["hello.first", "hello.again", "greet.morning", "greet.day", "greet.evening", "greet.night", "greet.up", "help.title", "net.title", "rest.title", "over.title"] as Word[])
      for (const lang of ["en", "de"] as const) {
        expect(named(lang)(key, ""), key).toMatch(/^[^{},]+[.?]$|^Lovely to have you here\.$|^Schön, [^{},]+\.$/);
        expect(named(lang)(key, "$& {0}"), key).toContain("$& {0}");
      }
  });
});
