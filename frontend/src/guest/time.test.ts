import { afterEach, describe, expect, it, vi } from "vitest";
import { clockOf, course, from, greeting, lastDay, short, shift, spoken, step, weekday } from "./time";

afterEach(() => { vi.unstubAllEnvs(); });

describe("times", () => {
  it("go over midnight in both directions", () => {
    expect(shift("23:50", 20)).toBe("00:10");
    expect(shift("00:10", -20)).toBe("23:50");
    expect(step("23:45", 15, 1)).toBe("00:00");
    expect(step("00:00", 15, -1)).toBe("23:45");
  });
  it("step to the next full step", () => {
    expect(step("22:40", 15, 1)).toBe("22:45");
    expect(step("22:40", 15, -1)).toBe("22:30");
    expect(step("08:30", 5, 1)).toBe("08:35");
  });
  it("count from now to the next full five", () => {
    expect(from("2026-03-06T22:41:30+01:00", 30)).toBe("23:15");
    expect(from("2026-03-06T23:45:00+01:00", 30)).toBe("00:15");
  });
  it("are written without a leading zero", () => {
    expect(short("08:05")).toBe("8:05");
    expect(short("00:00")).toBe("0:00");
    expect(spoken("08:30", "de")).toBe("8:30 Uhr");
    expect(spoken("08:30", "en")).toBe("8:30");
  });
  // the phone may be anywhere, the times are those of the home
  it.each(["Pacific/Kiritimati", "Pacific/Pago_Pago", "UTC"])("stay those of the home with a phone in %s", (zone) => {
    vi.stubEnv("TZ", zone);
    const iso = "2026-03-08T00:15:00+01:00";
    expect(clockOf(iso)).toBe("00:15");
    expect(weekday(iso, "en")).toBe("Sunday");
    expect(weekday(iso, "de")).toBe("Sonntag");
  });
  it("know the last day", () => {
    expect(lastDay({ now: "2026-03-08T00:01:00+01:00", until: "2026-03-08T18:00:00+01:00" })).toBe(true);
    expect(lastDay({ now: "2026-03-07T23:59:00+01:00", until: "2026-03-08T18:00:00+01:00" })).toBe(false);
  });
  it("say how waking goes", () => {
    const wake = { at: "08:30", lead: 20, lasts: { bright: 60, begin: 45 } };
    expect(course(wake, "bright")).toEqual({ first: "08:10", brightest: "08:30", off: "09:10" });
    expect(course(wake, "begin")).toEqual({ first: "08:30", brightest: "08:50", off: "09:15" });
    expect(course({ ...wake, at: "00:05" }, "bright").first).toBe("23:45");
  });
  it("say hello as one does at that time, and good night only in the dark", () => {
    const at = (clock: string, lit: boolean) => greeting(`2026-03-01T${clock}:00+01:00`, lit);
    expect(["05:00", "10:59", "11:00", "17:59", "18:00", "21:59", "22:00", "04:59"].map((c) => at(c, false))).toEqual(["morning", "morning", "day", "day", "evening", "evening", "night", "night"]);
    expect([at("22:00", true), at("04:59", true), at("06:00", true)]).toEqual(["evening", "evening", "morning"]);
  });
});
