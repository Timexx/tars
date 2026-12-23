import { describe, expect, it } from "vitest";
import { inventory } from "../../preview/homes";
import { flow } from "./flow";
import { adopt, devicesIn, homeless, suggest } from "./model";

describe("Hue is a step of its own in every home", () => {
  for (const home of ["house", "flat", "empty"] as const)
    it(`comes before the rooms: ${home}`, () => {
      const pages = flow(suggest(inventory(home, "en"), "en"), { page: "language", done: false });
      expect(pages.filter((p) => p === "hue")).toHaveLength(1);
      expect(pages.indexOf("hue")).toBe(pages.indexOf("rooms") - 1);
    });

  it("puts new lamps into the rooms that exist, without a second room", () => {
    const s = suggest(inventory("flat", "en"), "en"), inv = inventory("flat", "en", true), rooms = s.rooms.length;
    adopt(inv, s);
    expect(s.rooms).toHaveLength(rooms);
    expect(devicesIn(inv, s, "living_room").filter((d) => d.hue)).toHaveLength(2);
  });
  it("brings Hue rooms into a home without any", () => {
    const s = suggest(inventory("empty", "en"), "en"), inv = inventory("empty", "en", true);
    adopt(inv, s);
    expect(s.rooms.map((r) => r.name)).toEqual(["Living room", "Kitchen", "Bedroom"]);
    expect(homeless(inv, s).some((d) => d.hue)).toBe(false);
  });
  it("leaves alone what the person arranged", () => {
    const s = suggest(inventory("flat", "en"), "en"), inv = inventory("flat", "en", true);
    s.devices.desk_lamp = { room: "kitchen", name: "Mine" };
    s.rooms[0].name = "Lounge";
    adopt(inv, s);
    adopt(inv, s);
    expect(s.devices.desk_lamp).toEqual({ room: "kitchen", name: "Mine" });
    expect(s.rooms[0].name).toBe("Lounge");
  });
});
