import { afterEach, describe, expect, it } from "vitest";
import { dated, dayOf, hm, hourOf, liveIn } from "./clock";

afterEach(() => liveIn());
const EVENING = "2026-06-10T21:30:00Z";

describe("the clock at home", () => {
  it("counts, not the one of the phone", () => {
    liveIn("Europe/Berlin");
    expect([hm(EVENING, "de"), hourOf(EVENING), dated(EVENING, "de", { weekday: "long" })]).toEqual(["23:30", [23, 30], "Mittwoch"]);
    liveIn("Asia/Tokyo");
    expect([hm(EVENING, "en"), hourOf(EVENING), dated(EVENING, "en", { weekday: "long" })]).toEqual(["06:30", [6, 30], "Thursday"]);
  });
  it("knows when a day begins", () => {
    liveIn("Asia/Kolkata");
    expect(dayOf("2026-06-10T18:29:00Z") + 1).toBe(dayOf("2026-06-10T18:31:00Z"));
    expect(hm("2026-06-10T18:30:00Z", "en")).toBe("00:00");
    // the short day in spring is one day as well
    liveIn("Europe/Berlin");
    expect(dayOf("2026-03-30T10:00:00Z") - dayOf("2026-03-28T10:00:00Z")).toBe(2);
  });
  it("goes on with its own where the name is unknown", () => {
    liveIn("Somewhere/Else");
    expect(hm(EVENING, "en")).toMatch(/^\d\d:\d\d$/);
  });
});
