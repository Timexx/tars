import { describe, expect, it } from "vitest";
import { TEXTS } from "./texts";

// The machine-checkable part of docs/voice.md.
const all = Object.entries(TEXTS).flatMap(([key, [en, de]]) => [{ key, lang: "en", text: en as string }, { key, lang: "de", text: de as string }]);
const only = (test: (t: (typeof all)[number]) => boolean) => all.filter(test).map((t) => `${t.key} (${t.lang}): ${t.text}`);

const LIMITS: [RegExp, number][] = [
  [/\.title(\.\w+)?$/, 50],
  [/\.lead(\.\w+)?$/, 140],
  [/\.sub$/, 130],
  [/^nav\./, 16],
  [/^(feature|mode|level|phase)\.\w+$/, 26],
];
const BANNED = /!|\u2014|\b(please|bitte|successful(ly)?|erfolgreich|simply|einfach|entity|entities|entität(en)?|config|konfigur\w+|override|area|trigger|token|proxy|error|fehler aufgetreten|ungültig|invalid|OK)\b/i;

describe("texts follow docs/voice.md", () => {
  it("stays within the length limits", () => {
    expect(only((t) => LIMITS.some(([k, max]) => k.test(t.key) && t.text.length > max))).toEqual([]);
  });
  it("avoids jargon, exclamation marks and filler", () => {
    expect(only((t) => !t.key.startsWith("type.") && BANNED.test(t.text))).toEqual([]);
  });
  it("has the same placeholders in both languages", () => {
    const holes = (s: string) => [...new Set(s.match(/\{\d\}/g) ?? [])].sort().join();
    expect(Object.entries(TEXTS).filter(([, [en, de]]) => holes(en) !== holes(de)).map(([k]) => k)).toEqual([]);
  });
  it("says du and ihr, never Sie", () => {
    // "Sie" at the start of a sentence can mean "they", so only look at the middle of one
    expect(only((t) => t.lang === "de" && /[a-zäöü,] (Sie|Ihnen|Ihre[mnrs]?|Ihr)\b/.test(t.text))).toEqual([]);
  });
  it("uses one word for one thing", () => {
    expect(only((t) => t.lang === "de" && /\b(Zone|Bereich|Benachrichtigung|Backup|Szenario|Leuchte|Zimmer(?!e))\b/.test(t.text) && !/guests/.test(t.key))).toEqual([]);
  });
});
