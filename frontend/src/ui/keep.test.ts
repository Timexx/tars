import { describe, expect, it } from "vitest";
import { MONTHS, asksFirst, sizeOf } from "./keep";

describe("how long recordings stay", () => {
  it("lists never first and then the shorter times", () => {
    expect([...MONTHS]).toEqual([0, 12, 6, 3, 1]);
  });
  it("asks before something would be deleted, and only then", () => {
    const asked = (now: number) => MONTHS.filter((months) => months !== now && asksFirst(months, now));
    expect([asked(0), asked(12), asked(6), asked(3), asked(1)]).toEqual([[12, 6, 3, 1], [6, 3, 1], [3, 1], [1], []]);
  });
  it("says sizes as people do, in their language", () => {
    expect([sizeOf(480e6, "en"), sizeOf(3.4e9, "de"), sizeOf(61e9, "en"), sizeOf(900e3, "de"), sizeOf(1.2e12, "en")].map((x) => x.replace(/\s/g, " ")))
      .toEqual(["480 MB", "3,4 GB", "61 GB", "900 kB", "1.2 TB"]);
  });
});
