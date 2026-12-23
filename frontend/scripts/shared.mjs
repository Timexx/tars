// Writes what both languages are checked against: tests/shared/curve.json and settings.json.
// Only after a deliberate change, see tests/shared/README.md.
import { writeFileSync } from "node:fs";
import { createServer } from "vite";
import { yaml } from "../vite.preview.config.ts";

const vite = await createServer({ configFile: false, root: new URL("..", import.meta.url).pathname, server: { middlewareMode: true }, appType: "custom", logLevel: "error", plugins: [yaml] });
const { lightAt } = await vite.ssrLoadModule("/src/core/curve.ts");
const { CURVE, suggest } = await vite.ssrLoadModule("/src/core/model.ts");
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
writeFileSync(new URL("../../tests/shared/curve.json", import.meta.url), `${JSON.stringify({ curve: CURVE }).slice(0, -1)},"cases":[\n${cases.map((c) => JSON.stringify(c)).join(",\n")}\n]}\n`);
const { inventory } = await vite.ssrLoadModule("/preview/homes.ts");
for (const [home, lang] of [["house", "en"], ["flat", "de"]]) writeFileSync(new URL(`../../tests/shared/settings${home === "house" ? "" : `_${home}`}.json`, import.meta.url), `${JSON.stringify(suggest(inventory(home, lang), lang), null, 1)}\n`);
await vite.close();
console.log(cases.length, "cases");
