import { afterEach, describe, expect, it } from "vitest";
import { calendarOf, dated, dayOf, dayWords, hm, hourOf, instantOf, liveIn } from "./clock";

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
  it("finds the instant of a time at home again", () => {
    for (const zone of ["Europe/Berlin", "Asia/Kolkata", "America/St_Johns", "Pacific/Auckland"]) {
      liveIn(zone);
      for (const at of ["2026-01-05T11:07:00Z", "2026-03-29T02:30:00Z", "2026-10-25T03:15:00Z", "2026-12-31T23:59:00Z"]) {
        const [h, m] = hourOf(at), found = instantOf(dayOf(at), h * 60 + m);
        expect([zone, at, dayOf(found), hm(found, "en")]).toEqual([zone, at, dayOf(at), hm(at, "en")]);
      }
    }
    // the night on which an hour is left out
    liveIn("Europe/Berlin");
    const day = dayOf("2026-03-29T10:00:00Z");
    expect([hm(instantOf(day, 0), "en"), hm(instantOf(day, 150), "en"), (instantOf(day + 1) - instantOf(day)) / 3600_000]).toEqual(["00:00", "03:30", 23]);
  });
  it("knows the date and the weekday of a day", () => {
    liveIn("Europe/Berlin");
    const day = dayOf("2026-06-10T21:30:00Z");
    expect(calendarOf(day)).toEqual({ year: 2026, month: 5, date: 10, weekday: 2 });
    expect([dayWords(day, "de", { day: "numeric", month: "long" }), dayWords(day, "en", { weekday: "long" })]).toEqual(["10. Juni", "Wednesday"]);
  });
});
