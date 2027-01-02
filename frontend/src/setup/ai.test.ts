import { describe, expect, it } from "vitest";
import { laid, proposed, spare } from "../../preview/ai";
import { inventory } from "../../preview/homes";
import { PHASES, clock, dropRoom, isLamp, nameOf, suggest, type Settings } from "../core/model";
import { PARTS, leads, same, type Part, type Proposal } from "../core/review";
import { Store } from "../core/store";
import { say, type Key } from "../core/texts";
import { TarsAi } from "./ai";

const inv = inventory("house", "en"), t = say("en");
const start = () => { const s = suggest(inv, "en"); spare(s); s.options.guests.open = { study: ["living_room", "landing"] }; s.options.guests.shared = ["kitchen"]; s.options.wake = { room: "bedroom", lamps: ["bedside_left"] }; s.features.wake = true; return s; };
type Change = Partial<Record<Part, (s: Settings, taken: Part[]) => void>>;
const none = () => {}, suggests = (now: Settings, c: Change, id = "p"): Proposal => ({ id, way: "mcp", at: "", say: "", ...laid(now, { rooms: c.rooms ?? none, day: c.day ?? none, features: c.features ?? none, moments: c.moments ?? none, page: c.page ?? none }) });

// ------------------------------------------------------------------ the page without a browser: its templates as text

const flat = (x: any): string => {
  if (x === null || x === undefined || ["symbol", "function", "boolean"].includes(typeof x)) return "";
  if (typeof x !== "object") return String(x);
  if (Array.isArray(x)) return x.map(flat).join("");
  if (x.strings) return x.strings.map((s: string, i: number) => s + (i < x.values.length ? flat(x.values[i]) : "")).join("");
  return x.values ? flat(Array.from(x.values)) : "";
};
const words = (markup: string) => markup.replace(/<svg[\s\S]*?<\/svg>/g, "").replace(/<[^>]*>/g, "|").replace(/\s+/g, " ").replace(/(\| ?)+/g, "|");
/** The value of an attribute in the first template that has this in it. */
const value = (x: any, mark: string, name: string): any => {
  if (!x || typeof x !== "object") return undefined;
  if (x.strings) { const i = x.strings.findIndex((s: string) => s.includes(mark)); if (i >= 0) for (let k = i; k < x.values.length; k++) if (x.strings[k].endsWith(`${name}=`)) return x.values[k]; }
  for (const y of Array.isArray(x) ? x : (x.values ?? [])) { const found = value(y, mark, name); if (found !== undefined) return found; }
  return undefined;
};
function page(now: Settings, p: Proposal, off: Part[] = [], home = inv) {
  const el: any = new (TarsAi as any)(), said: unknown[][] = [];
  el.store = new Store(home, now, { page: "ai", done: true }); el.store.hears(p, { entrance: "open", ours: true });
  el.inSettings = true; el.ai = { accept: async (...x: unknown[]) => { said.push(x); return "ok"; } };
  el.willUpdate(new Map()); el._off = new Set(off);
  const tree = el.render(), html = flat(tree), out = /<section class="card block out"[\s\S]*?<\/section>/g;
  // what will happen, and what is only shown as left out
  return { html, happens: html.replace(out, ""), dimmed: (html.match(out) ?? []).join(""), blocked: value(tree, 'class="btn pri"', "?disabled"), yes: value(tree, 'class="btn pri"', "@click") as () => Promise<void>, said };
}
const choices = (p: Proposal) => Array.from({ length: 2 ** PARTS.length }, (_, n) => n).map((n) => PARTS.filter((_, i) => (n >> i) & 1)).filter((off) => off.every((x) => p.parts.includes(x)));

// ------------------------------------------------------------------ every difference, field by field

/** Where two settings differ, down to the last field. Lists are one field. */
function fields(a: any, b: any, at: string[] = []): string[][] {
  if (same(a, b)) return [];
  const deep = (x: unknown) => x !== null && typeof x === "object" && !Array.isArray(x);
  return deep(a) && deep(b) ? [...new Set([...Object.keys(a), ...Object.keys(b)])].flatMap((k) => fields(a[k], b[k], [...at, k])) : [at];
}
/** The finer settings, by where they are kept. Behind a * stands what they are about. */
const FINE = ["language", "look.picture", "look.animals", "messages.people.*", "house.curve.*", "house.hold", "house.power", "house.dusk", "house.up", "options.motion.each.*", "options.evening.level", "options.evening.until.*", "options.evening.offAt.*", "options.evening.morning", "options.wake.each.*", "options.wake.stays", "options.wake.home", "options.guests.wifi", "options.camera.cameras", "options.camera.watch", "options.camera.empty", "options.camera.sound", "options.camera.people", "options.camera.months"].map((x) => x.split("."));
const isFine = (at: string[]) => FINE.some((f) => f.every((k, i) => i >= at.length || k === "*" || k === at[i]) && at.length >= f.filter((k) => k !== "*").length);
/** Every single value that is another one now has to stand in the row of its own name. */
function rows(a: Settings, b: Settings, at: string[], html: string): string[] {
  const way = FINE.find((f) => f.every((k, i) => i >= at.length || k === "*" || k === at[i]))!, lost: string[] = [], star = way.indexOf("*");
  const get = (s: any, path: string[]) => path.reduce((x, k) => x?.[k], s), cams = at[2] === "cameras";
  const walk = (x: any, y: any, path: string[]) => {
    if (same(x, y)) return;
    const deep = [x, y].find((v) => v && typeof v === "object" && !Array.isArray(v)) ?? (cams && path.length === 3 ? {} : undefined);
    if (deep) { const o = (v: any) => (cams && Array.isArray(v) ? Object.fromEntries(v.map((c: any) => [c.id, c.rooms])) : (v ?? {})); for (const k of new Set([...Object.keys(o(x)), ...Object.keys(o(y))])) walk(o(x)[k], o(y)[k], [...path, k]); return; }
    if ([x, y].every((v) => v === undefined || v === false || v?.length === 0) && !cams) return;
    const about = cams ? path[3] : star < 0 ? "" : path[star], key = (cams ? path.slice(0, 3) : path.filter((_, i) => i !== star)).filter((k) => k !== "options").join("."), row = html.split("<li data-k=").find((r) => r.startsWith(`${key}/${about}>`)) ?? "", now = words(row.split('<b class="num">')[1]?.split("</b>")[0] ?? "");
    const says = (v: any): string[] => (v === undefined ? [""] : typeof v === "boolean" ? [t(v ? "review.yes" : "review.no")] : typeof v === "number" ? [clock(v), String(v), String(v / 60), v === 0 ? t("review.forever") : clock(v)] : Array.isArray(v) ? (v.length ? v.map((id) => b.rooms.find((r) => r.id === id)?.name ?? inv.people.find((p) => p.id === id)?.name ?? (inv.devices.some((d) => d.id === id) ? nameOf(b, inv.devices.find((d) => d.id === id)!) : t(`level.${id}` as Key))) : [cams ? t("cameras.everywhere") : t("review.none")]) : [""]);
    const need = says(y), ok = row && (Array.isArray(y) ? need.every((n) => now.includes(n)) : need.some((n) => now.includes(n)));
    if (!ok) lost.push(`${path.join(".")}: ${JSON.stringify(y)} in "${words(row).slice(0, 120)}"`);
  };
  walk(get(a, at), get(b, at), at);
  return lost;
}
/** What the page has to say about it, as pieces of its text. Whatever has no rule here fails. */
function missing(a: Settings, b: Settings, html: string): string[] {
  const lost: string[] = [], text = words(html), need = (what: string, ok: boolean) => { if (!ok) lost.push(what); };
  const name = (id: string) => nameOf(b, inv.devices.find((d) => d.id === id)!), room = (id: string) => (b.rooms.find((r) => r.id === id) ?? a.rooms.find((r) => r.id === id))!.name;
  const cards = html.split('<div class="room').slice(1), card = (id: string) => cards.find((c) => c.includes(`<b>${room(id)}</b>`)) ?? "";
  const line = (title: Key) => html.split("<h3>").find((x) => x.startsWith(t(title))) ?? "", feature = (f: string) => html.split('<div class="feat ').slice(1).find((x) => x.includes(`<b>${t(`feature.${f}` as Key)}</b>`)) ?? "";
  const option = (f: string, o: string) => feature(f).split("<li>").slice(1).find((x) => x.startsWith(`<span>${t(`opt.${f}.${o}` as Key)}</span>`)) ?? "";
  for (const at of fields(a, b)) {
    const [top, key, third] = at, where = at.join(".");
    if (isFine(at)) { lost.push(...rows(a, b, at, html)); continue; }
    if (where === "options.choreo.moments" || top === "roomModes") {
      const list = (s: Settings) => (top === "roomModes" ? s.roomModes : s.options.choreo.moments), title = (n: string) => html.split('<div class="room show ').slice(1).find((x) => x.includes(`<b>${n}</b>`)) ?? "";
      for (const m of list(b)) { const was = list(a).find((x) => x.id === m.id); if (!same(was, m)) need(`${where} ${m.name}`, title(m.name).includes(t(was ? "review.changed" : "review.new")) && title(m.name).includes(room(m.room))); }
      for (const m of list(a)) if (!list(b).some((x) => x.id === m.id)) need(`${where} gone ${m.name}`, title(m.name).includes(t("review.gone")));
      continue;
    }
    if (top === "rooms") {
      for (const r of b.rooms) { const was = a.rooms.find((x) => x.id === r.id); if (!was) need(`new ${r.name}`, card(r.id).includes(t("review.new"))); else { if (was.name !== r.name) need(`renamed ${r.name}`, card(r.id).includes(t("review.was", was.name))); if (was.floor !== r.floor) need(`floor ${r.name}`, card(r.id).includes(b.floors.find((f) => f.id === r.floor)!.name)); } }
      for (const r of a.rooms) if (!b.rooms.some((x) => x.id === r.id)) need(`gone ${r.name}`, card(r.id).includes(t("review.gone")));
      const stay = (x: Settings, y: Settings) => x.rooms.map((r) => r.id).filter((id) => y.rooms.some((r) => r.id === id));
      if (!same(stay(a, b), stay(b, a))) need("order", text.includes(t("review.order")));
    } else if (top === "devices" && (third === "room" || !a.devices[key])) { const to = b.devices[key].room; need(where, (to ? card(to) : line("review.homeless")).includes(name(key))); }
    else if (top === "devices" && third === "name") need(where, line("review.names").includes(name(key)));
    else if (top === "devices" && third === "hidden") need(where, line(b.devices[key].hidden ? "review.hidden" : "review.shown").includes(name(key)));
    else if (top === "devices" && third === "lamp") need(where, line(b.devices[key].lamp ? "review.lamps" : "review.sockets").includes(name(key)));
    else if (where.startsWith("house.plan") || where.startsWith("house.skip")) for (const phase of PHASES) {
      // a time that is left out is none, whatever it would be
      const kind = third as "work", when = (x: Settings) => (x.house.skip[kind].includes(phase) ? t("review.none") : clock(x.house.plan[kind][phase]));
      if (when(a) !== when(b)) need(`house.${kind}.${phase}`, text.includes(`${t(`phase.${phase}`)}|${when(a)}|${when(b)}`));
    }
    else if (where === "house.freeOwn") need(where, line("house.free").length > 0 || line("house.work").length > 0);
    else if (where === "house.freeDays") need(where, line("house.freedays").length > 0);
    else if (where.startsWith("house.modes")) need(where, text.includes(`${t(`mode.${third}` as Key)}|${t((b.house.modes as any)[third] ? "review.mode.on" : "review.mode.off")}`));
    else if (where.startsWith("messages.quiet")) need(where, words(line("review.quiet")).includes(clock((b.messages.quiet as any)[third])));
    else if (top === "features") need(where, feature(key).includes(t((b.features as any)[key] ? "review.on" : "review.off")));
    else if (top === "options") {
      const rooms = (x: Settings) => (third === "open" ? Object.values(x.options.guests.open).flat() : third === "cameras" ? x.options.camera.cameras.map((c) => c.id) : ((x.options as any)[key][third] as string[])), flat = third === "open" || third === "cameras", was = flat ? rooms(a) : (a.options as any)[key][third], is = flat ? rooms(b) : (b.options as any)[key][third], here = words(option(key, third));
      if (!Array.isArray(is)) { need(where, third === "room" ? here.includes(is ? room(is) : t("review.noroom")) : here.length > 0); continue; }
      const called = (id: string) => (a.rooms.concat(b.rooms).some((r) => r.id === id) ? room(id) : name(id));
      for (const id of is) if (!was.includes(id)) need(`${where} + ${id}`, here.includes(`+ ${called(id)}`));
      for (const id of was) if (!is.includes(id)) need(`${where} - ${id}`, here.includes(called(id)));
      if (is.length === was.length && is.every((id: string) => was.includes(id))) need(`${where} order`, here.includes(t("review.reordered")));
    } else lost.push(`no rule for ${where}`);
  }
  // and what it brings about without being a field: the lamps guests can switch from now on
  const reach = (s: Settings) => (s.features.guests ? inv.devices.filter((d) => isLamp(d, s) && !s.devices[d.id]?.hidden && [...s.options.guests.rooms, ...s.options.guests.shared].includes(s.devices[d.id]?.room ?? "")).map((d) => d.id) : []);
  const hint = html.split("Your guests can then switch this as well")[1]?.split("</p>")[0] ?? "";
  for (const id of reach(b)) if (!reach(a).includes(id)) need(`guests can switch ${id}`, hint.includes(name(id)));
  if (!a.features.guests && b.features.guests) for (const id of Object.values(b.options.guests.open).flat()) need(`dark at night ${id}`, option("guests", "open").includes(room(id)));
  return lost;
}

const NOOK = { id: "nook", name: "Nook", icon: "mdi:sofa", groups: [] };
/** Who leaves a room leaves its groups. */
const put = (s: Settings, id: string, room: string) => { s.devices[id].room = room; for (const r of s.rooms) for (const g of r.groups) g.devices = g.devices.filter((d) => d !== id); };
const nook = (s: Settings) => { s.rooms.push(structuredClone(NOOK)); put(s, "reading_lamp", "nook"); };
const PROPOSALS: Record<string, Change> = {
  "guest access goes on, and more": { rooms: (s) => { put(s, "reading_lamp", "study"); s.rooms.find((r) => r.id === "kitchen")!.name = "Cookery"; }, day: (s) => { s.house.plan.work.waking += 15; s.house.freeOwn = true; }, features: (s) => { s.features.guests = true; s.house.modes.guests = true; } },
  "guest access goes on alone": { features: (s) => { s.features.guests = true; s.house.modes.guests = true; } },
  "rooms go away": { rooms: (s) => { dropRoom(s, "bedroom"); dropRoom(s, "landing"); }, day: (s) => { s.messages.quiet.from = 1200; }, features: (s) => { s.options.motion.minutes = 9; } },
  "a feature needs a new room": { rooms: (s) => nook(s), features: (s, parts) => { if (parts.includes("rooms")) s.options.climate.rooms.push("nook"); } },
  "a room is the same with another name": { rooms: (s) => { s.rooms.find((r) => r.id === "hallway")!.name = "Entrance"; s.rooms.reverse(); }, features: (s) => { s.options.motion.rooms = s.options.motion.rooms.filter((r) => r !== "hallway"); s.options.wake.room = "study"; s.options.climate.from = 35; } },
  "a time that was left out": { day: (s) => { s.house.skip.free = []; s.house.freeOwn = true; s.house.plan.free.waking += 45; }, features: (s) => { s.features.sound = true; } },
  "devices and days": { rooms: (s) => { s.devices.desk_lamp.name = "Lamp of Kim"; s.devices.arc_lamp.hidden = true; const plug = inv.devices.find((d) => d.kind === "plug" && !s.devices[d.id].lamp)!.id; s.devices[plug].lamp = true; }, day: (s) => { s.house.freeDays = [0, 6]; s.house.freeOwn = true; s.house.plan.free.night += 20; s.house.modes.party = true; } },
  "features and their options": { features: (s) => { s.features.motion = false; s.features.guard = true; s.features.follow = true; s.options.guard.robot = !s.options.guard.robot; s.options.follow.lamps = [...s.options.follow.lamps].reverse().slice(1); s.options.evening.when = "evening"; } },
  "every finer setting": {
    rooms: (s) => { dropRoom(s, "landing"); },
    day: (s) => { s.house.curve.evening = { level: 41, kelvin: 2300 }; s.house.hold = "hour"; s.house.power = "stay"; s.house.dusk = !s.house.dusk; s.house.up = { rooms: ["bathroom"], from: 310 }; s.messages.people[inv.people[0].id] = ["danger", "quiet"]; },
    features: (s) => {
      s.options.motion.each = { kitchen: { after: 45, lux: 77, bright: 300, empty: true, away: true }, hallway: { back: { minutes: 21, with: "living_room" } } };
      s.options.evening = { ...s.options.evening, level: 33, until: { work: 1385, free: 1445 }, morning: { from: 335, until: "light", lamps: s.options.evening.on.slice(0, 1) }, offAt: { work: 1395, free: 1455 } };
      s.options.wake = { ...s.options.wake, each: { bedside_left: { after: 6, most: 44 } }, stays: 25, home: true };
      s.options.guests.wifi = "Guests only"; s.features.camera = true; s.options.camera = { cameras: [{ id: "hallway_camera", rooms: ["hallway"] }, { id: "terrace_camera", rooms: [] }], watch: false, empty: true, sound: true, people: [inv.people[0].id], months: 3 };
    },
    moments: (s) => { s.options.choreo.moments.push({ id: "film", name: "Film", icon: "film", room: "living_room", plays: "button", tracks: [{ id: "g", name: "1", lamps: ["sofa_strip"] }], on: [{ id: "s", track: "g", at: 0, len: 1000, to: "look" }], looks: { all: { sofa_strip: { bri: 10 } } } }); s.roomModes.push({ id: "quiet", name: "Quiet", icon: "own", room: "bedroom", light: { bedside_left: { bri: 5 } }, candle: [], motion: "use" }); },
    page: (s) => { s.look = { picture: "sea", animals: !s.look.animals }; s.language = "de"; },
  },
  "only the order": { features: (s) => { s.options.motion.rooms.reverse(); s.options.motion.minutes = 9; } },
};

describe("the page says everything that happens, for every choice of switches", () => {
  const all: [string, Settings, Proposal][] = Object.entries(PROPOSALS).map(([name, c]) => { const now = start(); return [name, now, suggests(now, c)]; });
  const now = start(); all.push(["what the preview suggests", now, proposed(new Store(inv, now, { page: "ai", done: true }), "mcp", "en")]);
  // guests are there already, and a room next to theirs goes away
  const there = start(); there.features.guests = true; all.push(["guests are here already", there, suggests(there, { rooms: (s) => { dropRoom(s, "landing"); put(s, "arc_lamp", "study"); }, features: (s) => { s.features.guests = false; } })]);
  it.each(all)("%s", (_, before, p) => {
    expect(p.parts.length).toBeGreaterThan(0);
    for (const off of choices(p)) {
      const on = p.parts.filter((x) => !off.includes(x)), result = leads(p, on)?.settings ?? before, shown = page(before, p, off);
      expect.soft(missing(before, result, shown.happens), `without ${off.join(" and ") || "nothing"}`).toEqual([]);
      // the yes is possible if and only if something changes
      expect.soft(shown.blocked, `accept without ${off.join(" and ") || "nothing"}`).toBe(same(result, before) && !leads(p, on)?.scenes?.length);
    }
  });
});

describe("the blocks", () => {
  it("say what changes along where nobody has a switch, and only as long as it does", () => {
    const now = start(), p = suggests(now, { day: (s) => { s.messages.quiet.from = 1200; }, features: PROPOSALS["guest access goes on alone"].features });
    const along = (off: Part[]) => page(now, p, off).happens.split(t("review.along"))[1]?.split("</section>")[0];
    expect(p.parts).toEqual(["day", "features"]);
    expect(along(["day"])).toContain(t("review.mode.on"));
    expect(along(["day"])).toContain("Desk lamp"); // rooms have no block here at all
    expect(along([])).not.toContain(t("review.mode.on")); // it stands in the block of the day
    expect(along(["features"])).toBeUndefined();
  });
  it("name the other one when they only work together", () => {
    const now = start(), p = suggests(now, PROPOSALS["a feature needs a new room"]), alone = page(now, p, ["rooms"]);
    expect(p.parts).toEqual(["rooms", "features"]);
    expect(words(alone.happens)).toContain(t("review.with", t("review.part.rooms")));
    expect([alone.blocked, page(now, p).blocked]).toEqual([true, false]);
    // the one that is off still shows what it would bring
    expect(alone.dimmed).toContain("Nook");
  });
  it("use the names of the result that is shown", () => {
    const now = start(), p = suggests(now, { rooms: (s) => { s.rooms.find((r) => r.id === "study")!.name = "Library"; }, features: (s) => { s.options.climate.rooms = [...s.options.climate.rooms, "study"]; } });
    expect(page(now, p).happens).toContain("+ Library");
    const left = page(now, p, ["rooms"]);
    expect([left.happens.includes("+ Study"), left.happens.includes("Library"), left.dimmed.includes("Library")]).toEqual([true, false, true]);
  });
  it("a yes names the result of the switches as they are", async () => {
    const now = start(), p = suggests(now, PROPOSALS["guest access goes on, and more"]);
    for (const off of choices(p).filter((x) => x.length < p.parts.length)) {
      const on = p.parts.filter((x) => !off.includes(x)), shown = page(now, p, off);
      await shown.yes();
      expect(shown.said).toEqual([["p", on, leads(p, on)!.seal, t("review.done")]]);
    }
  });
  it("can't be accepted when something can't be shown, but only for the choice that brings it", () => {
    const now = start(), p = suggests(now, { rooms: (s) => { s.devices.new_lamp = { room: "study" }; }, day: (s) => { s.messages.quiet.from = 1200; } });
    expect([page(now, p).blocked, page(now, p).html.includes(t("review.strange"))]).toEqual([true, true]);
    expect([page(now, p, ["rooms"]).blocked, page(now, p, ["rooms"]).html.includes(t("review.strange"))]).toEqual([false, false]);
    const known = { ...inv, devices: [...inv.devices, { id: "new_lamp", name: "New lamp", kind: "light" as const }] };
    expect([page(now, p, [], known).blocked, page(now, p, [], known).happens.includes("New lamp")]).toEqual([false, true]);
  });
  it("there are none when nothing changes that anybody would notice", () => {
    const now = start(), plug = inv.devices.find((d) => d.kind === "plug" && !now.devices[d.id].lamp)!.id;
    for (const p of [suggests(now, {}), suggests(now, { rooms: (s) => { s.devices[plug].lamp = false; } })]) {
      const shown = page(now, p); expect(shown.html).toContain(t("review.nothing")); expect(shown.html).not.toContain('role="switch"');
    }
    const old = page(now, { ...suggests(now, {}), settings: null, seal: null }); expect(old.html).toContain(t("review.old"));
  });
});
