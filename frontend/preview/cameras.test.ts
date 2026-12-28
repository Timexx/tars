import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Cameras, Report } from "../src/core/camera";
import { watched } from "../src/core/live";
import { suggest } from "../src/core/model";
import { drawing, type Wish } from "./cameras";
import { inventory } from "./homes";
import { World } from "./world";

beforeEach(() => { vi.useFakeTimers({ now: new Date(2026, 0, 6, 19, 0) }); vi.stubGlobal("window", globalThis); });
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

const world = (wish: Wish = "") => {
  const settings = suggest(inventory("house", "en"), "en");
  settings.features.guard = true;
  return new World("house", "en", settings, wish);
};
const list = (w: World, more: Record<string, unknown> = {}) => w.ask<{ reports: Report[]; more: boolean }>({ type: "tars/camera/list", count: 500, ...more });
const now = (w: World) => w.eyes.now as Cameras;
const recorded = (r: Report) => r.takes.some((t) => t.state === "there");

describe("the invented cameras", () => {
  it("lie in rooms of the home, have a state and are drawn", () => {
    const w = world(), c = now(w);
    expect(c.cameras.map((x) => [x.name, x.how])).toEqual([["Hallway", "recorder"], ["Terrace", "photos"]]);
    for (const camera of c.cameras) {
      expect(w.home.rooms.some((r) => r.id === camera.room), camera.id).toBe(true);
      expect(w.states[camera.entity]?.attributes.entity_picture).toMatch(/^data:image\/svg\+xml,/);
    }
    expect(watched(w.home).some((id) => id.startsWith("camera."))).toBe(false);
    expect(decodeURIComponent(drawing("hallway", 0.5))).toContain("viewBox=\"0 0 320 180\"");
  });
  it("tell what is open, newest first", async () => {
    const w = world(), c = now(w), { reports, more } = await list(w);
    expect([c.openCount, c.total, more]).toEqual([reports.filter((r) => !r.done).length, reports.length, false]);
    expect(c.last).toEqual(reports[0]);
    expect(reports.map((r) => r.at)).toEqual(reports.map((r) => r.at).sort().reverse());
    expect(reports.every((r) => r.takes.every((t) => (t.state === "deleted" || t.state === "missing" ? !t.photos.length && !t.bytes : t.photos.length > 0)))).toBe(true);
    expect(new Set(reports.flatMap((r) => r.takes.map((t) => t.state)))).toEqual(new Set(["there", "waiting", "missing", "deleted"]));
    // the camera with photos only has five of them and never a video
    const photos = reports.flatMap((r) => r.takes).filter((t) => t.camera === "cam_terrace" && t.state === "there");
    expect(photos.every((t) => t.photos.length === 5 && !t.video)).toBe(true);
  });
  it("hands out the list in parts", async () => {
    const w = world("many"), first = await list(w, { count: 20 }), next = await list(w, { count: 20, before: Date.parse(first.reports.at(-1)!.at) / 1000 });
    expect([first.reports.length, first.more, next.reports.length, now(w).total > 100]).toEqual([20, true, 20, true]);
    expect(Date.parse(next.reports[0].at)).toBeLessThan(Date.parse(first.reports.at(-1)!.at));
    const since = Date.now() / 1000 - 86400, day = await list(w, { since });
    const { times } = await w.ask<{ times: string[] }>({ type: "tars/camera/times", since, until: Date.now() / 1000 });
    expect(times).toEqual(day.reports.map((r) => r.at));
    expect((await list(w, { open: true })).reports.every((r) => !r.done)).toBe(true);
    expect(await w.ask({ type: "tars/camera/one", report: first.reports[3].id })).toEqual(first.reports[3]);
    expect(await w.ask({ type: "tars/camera/one", report: "nothing" })).toBeNull();
  });
  it("has the other ways it can be", async () => {
    expect(now(world("empty")).total).toBe(0);
    expect([now(world("one")).cameras.length, now(world("one")).openCount]).toEqual([1, 1]);
    expect(now(world("many")).cameras.length).toBe(5);
    const nobody = world("none");
    expect(nobody.eyes.now).toBeNull();
    await expect(list(nobody)).rejects.toThrow("Unknown command");
    const chosen = world("viewer");
    expect(now(chosen).keep).toBeUndefined();
    await expect(chosen.ask({ type: "tars/camera/delete", ids: [] })).rejects.toThrow("Unknown command");
    expect((await list(chosen)).reports.length).toBeGreaterThan(0);
  });
  it("ticks off and takes it back", async () => {
    const w = world(), before = now(w).openCount, one = now(w).open[0].id;
    expect(await w.ask({ type: "tars/camera/done", ids: [one], on: true })).toEqual({ ids: [one] });
    expect([now(w).openCount, now(w).open.some((r) => r.id === one)]).toEqual([before - 1, false]);
    await w.ask({ type: "tars/camera/done", ids: [one], on: false });
    expect(now(w).openCount).toBe(before);
    await w.ask({ type: "tars/camera/done", on: true });
    expect(now(w).openCount).toBe(0);
  });
  it("sees who moves while nobody is at home, and empties the list of the guard with the last tick", async () => {
    const w = world(), before = now(w).total;
    w.away();
    expect([w.home.guard?.state, now(w).films]).toEqual(["watching", "watch"]);
    w.play();
    await vi.advanceTimersByTimeAsync(8000);
    expect([now(w).total, now(w).open[0].takes[0].state, w.home.guard!.seen.length]).toEqual([before + 1, "waiting", 1]);
    await vi.advanceTimersByTimeAsync(3000);
    expect(now(w).open[0].takes[0].state).toBe("there");
    w.stop();
    await w.ask({ type: "tars/camera/done", on: true });
    expect([w.home.guard!.seen, w.home.messages.some((m) => m.id === "message_guard")]).toEqual([[], false]);
  });
  it("ticks everything off when the guard is told that all is good", async () => {
    const w = world();
    w.away();
    await w.ask({ type: "tars/home/guard", do: "good" });
    expect(now(w).openCount).toBe(0);
  });
  it("deletes recordings and keeps the lines", async () => {
    const w = world(), total = now(w).total, [first] = (await list(w)).reports.filter(recorded), used = now(w).keep!.space.bytes;
    expect(await w.ask({ type: "tars/camera/delete", ids: [first.id] })).toEqual({ count: 1 });
    const after = await w.ask<Report>({ type: "tars/camera/one", report: first.id });
    expect(after.takes.every((t) => t.state === "deleted" && !t.photos.length && !t.video && !t.bytes)).toBe(true);
    expect([now(w).total, now(w).keep!.space.bytes < used]).toEqual([total, true]);
  });
  it("says what a shorter time would delete, and then does", async () => {
    const w = world(), older = () => w.ask<{ count: number }>({ type: "tars/camera/older", months: 1 });
    expect((await older()).count).toBe(3);
    await w.ask({ type: "tars/camera/keep", months: 1 });
    expect([now(w).keep!.months, (await older()).count]).toEqual([1, 0]);
    expect(now(w).keep!.outlook.steps.map((s) => s.months)).toEqual([0, 1, 3, 6, 12]);
  });
  it("packs one export after the other, a video of an hour at most", async () => {
    const w = world(), until = Math.round(Date.now() / 1000), video = (camera: string, since: number, to = until) => w.ask({ type: "tars/camera/export", camera, since, until: to });
    await w.ask({ type: "tars/camera/export", ids: [now(w).open[0].id] });
    await expect(video("cam_hallway", until - 600)).rejects.toMatchObject({ code: "busy" });
    await vi.advanceTimersByTimeAsync(3000);
    await expect(video("cam_hallway", until - 3700)).rejects.toMatchObject({ code: "long" });
    await expect(video("cam_hallway", until - 60, until + 600)).rejects.toMatchObject({ code: "future" });
    await expect(video("cam_terrace", until - 600)).rejects.toMatchObject({ code: "no_recorder" });
    await video("cam_hallway", until - 600);
    await vi.advanceTimersByTimeAsync(3000);
    expect(now(w).keep!.exports.map((x) => x.state)).toEqual(["ready", "ready"]);
    expect(now(w).keep!.exports.every((x) => x.url && x.bytes > 0 && /\.zip$/.test(x.name))).toBe(true);
  });
  it("tries again only where something is missing", async () => {
    const w = world(), missing = (await list(w)).reports.find((r) => r.takes.some((t) => t.state === "missing"))!;
    expect(await w.ask({ type: "tars/camera/again", report: missing.id })).toEqual({ ok: true });
    await vi.advanceTimersByTimeAsync(3000);
    expect((await w.ask<Report>({ type: "tars/camera/one", report: missing.id })).takes.map((t) => t.state)).toEqual(["there"]);
    expect(await w.ask({ type: "tars/camera/again", report: missing.id })).toEqual({ ok: false });
  });
  it("rests where a guest is staying", () => {
    const w = world("many"), study = now(w).cameras.find((c) => c.id === "cam_study")!;
    expect(study.resting).toBeUndefined();
    w.settings.features.guests = true;
    w.settings.options.guests.rooms = [study.room!];
    w.hosts.begin(study.room!, ["Robin"]);
    expect(now(w).cameras.find((c) => c.id === "cam_study")!.resting).toBe(true);
    w.stop();
  });
  it("answers the live picture's questions", async () => {
    const w = world(), entity = now(w).cameras[0].entity;
    // nothing that could film in a test, so single pictures
    expect(await w.ask({ type: "camera/capabilities", entity_id: entity })).toEqual({ frontend_stream_types: [] });
    await expect(w.ask({ type: "camera/stream", entity_id: entity, format: "hls" })).rejects.toThrow();
    const heard: unknown[] = [], stop = await w.listen((c) => heard.push(c), { type: "tars/camera" });
    await vi.advanceTimersByTimeAsync(0);
    await w.ask({ type: "tars/camera/done", on: true });
    stop();
    expect(heard.map((c) => (c as Cameras).openCount)).toEqual([3, 0]);
  });
});
