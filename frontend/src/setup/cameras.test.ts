import { describe, expect, it, vi } from "vitest";
import { device, inventory } from "../../preview/homes";
import { flow, SECTIONS } from "../core/flow";
import { dropRoom, filming, forget, missing, suggest, type Inventory, type Settings } from "../core/model";
import { review } from "../core/review";
import { Store } from "../core/store";
import { say } from "../core/texts";
import { TarsCameras } from "./cameras";
import type { Space } from "../core/camera";
import type { Actions } from "./page";

const t = say("en");
/** The flat with cameras of its own, written as dev/homes/*.yaml writes them */
const home = (...entries: Record<string, unknown>[]): Inventory => {
  const inv = inventory("flat", "en");
  inv.devices = [...inv.devices.filter((d) => d.kind !== "camera"), ...entries.map((e) => device(e, String(e.id)))];
  return inv;
};
const hall = { id: "hall_cam", area: "hallway", kind: "camera", how: "video" };
const kitchen = { id: "kitchen_cam", area: "kitchen", kind: "camera", how: "photos" };
const bed = { id: "bed_cam", area: "bedroom", kind: "camera", how: "recorder", by: "UniFi Protect" };
const chosen = (s: Settings) => s.options.camera.cameras;

describe("what is suggested for cameras", () => {
  it("reads an entry of the demo homes", () => {
    expect(device(bed, "Bed")).toMatchObject({ kind: "camera", entities: { main: "camera.bed_cam" }, camera: { how: "recorder", by: "UniFi Protect", saves: false } });
    expect(device({ id: "lamp", kind: "light" }, "Lamp")).not.toHaveProperty("camera");
  });
  it("is off, records in both cases, without sound, for nobody else, and keeps everything", () => {
    const s = suggest(home(hall), "en");
    expect(s.features.camera).toBe(false);
    expect(s.options.camera).toEqual({ cameras: [{ id: "hall_cam", rooms: [] }], watch: true, empty: true, sound: false, people: [], months: 0 });
  });
  it("leaves out where people sleep or wash, also without an icon that says so", () => {
    const inv = home(hall, bed, { id: "bath_cam", area: "bathroom", kind: "camera" });
    expect(chosen(suggest(inv, "en")).map((c) => c.id)).toEqual(["hall_cam"]);
    const s = suggest(inv, "en");
    s.rooms.find((r) => r.id === "hallway")!.name = "Schlafzimmer";
    expect(filming(inv, s.devices, s.rooms)).toEqual([]);
  });
  it("gives each of several its own room, as far as a sensor is there", () => {
    const inv = home(hall, kitchen, { id: "living_cam", area: "living_room", kind: "camera" });
    inv.devices = inv.devices.filter((d) => d.kind === "camera" || !(d.area === "living_room" && ["motion", "presence", "contact"].includes(d.kind)));
    expect(Object.fromEntries(chosen(suggest(inv, "en")).map((c) => [c.id, c.rooms]))).toEqual({ hall_cam: ["hallway"], kitchen_cam: ["kitchen"], living_cam: [] });
  });
  it("needs a camera", () => {
    expect(missing("camera", home())).toBe("camera");
    expect(missing("camera", home(hall))).toBeUndefined();
  });
});

describe("a room that goes", () => {
  const start = () => { const inv = home(hall, kitchen), s = suggest(inv, "en"); s.options.camera.cameras = [{ id: "hall_cam", rooms: ["hallway"] }, { id: "kitchen_cam", rooms: ["hallway", "kitchen"] }, { id: "other", rooms: [] }]; return { inv, s }; };
  it("takes a camera along that looked out only for it: no room would mean everything", () => {
    const { s } = start();
    forget(s, "hallway");
    expect(chosen(s)).toEqual([{ id: "kitchen_cam", rooms: ["kitchen"] }, { id: "other", rooms: [] }]);
  });
  it("hands over to the room that takes it in", () => {
    const { s } = start();
    dropRoom(s, "hallway", "kitchen");
    expect(chosen(s)).toEqual([{ id: "hall_cam", rooms: ["kitchen"] }, { id: "kitchen_cam", rooms: ["kitchen"] }, { id: "other", rooms: [] }]);
  });
  it("is shown with the camera that stops, and is nothing unseen", () => {
    const { inv, s } = start(), after = structuredClone(s);
    dropRoom(after, "hallway");
    const r = review(inv, s, after);
    expect(r.unseen).toEqual([]);
    expect(r.features.find((f) => f.feature === "camera")?.options).toEqual([]);
    expect(r.features.find((f) => f.feature === "camera")?.finer).toEqual([
      { key: "camera.cameras", unit: "where", about: { of: "device", id: "hall_cam" }, was: ["hallway"], is: undefined },
      { key: "camera.cameras", unit: "where", about: { of: "device", id: "kitchen_cam" }, was: ["hallway", "kitchen"], is: ["kitchen"] },
    ]);
  });
  it("says all a proposal does to the cameras, and never lets somebody in whom nobody knows", () => {
    const { inv, s } = start();
    for (const [change, where] of [
      [(x: Settings) => (x.options.camera.sound = true), "camera.sound"],
      [(x: Settings) => x.options.camera.cameras.pop(), "camera.cameras"],
    ] as const) {
      const after = structuredClone(s);
      change(after);
      const r = review(inv, s, after);
      expect([r.unseen, r.features.find((f) => f.feature === "camera")!.finer.map((d) => d.key)]).toEqual([[], [where]]);
    }
    const on = structuredClone(s); on.features.camera = true;
    // one that begins to film says everything it films, where, and when
    expect(review(inv, s, on).features.find((f) => f.feature === "camera")!.finer.map((d) => d.key)).toEqual(expect.arrayContaining(["camera.cameras", "camera.watch"]));
    on.options.camera.people.push("somebody");
    expect(review(inv, s, on).unseen).toEqual(["camera.people.unknown"]);
  });
});

/** Everything a template says, and what a tap on the button with this text does */
const text = (x: any): string => (x === null || typeof x !== "object" ? (typeof x === "string" || typeof x === "number" ? String(x) : "") : Array.isArray(x) ? x.map(text).join("") : [...(x.strings ?? []), ...(x.values ?? [])].map(text).join(""));
const button = (x: any, label: string): ((e?: unknown) => void) | undefined => {
  if (!x || typeof x !== "object") return undefined;
  for (const y of Array.isArray(x) ? x : (x.values ?? [])) { const found = button(y, label); if (found) return found; }
  // one template can hold several buttons: what stands between one tap and the next belongs to it
  const taps = (x.strings ?? []).flatMap((s: string, i: number) => (s.endsWith("@click=") ? [i] : []));
  const at = taps.find((i: number, n: number) => { const end = taps[n + 1] ?? x.values.length; return text([x.strings.slice(i + 1, end + 1), x.values.slice(i + 1, end)]).includes(label); });
  return at === undefined ? undefined : x.values[at];
};
const open = (act: Partial<Actions> = {}, inv = home(hall, kitchen), done = true) => {
  const s = suggest(inv, "en");
  s.features.camera = true;
  const el: any = new (TarsCameras as any)();
  el.store = new Store(inv, s, { page: "cameras", done });
  el.act = act;
  const told: string[] = [];
  el.addEventListener("told", (e: CustomEvent<string>) => told.push(e.detail));
  return { el, store: el.store as Store, told };
};
const from = { currentTarget: { querySelector: () => null } };

describe("the page of the cameras", () => {
  it("has its own place once the feature is on, and is a question of the setup", () => {
    const s = suggest(home(hall), "en");
    expect(SECTIONS.map((x) => x.id).indexOf("cameras")).toBe(SECTIONS.map((x) => x.id).indexOf("modes") + 1);
    expect(flow(s, { page: "language", done: false })).not.toContain("ask:camera");
    s.features.camera = true;
    expect(flow(s, { page: "language", done: false })).toContain("ask:camera");
  });
  it("says what each camera can do", () => {
    const { el } = open({}, home(hall, kitchen, bed, { id: "door_cam", area: "hallway", kind: "camera", how: "video", saves: true }));
    const said = text(el.render());
    for (const line of [t("cameras.how.video"), t("cameras.how.photos"), t("cameras.how.saves"), t("cameras.how.recorder", "UniFi Protect")]) expect(said).toContain(line);
  });
  it("switches a camera off and on again", () => {
    const { el, store } = open(), cam = store.inv.devices.find((d) => d.id === "hall_cam")!;
    el.film(cam, false, from.currentTarget);
    expect(chosen(store.s).map((c) => c.id)).toEqual(["kitchen_cam"]);
    el.film(cam, true, from.currentTarget);
    expect(chosen(store.s).at(-1)).toEqual({ id: "hall_cam", rooms: ["hallway"] });
  });
  it("never takes the last room away by a tap, that would mean everywhere", () => {
    const { el, store, told } = open();
    button(el.moves(store.inv.devices.find((d) => d.id === "hall_cam"), ["hallway"]), "Hallway")!();
    expect(chosen(store.s).find((c) => c.id === "hall_cam")!.rooms).toEqual(["hallway"]);
    expect(told).toEqual([t("cameras.certain.last")]);
  });
  const kept = (el: any) => el.kept().values as [Space, string, (m: number) => Promise<number>, (m: number) => void];
  it("shows the disk and sets how long recordings stay, here and nowhere else", async () => {
    const older = vi.fn(async (months: number) => (months === 3 ? 4 : 0)), space: Space = { months: 6, space: { takes: 2, bytes: 5e6, free: 5e9, total: 9e9, low: false }, outlook: { week: 1, size: 1, rough: true, steps: [] }, exports: [], lost: [] };
    const { el, store } = open({ older, space: async () => space });
    await el.look();
    // what is chosen here counts, also while the server does not know it yet
    expect(kept(el)[0]).toEqual({ ...space, months: 0 });
    expect(await kept(el)[2](3)).toBe(4);
    kept(el)[3](3);
    expect(store.s.options.camera.months).toBe(3);
    expect(kept(el)[0].months).toBe(3);
  });
  it("lets the time be chosen before there is anything to delete", async () => {
    const older = vi.fn(async () => { throw new Error("Unknown command."); }), space = vi.fn(async () => { throw new Error("Unknown command."); });
    const { el } = open({ older, space }, home(hall), false);
    await el.look();
    expect(space).not.toHaveBeenCalled();
    expect(await kept(el)[2](1)).toBe(0);
    expect(kept(el)[0].space.total).toBe(0);
    const running = open({ space }).el;
    await running.look(); // TARS is just starting
    expect(kept(running)[0].space.total).toBe(0);
  });
  it("says that a video goes when its sound can't be taken out, and when that has happened", async () => {
    let lost: string[] = [];
    const { el, store } = open({ space: async () => ({ lost }) as Space });
    expect(text(el.render())).toContain(t("cameras.sound.lost"));
    lost = ["Hallway"];
    await el.look();
    expect(text(el.render())).toContain(t("cameras.sound.losing", "Hallway"));
    expect(text(el.render())).not.toContain(t("cameras.sound.lost"));
    lost = ["Hallway", "Terrace"];
    await el.look();
    expect(text(el.render())).toContain(t("cameras.sound.losing.n", "Hallway, Terrace"));
    store.change((s) => (s.options.camera.sound = true)); // with sound every video is kept
    expect(text(el.render())).toContain(t("cameras.sound.hint"));
    expect(text(el.render())).not.toContain("Hallway, Terrace");
  });
  it("offers to try it out only once TARS is running, and says what comes next", async () => {
    const tryCameras = vi.fn(async () => {});
    expect(text(open({ tryCameras }, home(hall), false).el.render())).not.toContain(t("cameras.try.sub"));
    const { el } = open({ tryCameras });
    button(el.render(), t("cameras.try.go"))!();
    await Promise.resolve();
    expect(tryCameras).toHaveBeenCalled();
    expect(text(el.render())).toContain(t("cameras.try.done"));
  });
  it("offers to switch the watch on where it is missing", () => {
    const { el, store } = open();
    expect(text(el.render())).toContain(t("cameras.watch.off"));
    button(el.render(), t("cameras.watch.on"))!();
    expect(store.s.features.guard).toBe(true);
  });
  it("is honest where TARS can't know whether somebody is at home", () => {
    const inv = home(hall), [first] = inv.people;
    expect(text(open({}, inv).el.render())).toContain(t("cameras.empty.phoneless"));
    // one is enough: TARS never films somebody who may be at home
    inv.people = [{ id: first.id, name: first.name }, { id: "kim", name: "Kim", tracked: true }];
    expect(text(open({}, inv).el.render())).toContain(t("cameras.empty.unsure", first.name));
    inv.people = inv.people.map(({ id, name }) => ({ id, name }));
    expect(text(open({}, inv).el.render())).toContain(t("cameras.empty.nophone"));
    inv.people = [];
    expect(text(open({}, inv).el.render())).toContain(t("cameras.empty.nophone"));
  });
});
