// The two rows of what is different today: what they say, and what they ask for.
import { describe, expect, it } from "vitest";
import type { EveningTime, Home } from "../core/home";
import { say } from "../core/texts";
import type { Ctx } from "./ctx";
import { eveningRow } from "./evening";

const at = (time: string, day = 7) => new Date(`2027-01-0${day}T${time}:00`).toISOString();
const evening = (more: Partial<EveningTime> = {}): EveningTime => ({ is: "evening", from: at("16:30"), to: at("22:45"), most: at("03:45", 8), lamps: { a: at("22:45"), b: at("22:45") }, ...more });
type Asked = { type: string; lamps?: string[]; to?: string | null };

function page(now: string, e: EveningTime | null, on: string[] = [], away = false) {
  const asked: Asked[] = [], backs: (() => unknown)[] = [];
  const devices = ["a", "b"].map((id) => ({ id, name: id, kind: "light", light: true, entities: { main: `light.${id}` } }));
  const ctx = {
    home: { evening: e && [e], devices, away } as unknown as Home,
    states: Object.fromEntries(["a", "b"].map((id) => [`light.${id}`, { state: on.includes(id) ? "on" : "off" }])),
    t: say("en"), lang: "en", now: new Date(at(now)), today: () => {},
    ask: async (message: Asked) => void asked.push(message), told: (_: string, back?: () => unknown) => { if (back) backs.push(back); },
  } as unknown as Ctx;
  return { ctx, asked, backs };
}
type Part = { strings?: readonly string[]; values?: unknown[] };
const parts = (x: unknown): unknown[] => (Array.isArray(x) ? x.flatMap(parts) : x && typeof x === "object" && "values" in x ? ((x as Part).values ?? []).flatMap(parts) : [x]);
/** the title and the line below it */
const says = (ctx: Ctx) => parts(eveningRow(ctx)).filter((x): x is string => typeof x === "string" && /^[A-Z\d].*[a-z]/.test(x) && x !== "Evening light");
const press = (ctx: Ctx) => { const acts = parts(eveningRow(ctx)).filter((x): x is () => void => typeof x === "function"); acts.at(-1)!(); return new Promise((r) => setTimeout(r)); };

describe("the evening light on the overview", () => {
  it("comes in the afternoon, and not where it would say nothing", () => {
    expect(says(page("11:00", evening()).ctx)).toEqual([]);
    expect(says(page("12:00", evening()).ctx)[0]).toContain("16:30");
    for (const nothing of [page("18:00", null), page("18:00", evening({ lamps: {} })), page("18:00", evening(), [], true)]) expect(says(nothing.ctx)).toEqual([]);
  });
  it("counts what is really on", () => {
    expect(says(page("18:00", evening(), ["a", "b"]).ctx).at(-1)).toContain("2");
    expect(says(page("18:00", evening(), ["a"]).ctx).at(-1)).toContain("1");
    expect(says(page("18:00", evening()).ctx).at(-1)).toBe(say("en")("eve.lamps.none"));
  });
  it("says until when, also if it is later than usual", () => {
    const [title, sub] = says(page("18:00", evening({ lamps: { a: at("23:45"), b: at("22:45") } }), ["a"]).ctx).slice(-2);
    expect(title).toContain("23:45");
    expect(sub).toContain("22:45");
  });
  it("names no end for lamps that stay on", () => {
    const e = evening({ stays: ["a", "b"] });
    expect(says(page("18:00", e, ["a"]).ctx)).toContain("Evening light is on");
    expect(says(page("18:00", { ...e, stays: ["a"] }, ["a"]).ctx).join()).toContain("22:45");
  });
  it("leaves it out with one tap, and every lamp gets its own time back", async () => {
    const { ctx, asked, backs } = page("18:00", evening({ lamps: { a: at("23:45"), b: null } }), ["a"]);
    await press(ctx);
    expect(asked).toEqual([{ type: "tars/home/evening", is: "evening", lamps: ["a", "b"], to: null }]);
    await backs[0]();
    expect(asked.slice(1).map((x) => [x.lamps, x.to])).toEqual([[["a"], at("23:45")], [["b"], null]]);
  });
  it("brings it back as usual", async () => {
    const { ctx, asked } = page("18:00", evening({ lamps: { a: null, b: null } }));
    await press(ctx);
    expect(asked).toEqual([{ type: "tars/home/evening", is: "evening", lamps: ["a", "b"], to: "usual" }]);
  });
});
