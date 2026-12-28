import { afterAll, describe, expect, it } from "vitest";
import { dayOf, hm, liveIn } from "../core/clock";
import { say } from "../core/texts";
import { pause, stamped, waysFor } from "./live";
import { monthOf, spanBounds, spanWords, stepDay } from "./span";
import { latestMinute, minuteOf, stretchBounds } from "./stretch";

liveIn("Europe/Berlin");
afterAll(() => liveIn());
const at = (iso: string) => Date.parse(iso);
const said = ([since, until]: [number, number]) => [since, until].map((x) => `${new Date(x).toISOString().slice(0, 16)}Z`);

describe("the live picture", () => {
  it("takes the best way both sides can do, single pictures always work", () => {
    const all = { webrtc: true, hls: true };
    expect(waysFor(["web_rtc", "hls"], all)).toEqual(["webrtc", "hls", "still"]);
    expect(waysFor(["hls"], all)).toEqual(["hls", "still"]);
    expect(waysFor(["web_rtc", "hls"], { webrtc: true, hls: false })).toEqual(["webrtc", "still"]);
    expect(waysFor([], all)).toEqual(["still"]);
  });
  it("waits longer every time, half a minute at most", () => {
    expect([0, 1, 2, 3, 4, 5, 9].map(pause)).toEqual([1000, 2000, 4000, 8000, 16000, 30000, 30000]);
  });
  it("asks for a picture anew without touching a drawn one", () => {
    expect([stamped("/api/camera_proxy/camera.x?token=a", 5), stamped("/still", 5), stamped("data:image/svg+xml,x", 5), stamped("blob:abc", 5)])
      .toEqual(["/api/camera_proxy/camera.x?token=a&_=5", "/still?_=5", "data:image/svg+xml,x", "blob:abc"]);
  });
});

describe("a span of time", () => {
  const now = at("2026-03-30T09:15:00+02:00");
  it("counts the days of the home, also over the night in which the clocks change", () => {
    expect(said(spanBounds("night", now))).toEqual(["2026-03-29T20:00Z", "2026-03-30T06:00Z"]);
    expect(said(spanBounds("today", now))).toEqual(["2026-03-29T22:00Z", "2026-03-30T22:00Z"]);
    expect(said(spanBounds("yesterday", now))).toEqual(["2026-03-28T23:00Z", "2026-03-29T22:00Z"]);
    expect(said(spanBounds("week", now))[0]).toBe("2026-03-23T23:00Z");
    expect(said(spanBounds("month", now))[0]).toBe("2026-02-28T23:00Z");
    expect(said(spanBounds("calendar", now, dayOf("2026-03-02T12:00:00Z"), dayOf("2026-03-04T12:00:00Z")))).toEqual(["2026-03-01T23:00Z", "2026-03-04T23:00Z"]);
  });
  it("says which days are meant", () => {
    const day = dayOf("2026-03-02T12:00:00Z");
    expect(spanWords(say("de"), "de", "calendar", now, day, day + 2)).toBe("2. März bis 4. März");
    expect(spanWords(say("en"), "en", "calendar", now, day, day)).toBe("2 March");
    expect(spanWords(say("en"), "en", "yesterday", now)).toBe("Yesterday, 29 March");
  });
  it("moves through the calendar with the keys", () => {
    const tuesday = dayOf("2026-03-10T12:00:00Z");
    expect(["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End", "a"].map((key) => stepDay(tuesday, key)))
      .toEqual([tuesday - 1, tuesday + 1, tuesday - 7, tuesday + 7, tuesday - 1, tuesday + 5, undefined]);
    expect(monthOf(tuesday)).toBe(dayOf("2026-03-01T12:00:00Z"));
  });
});

describe("a stretch of time", () => {
  const now = at("2026-06-10T14:30:40+02:00"), today = dayOf(now);
  it("does not reach into what is still to come", () => {
    expect([latestMinute(today, now), latestMinute(today - 1, now), latestMinute(today + 1, now)]).toEqual([14 * 60 + 28, 1439, -1]);
    const running = stretchBounds(today, 14 * 60 + 25, 30, now), past = stretchBounds(today, 9 * 60, 30, now);
    expect([hm(running.since, "de"), hm(running.until, "de")]).toEqual(["14:25", "14:29"]);
    expect([hm(past.since, "de"), hm(past.until, "de")]).toEqual(["09:00", "09:30"]);
  });
  it("begins a few seconds before a report", () => {
    expect([minuteOf(at("2026-06-10T09:07:05+02:00")), minuteOf(at("2026-06-10T09:07:45+02:00")), minuteOf(at("2026-06-10T00:00:05+02:00"))]).toEqual([9 * 60 + 6, 9 * 60 + 7, 0]);
  });
});
