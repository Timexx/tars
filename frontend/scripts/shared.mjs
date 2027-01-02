// Writes what both languages are checked against: curve.json, decisions.json, moments.json and settings.json in tests/shared.
// Only after a deliberate change, see tests/shared/README.md.
import { writeFileSync } from "node:fs";
import { createServer } from "vite";
import { yaml } from "../vite.preview.config.ts";

const vite = await createServer({ configFile: false, root: new URL("..", import.meta.url).pathname, server: { middlewareMode: true }, appType: "custom", logLevel: "error", plugins: [yaml] });
const { lightAt } = await vite.ssrLoadModule("/src/core/curve.ts");
const { CURVE, FEATURES, PHASES, cover, keep, keptLamps, outcome, suggest, takeOver } = await vite.ssrLoadModule("/src/core/model.ts");
const plans = [
  { early: 330, waking: 390, active: 420, day: 510, evening: 1080, winddown: 1290, night: 1380 },
  { early: 420, waking: 540, active: 560, day: 700, evening: 1100, winddown: 1420, night: 1530 }, // up late, to bed after midnight
  { early: 195, waking: 210, active: 225, day: 240, evening: 255, winddown: 270, night: 285 }, // as tight as it gets
  { early: 330, waking: 390, active: 390, day: 390, evening: 1080, winddown: 1080, night: 1380 }, // some at the same time
];
const skips = [[], ["waking"], ["early", "night"], ["early", "waking", "active", "day", "evening"]], cases = [];
for (const plan of plans) for (const skip of skips) for (const mode of ["normal", "holiday", "guests", "party", "away"])
  for (const minute of mode === "away" ? [600] : [180, 200, 212, 233, 262, 281, 333, 397, 405, 424, 471, 530, 547, 566, 720, 1085, 1111, 1139, 1297, 1383, 1431, 1534, 1619])
    cases.push({ plan, skip, mode, minute, light: lightAt(plan, skip, CURVE, minute, mode) ?? null });
// it gets dark before the evening begins, while it begins, and long after
for (const plan of plans.slice(0, 2)) for (const sunset of [960, 1095, 1290]) for (const mode of ["normal", "guests", "party"]) for (const minute of [185, 420, 899, 931, 960, 1020, 1085, 1100, 1139, 1261, 1297, 1383])
  cases.push({ plan, skip: [], mode, minute, sunset, light: lightAt(plan, [], CURVE, minute, mode, sunset) ?? null });
writeFileSync(new URL("../../tests/shared/curve.json", import.meta.url), `${JSON.stringify({ curve: CURVE }).slice(0, -1)},"cases":[\n${cases.map((c) => JSON.stringify(c)).join(",\n")}\n]}\n`);
const { inventory } = await vite.ssrLoadModule("/preview/homes.ts");
for (const [home, lang] of [["house", "en"], ["flat", "de"]]) writeFileSync(new URL(`../../tests/shared/settings${home === "house" ? "" : `_${home}`}.json`, import.meta.url), `${JSON.stringify(suggest(inventory(home, lang), lang), null, 1)}\n`);

// random homes with random decisions, always the same ones
let seed = 11;
const rnd = (n) => (seed = (seed * 48271) % 2147483647) % n, some = (list) => list[rnd(list.length)];
const inv = inventory("house", "en"), kinds = Object.fromEntries(inv.devices.map((d) => [d.id, d.kind])), lamps = inv.devices.filter((d) => d.kind === "light").map((d) => d.id), decisions = [], start = suggest(inv, "en"), same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
for (let i = 0; i < 400; i++) {
  const found = Array.from({ length: 1 + rnd(4) }, (_, k) => ({ id: `f${k}`, fingerprint: `${rnd(9)}`, verdict: some(["clash", "clash", "clash", "more", "unsure", "hand", "safety", "off", "other"]), lamps: Array.from({ length: rnd(4) }, () => some(lamps)), match: some([undefined, { by: "motion" }, { by: "wake" }, { by: "curve" }, { by: "phase", phase: some(PHASES), ...(rnd(3) ? {} : { until: some(PHASES) }) }]) }));
  const home = { ...inv, found }, s = suggest(home, "en");
  for (let k = 0; k < 6; k++) {
    const f = some(found), room = some(s.rooms).id;
    if (rnd(3) === 0) keep(home, s, f); else if (rnd(2)) takeOver(home, s, f, !!rnd(2)); else if (rnd(2)) s.features[some(FEATURES)] = !!rnd(2); else s.house.skip[some(["work", "free"])] = rnd(2) ? [some(PHASES)] : [];
    if (rnd(6) === 0) for (const d of Object.values(s.devices)) if (d.room === room && rnd(2)) { if (rnd(2)) delete d.room; else d.hidden = true; }
    if (rnd(5) === 0) (s.others[f.id] ??= { do: "keep" }).lamps = [some(lamps)];
    if (rnd(12) === 0) f.fingerprint += "x"; // changed in Home Assistant in the meantime
  }
  const { devices, features, house: { skip }, options: { motion, wake, evening, follow }, others } = s;
  decisions.push({ found, moved: Object.fromEntries(Object.entries(devices).filter(([id, d]) => !same(d, start.devices[id]))), features, skip, options: { motion: { rooms: motion.rooms, without: motion.without }, wake: { lamps: wake.lamps }, evening: { on: evening.on, off: evening.off }, follow }, others, cover: found.map((f) => cover(home, s, f)), outcome: found.map((f) => outcome(home, s, f)), kept: [...keptLamps(home, s)].sort() });
}
writeFileSync(new URL("../../tests/shared/decisions.json", import.meta.url), `${JSON.stringify({ kinds, rooms: start.rooms.map((x) => x.id), devices: start.devices }).slice(0, -1)},"cases":[\n${decisions.map((c) => JSON.stringify(c)).join(",\n")}\n]}\n`);

// light moments: proposals for every room, some of them changed at random, seen at random points in time
const { resolve, value, lengthOf } = await vite.ssrLoadModule("/src/core/moment.ts"), { TEMPLATES, compose } = await vite.ssrLoadModule("/src/core/compose.ts"), { say } = await vite.ssrLoadModule("/src/core/texts.ts");
const goal = () => some([{ off: true }, { day: 1 + rnd(200) }, { day: 1 + rnd(200), kelvin: 1000 + rnd(11000) }, { bri: 1 + rnd(100) }, { bri: 1 + rnd(100), kelvin: 1000 + rnd(11000) }, { bri: 1 + rnd(100), rgb: [rnd(256), rnd(256), rnd(256)] }]);
const moments = [];
for (const room of start.rooms) for (const kind of TEMPLATES) for (let i = 0; i < 4; i++) {
  const m = { ...compose(kind, inv, start, room.id, say("en")), id: `m${moments.length}` }, all = m.tracks.flatMap((x) => x.lamps);
  if (!all.length) continue;
  if (i) {
    for (const lamp of all) if (rnd(3) === 0) (m.looks[rnd(2) ? "all" : some(PHASES)] ??= {})[lamp] = goal();
    for (let k = rnd(4); k > 0; k--) m.on.push({ id: `x${k}`, track: some(m.tracks).id, at: rnd(5000), len: some([0, rnd(3000)]), to: some(["look", "off", goal()]), ...(m.plays === "room" && rnd(3) === 0 ? { stay: true } : {}) });
    if (m.plays === "room" && rnd(2)) m.off = m.tracks.map((x, n) => ({ id: `o${n}`, track: x.id, at: rnd(900), len: rnd(4000), to: rnd(4) ? "off" : goal() }));
  }
  const phase = some([...PHASES, undefined]), light = { level: 1 + rnd(100), kelvin: 1800 + rnd(4700) }, on = m.plays !== "room" || !!rnd(3), cues = resolve(m, on, phase, light), end = lengthOf(cues), before = some([{ on: false, level: 0 }, { on: true, level: 1 + rnd(100), kelvin: 2000 + rnd(4000) }, { on: true, level: 1 + rnd(100), rgb: [rnd(256), rnd(256), rnd(256)] }, { on: true, level: 1 + rnd(100) }]);
  moments.push({ moment: m, on, phase: phase ?? null, light, before, cues, values: Array.from({ length: 6 }, () => ({ lamp: some(all), t: rnd(end + 200) })).map((v) => ({ ...v, now: value(cues, v.lamp, v.t, before) })) });
}
writeFileSync(new URL("../../tests/shared/moments.json", import.meta.url), `{"cases":[\n${moments.map((c) => JSON.stringify(c)).join(",\n")}\n]}\n`);
await vite.close();
console.log(cases.length, "lights,", decisions.length, "decisions,", moments.length, "light moments");
