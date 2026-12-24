import { beforeEach, describe, expect, it } from "vitest";
import { WEEK, coming, DAY, forget, KEEP, lineOf, past, POINTS, type Ask, type Sample } from "./history";

const hour = 3_600_000, from = 1_000_000 * hour, to = from + DAY;
const at = (h: number, s: string | number, a?: Record<string, unknown>): Sample => ({ s: String(s), lu: (from + h * hour) / 1000, a });
const settle = () => new Promise((r) => setTimeout(r, 0));

describe("lineOf", () => {
  it("holds a value until the next one, in at most 120 points", () => {
    const line = lineOf([at(0, 20), at(12, 22)], from, to)!;
    expect(line.points).toHaveLength(POINTS);
    expect([line.points[0], line.points[59], line.points[60], line.points[119], line.min, line.max]).toEqual([20, 20, 22, 22, 20, 22]);
  });
  it("averages over time, but lowest and highest stay as measured", () => {
    const line = lineOf([at(0, 10), at(6, 40), at(6.02, 10)], from, to, undefined, 4)!;
    expect(line.points[1]).toBeGreaterThan(10);
    expect(line.points[1]).toBeLessThan(11);
    expect([line.min, line.max]).toEqual([10, 40]);
  });
  it("leaves a gap where the sensor was away, and before it was there", () => {
    const line = lineOf([at(6, 5), at(12, "unavailable"), at(18, 7)], from, to, undefined, 4)!;
    expect(line.points).toEqual([null, 5, null, 7]);
  });
  it("carries what was true before the day began", () => {
    expect(lineOf([at(-3, 18)], from, to, undefined, 2)!.points).toEqual([18, 18]);
  });
  it("reads an attribute", () => {
    const line = lineOf([at(0, "heat", { current_temperature: 19.5 }), at(12, "off", { current_temperature: 21 }), at(18, "unavailable", {})], from, to, "current_temperature", 4)!;
    expect(line.points).toEqual([19.5, 19.5, 21, null]);
  });
  it("gives nothing without a number", () => {
    expect(lineOf([], from, to)).toBeUndefined();
    expect(lineOf([at(0, "unknown"), at(1, "on"), at(2, "")], from, to)).toBeUndefined();
  });
});

describe("past", () => {
  beforeEach(forget);
  const house = (answer: () => Record<string, Sample[]>) => {
    const asked: any[] = [];
    const ask = (async (message: any) => { asked.push(message); return answer(); }) as Ask;
    return { ask, asked };
  };
  const now = to;

  it("asks once for everything and keeps it for five minutes", async () => {
    const { ask, asked } = house(() => ({ "sensor.a": [at(0, 1)], "sensor.b": [at(0, 2)] }));
    let told = 0;
    const done = () => told++;
    expect(past(ask, ["sensor.a", "sensor.b"], now, done)("sensor.a")).toBeUndefined();
    past(ask, ["sensor.a"], now, done);
    await settle();
    expect(asked).toHaveLength(1);
    expect(asked[0]).toMatchObject({ entity_ids: ["sensor.a", "sensor.b"], minimal_response: true, no_attributes: true, significant_changes_only: false });
    expect(past(ask, ["sensor.b"], now + KEEP - 1, done)("sensor.b")!.max).toBe(2);
    expect(asked).toHaveLength(1);
    expect(told).toBe(2);
    past(ask, ["sensor.b"], now + KEEP, done);
    expect(asked).toHaveLength(2);
  });
  it("keeps a day and a week apart, and says whether something is still coming", async () => {
    const { ask, asked } = house(() => ({ "sensor.a": [at(0, 1)] })), none = () => {};
    past(ask, ["sensor.a"], now, none);
    past(ask, ["sensor.a"], now, none, WEEK);
    expect([coming(["sensor.a"]), coming(["sensor.a"], WEEK), coming(["sensor.b"])]).toEqual([true, true, false]);
    await settle();
    expect([coming(["sensor.a"]), coming(["sensor.a"], WEEK)]).toEqual([false, false]);
    expect(asked.map((m) => now - Date.parse(m.start_time as string))).toEqual([DAY, WEEK]);
    expect([DAY, WEEK].map((span) => past(ask, ["sensor.a"], now, none, span)("sensor.a")!).map((l) => l.to - l.from)).toEqual([DAY, WEEK]);
  });
  it("asks for attributes only when one is wanted", async () => {
    const { ask, asked } = house(() => ({ "climate.a": [at(0, "heat", { current_temperature: 20 })] }));
    past(ask, ["climate.a@current_temperature"], now, () => {});
    await settle();
    expect(asked[0]).toMatchObject({ entity_ids: ["climate.a"], minimal_response: false, no_attributes: false });
    expect(past(ask, ["climate.a@current_temperature"], now, () => {})("climate.a@current_temperature")!.min).toBe(20);
  });
  it("has no line when Home Assistant does not answer, and tries again later", async () => {
    let calls = 0;
    const ask = (async () => { calls++; throw new Error("gone"); }) as Ask;
    past(ask, ["sensor.a"], now, () => {});
    await settle();
    expect(past(ask, ["sensor.a"], now + 1000, () => {})("sensor.a")).toBeUndefined();
    expect(calls).toBe(1);
    past(ask, ["sensor.a"], now + 61_000, () => {});
    expect(calls).toBe(2);
  });
  it("survives an answer that is not what was expected", async () => {
    const ask = (async () => ({ "sensor.a": "nonsense" })) as unknown as Ask;
    past(ask, ["sensor.a"], now, () => {});
    await settle();
    expect(past(ask, ["sensor.a"], now, () => {})("sensor.a")).toBeUndefined();
  });
});
