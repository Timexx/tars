import { beforeEach, describe, expect, it } from "vitest";
import { foldBar, type Bar } from "./sidebar";

const kept = new Map<string, string>();
const keeps = { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => void kept.set(k, v), removeItem: (k: string) => void kept.delete(k) };
/** a device that does what it is told, as Home Assistant does */
const device = (start: Bar) => { const bar = { ...start }; return { bar, look: (narrow = false) => { const to = foldBar(bar, narrow, keeps); if (to) bar.dockedSidebar = to; return to; } }; };
const TARS = { default_panel: "tars" }, NONE = {};

describe("the bar of Home Assistant", () => {
  beforeEach(() => kept.clear());

  it("folds in once TARS is the start page, and is wide again afterwards", () => {
    const { bar, look } = device({ dockedSidebar: "docked", systemData: NONE, userData: NONE });
    expect(look()).toBeUndefined();
    bar.systemData = TARS;
    expect(look()).toBe("auto");
    expect(look()).toBeUndefined();
    bar.systemData = NONE;
    expect(look()).toBe("docked");
    expect(look()).toBeUndefined();
  });

  it("stays unfolded for whoever unfolds it", () => {
    const { bar, look } = device({ dockedSidebar: "docked", systemData: TARS, userData: NONE });
    look();
    bar.dockedSidebar = "docked";
    expect(look()).toBeUndefined();
    bar.systemData = NONE;
    expect(look()).toBeUndefined();
    expect(bar.dockedSidebar).toBe("docked");
  });

  it.each(["auto", "always_hidden"])("leaves a bar alone that was %s before", (before) => {
    const { bar, look } = device({ dockedSidebar: before, systemData: TARS, userData: NONE });
    expect(look()).toBeUndefined();
    bar.systemData = NONE;
    expect(look()).toBeUndefined();
    expect(bar.dockedSidebar).toBe(before);
  });

  it("goes by what this person opens with", () => {
    expect(foldBar({ dockedSidebar: "docked", systemData: TARS, userData: { default_panel: "lovelace" } }, false, keeps)).toBeUndefined();
    expect(foldBar({ dockedSidebar: "docked", systemData: NONE, userData: TARS }, false, keeps)).toBe("auto");
  });

  it("waits until Home Assistant has told, and does nothing on a phone", () => {
    kept.set("tars.sidebar", "docked");
    expect(foldBar({ dockedSidebar: "auto" }, false, keeps)).toBeUndefined();
    expect(foldBar({ dockedSidebar: "auto", systemData: NONE }, false, keeps)).toBeUndefined();
    kept.clear();
    expect(foldBar({ dockedSidebar: "docked", systemData: TARS, userData: NONE }, true, keeps)).toBeUndefined();
    expect(kept.size).toBe(0);
  });

  it("does nothing where the browser keeps nothing", () => {
    const shut = { ...keeps, setItem: () => { throw new Error("full"); } };
    expect(foldBar({ dockedSidebar: "docked", systemData: TARS, userData: NONE }, false, shut)).toBeUndefined();
  });

  describe("on a device that two people use", () => {
    const ann = { id: "ann" }, bob = { id: "bob" };
    const shared = () => { const d = device({ dockedSidebar: "docked", systemData: TARS, userData: NONE, user: bob }); return { ...d, as: (user: { id: string }, userData: Bar["userData"] = NONE) => { Object.assign(d.bar, { user, userData }); return d.look(); } }; };

    it("folds once, whoever comes", () => {
      const { bar, as } = shared();
      expect(as(bob)).toBe("auto");
      bar.dockedSidebar = "docked";
      expect([as(bob), as(ann, { default_panel: "history" }), as(bob), as(ann)]).toEqual([undefined, undefined, undefined, undefined]);
    });

    it("is wide again once TARS is over for everybody, whoever sees that first", () => {
      const { bar, as } = shared();
      as(bob);
      bar.systemData = NONE;
      expect(as(ann, { default_panel: "history" })).toBe("docked");
    });

    it("is wide again once the person it was folded for has another page, and is not folded a second time", () => {
      const { bar, as } = shared();
      as(bob);
      expect(as(bob, { default_panel: "history" })).toBe("docked");
      expect([as(ann), as(bob)]).toEqual([undefined, undefined]);
      // over for everybody and then a new yes: that is a new start page
      bar.systemData = NONE;
      expect(as(ann)).toBeUndefined();
      bar.systemData = TARS;
      expect(as(ann)).toBe("auto");
    });

    it("is left alone by somebody for whom TARS never was the start page", () => {
      const { bar, as } = shared();
      bar.systemData = NONE;
      expect(as(bob, TARS)).toBe("auto");
      expect([as(ann), as(bob, TARS)]).toEqual([undefined, undefined]);
      expect(bar.dockedSidebar).toBe("auto");
      expect(as(bob)).toBe("docked");
    });

    it("keeps what a device remembered before it was kept for whom", () => {
      kept.set("tars.sidebar", "docked");
      const { bar, as } = shared();
      bar.dockedSidebar = "auto";
      expect([as(bob), as(ann, { default_panel: "history" }), as(bob)]).toEqual([undefined, undefined, undefined]);
      expect(as(bob, { default_panel: "history" })).toBe("docked");
      kept.set("tars.sidebar", "docked");
      Object.assign(bar, { dockedSidebar: "auto", systemData: NONE });
      expect(as(ann)).toBe("docked");
    });
  });
});
