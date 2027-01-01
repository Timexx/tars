import { describe, expect, it } from "vitest";
import { inventory } from "../../preview/homes";
import { suggest, type Kind } from "./model";
import { asMoment, endOf, ideas, lampsIn, levelOf, lightOf, senses } from "./room-mode";
import { say } from "./texts";

const inv = inventory("house", "en"), s = suggest(inv, "en"), t = say("en"), de = say("de");
const without = (kinds: Kind[]) => ({ ...inv, devices: inv.devices.filter((d) => !kinds.includes(d.kind)) });

describe("ideas for a room", () => {
  it("only uses lamps of this room, and only asks them for what they can do", () => {
    for (const room of s.rooms) for (const idea of ideas(inv, s, room.id, t)) {
      const lamps = new Map(lampsIn(inv, s, room.id).map((d) => [d.id, d]));
      expect(idea.room).toBe(room.id); expect(idea.name).not.toBe("");
      for (const [lamp, goal] of Object.entries(idea.light)) { expect(lamps.has(lamp), `${room.id} ${lamp}`).toBe(true); if ("rgb" in goal) expect(["color", "gradient"]).toContain(lamps.get(lamp)!.can); }
      for (const lamp of idea.candle) { expect(lamps.get(lamp)?.candle).toBe(true); expect(levelOf(idea.light[lamp])).toBeGreaterThan(0); }
    }
  });
  it("gives each room what people do there, and each idea an id of its own", () => {
    const bath = ideas(inv, s, "bathroom", t); expect(bath.map((m) => m.icon)).toContain("bath"); expect(new Set(bath.map((m) => m.id)).size).toBe(bath.length);
    expect(ideas(inv, s, "kitchen", t).map((m) => m.icon)).not.toContain("bath");
  });
  it("only ends by itself in an empty room where something can tell", () => {
    for (const room of s.rooms) { const blind = without(["presence", "motion"]); expect(senses(blind, s, room.id)).toBeUndefined(); for (const m of ideas(blind, s, room.id, t)) { expect(m.empty).toBeUndefined(); expect(m.motion).toBe("ignore"); } }
  });
});

describe("what a mode means in words", () => {
  it("says how it ends", () => {
    const all = [{}, { empty: 20 }, { until: 240 }, { empty: 20, until: 240 }];
    expect(new Set(all.map((m) => endOf(m, t))).size).toBe(4); expect(endOf({ until: 240 }, t)).toContain("04:00"); expect(endOf({ empty: 20 }, de)).toContain("20");
  });
  it("says what the light is like, the brightest first", () => {
    const names: Record<string, string> = { a: "Mirror", b: "Tub" }, said = lightOf({ light: { a: { bri: 10, kelvin: 2200 }, b: { bri: 60, kelvin: 2200 } }, candle: [] }, (l) => names[l], t);
    expect(said.indexOf("Tub")).toBeGreaterThanOrEqual(0); expect(said.indexOf("Mirror") === -1 || said.indexOf("Tub") < said.indexOf("Mirror")).toBe(true);
    expect(lightOf({ light: { a: { off: true } }, candle: [] }, (l) => names[l], t)).not.toBe("");
  });
  it("can be looked at as a moment", () => { const [m] = ideas(inv, s, "bathroom", t), seen = asMoment(m); expect(seen.tracks.flatMap((x) => x.lamps).sort()).toEqual(Object.keys(m.light).sort()); expect(seen.room).toBe("bathroom"); });
});
