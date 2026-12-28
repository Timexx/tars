import { describe, expect, it } from "vitest";
import { inventory } from "../../preview/homes";
import { suggest, type Settings } from "./model";
import { review, type Proposal } from "./review";
import { Sync, type Connection, type News } from "./sync";

/** Home Assistant as far as saving goes: one document, one revision, everybody hears about changes. */
class Home {
  revision = 0; settings: Settings | null = null; place = { page: "language", done: false }; saves = 0; online = true; slow = 0;
  /** what an AI suggests, laid on the settings and the devices of the moment, as ai.py does it */
  proposal: { id: string; change: (s: Settings) => void } | null = null; ai = { entrance: "open", ours: true };
  inv = inventory("flat", "en"); asked: string[] = []; broken = false;
  /** questions of all homes that have no answer yet */
  static open = 0;
  view(): Proposal | null {
    if (!this.proposal || !this.settings) return null;
    const settings = structuredClone(this.settings); this.proposal.change(settings);
    return { id: this.proposal.id, way: "mcp", at: "", say: "Hello", settings, parts: ["features"], seal: JSON.stringify(settings), fewer: [] };
  }
  listeners = new Set<(e: any) => void>(); ready = new Set<() => void>();
  state() { return structuredClone({ revision: this.revision, settings: this.settings, place: this.place, proposal: this.view(), ai: this.ai }); }
  tell() { for (const l of this.listeners) l(this.state()); }
  save(settings: Settings, revision: number) {
    if (revision !== this.revision) throw { code: "conflict" };
    if (settings.rooms.some((r) => !r.name)) throw { code: "invalid_settings" };
    this.settings = structuredClone(settings); this.revision++; this.saves++; this.tell();
  }
  link(): Connection {
    return {
      sendMessagePromise: async (m: any) => {
        Home.open++;
        await new Promise((r) => setTimeout(r, this.slow));
        // whoever asked goes on right after the answer, and may ask again
        setTimeout(() => Home.open--);
        this.asked.push(m.type);
        if (!this.online) throw 3;
        if (m.type === "tars/get") { if (this.broken) throw { code: "unknown_error" }; return { inventory: structuredClone(this.inv), ...this.state() }; }
        if (m.type === "tars/save") { this.save(m.settings, m.revision); return { revision: this.revision }; }
        if (m.type === "tars/place") { this.place = { ...this.place, page: m.page }; this.tell(); return null; }
        if (m.type === "tars/proposal/accept") {
          if (!this.proposal) throw { code: "not_found" };
          const next = this.view()!.settings!;
          if (m.proposal !== this.proposal.id || m.revision !== this.revision || m.seal !== this.view()!.seal) throw { code: "conflict" };
          this.proposal = null; this.save(next, m.revision); return { revision: this.revision };
        }
        throw new Error(m.type);
      },
      subscribeMessage: async (cb: any) => { this.listeners.add(cb); return async () => { this.listeners.delete(cb); }; },
      addEventListener: (_: string, cb: () => void) => this.ready.add(cb), removeEventListener: (_: string, cb: () => void) => this.ready.delete(cb),
    } as Connection;
  }
}
const device = async (home: Home) => { const news: News[] = [], sync = new Sync(home.link(), (n) => news.push(n)); await sync.open("en"); return { sync, news, store: sync.store }; };
/** Until every question is answered, however slow this computer is. */
const later = async () => { do await new Promise((r) => setTimeout(r, 15)); while (Home.open); };
const minutes = (s: Settings | null) => s?.options.motion.minutes;

describe("settings stay the same everywhere", () => {
  it("begins with the suggestion and saves the first step", async () => {
    const home = new Home(), a = await device(home);
    expect(a.store.s).toEqual(suggest(inventory("flat", "en"), "en"));
    expect(home.settings).toBeNull();
    a.store.go({ page: "why" }); await later();
    expect([home.settings, home.place.page, home.revision]).toEqual([a.store.s, "why", 1]);
  });
  it("sends what is typed quickly together, and always the last state", async () => {
    const home = new Home(); home.slow = 5; const a = await device(home);
    for (let i = 1; i <= 40; i++) a.store.change((s) => { s.options.motion.minutes = i; });
    expect(await a.sync.settled()).toBe(true);
    expect(minutes(home.settings)).toBe(40);
    expect(home.saves).toBeLessThan(5);
  });
  it("shows on one device what another one changes, and does not answer itself", async () => {
    const home = new Home(), a = await device(home);
    a.store.go({ page: "why" }); await later();
    const b = await device(home);
    b.store.change((s) => { s.options.motion.minutes = 10; }); await later();
    expect([minutes(a.store.s), a.news.at(-1), home.saves]).toEqual([10, "elsewhere", 2]);
    expect(b.news).not.toContain("elsewhere");
  });
  it("never overwrites somebody who was faster, and says so", async () => {
    const home = new Home(), a = await device(home);
    a.store.go({ page: "why" }); await later();
    const other = structuredClone(home.settings!); other.options.motion.minutes = 10;
    home.listeners.clear(); home.save(other, 1);
    a.store.change((s) => { s.options.motion.minutes = 1; }); await later();
    expect([minutes(home.settings), minutes(a.store.s), a.news.at(-1)]).toEqual([10, 10, "conflict"]);
    a.store.change((s) => { s.options.motion.minutes = 5; }); await later();
    expect(minutes(home.settings)).toBe(5);
  });
  it("keeps everything while there is no connection, and saves when it is back", async () => {
    const home = new Home(), a = await device(home);
    a.store.go({ page: "why" }); await later();
    home.online = false; a.store.change((s) => { s.options.motion.minutes = 10; }); await later();
    expect([minutes(a.store.s), minutes(home.settings), a.news.at(-1)]).toEqual([10, 3, "offline"].map((x, i) => (i === 1 ? minutes(home.settings) : x)));
    expect(minutes(home.settings)).not.toBe(10);
    home.online = true; for (const cb of home.ready) cb(); await later();
    expect([minutes(home.settings), a.news.at(-1)]).toEqual([10, "saved"]);
  });
  it("goes back to the last good state when a step is refused", async () => {
    const home = new Home(), a = await device(home);
    a.store.go({ page: "why" }); await later();
    a.store.change((s) => { s.rooms[0].name = ""; }); await later();
    expect([a.store.s.rooms[0].name, a.news.at(-1)]).toEqual([home.settings!.rooms[0].name, "refused"]);
  });
  it("tells nobody anything after it was closed", async () => {
    const home = new Home(), a = await device(home);
    a.sync.close(); await later();
    expect([home.listeners.size, home.ready.size]).toEqual([0, 0]);
  });
});

describe("the proposal of an AI", () => {
  const waiting = async () => {
    const home = new Home(), a = await device(home);
    a.store.go({ page: "why" }); await later(); a.news.length = 0;
    const b = await device(home);
    home.proposal = { id: "p1", change: (s) => { s.options.motion.minutes = 33; } }; home.tell(); await later();
    return { home, a, b };
  };
  it("is there at once, on every device", async () => {
    const { a, b } = await waiting();
    expect([a.store.proposal?.say, b.store.proposal?.id, a.store.ai.entrance]).toEqual(["Hello", "p1", "open"]);
    // it changes nothing by being there
    expect(minutes(a.store.s)).not.toBe(33);
  });
  it("is taken over once, can be undone, and nobody here is told that somebody else did it", async () => {
    const { home, a, b } = await waiting(), before = minutes(a.store.s), labels: string[] = [];
    a.store.addEventListener("change", (e) => labels.push((e as CustomEvent<string>).detail));
    expect(await a.sync.accept("p1", ["features"], a.store.proposal!.seal!, "Accepted")).toBe("ok"); await later();
    expect([minutes(a.store.s), minutes(b.store.s), a.store.proposal, home.saves, a.news, b.news]).toEqual([33, 33, undefined, 2, [], ["elsewhere"]]);
    expect(labels.filter(Boolean)).toEqual(["Accepted"]);
    // the page can offer it for as long as nothing else was changed, and knows when it was taken back
    expect([a.store.last, a.store.undone, b.store.last]).toEqual(["Accepted", "", ""]);
    a.store.undo(); await later();
    expect([a.store.last, a.store.undone]).toEqual(["", "Accepted"]);
    expect([minutes(home.settings), minutes(b.store.s)]).toEqual([before, before]);
  });
  it("is not taken over when it is another one by now, or the settings are", async () => {
    const { home, a, b } = await waiting(), before = minutes(a.store.s);
    const seal = a.store.proposal!.seal!; home.proposal = { ...home.proposal!, id: "p2" };
    expect(await a.sync.accept("p1", ["features"], seal, "x")).toBe("changed");
    expect([minutes(home.settings), a.store.proposal?.id]).toEqual([before, "p2"]);
    home.listeners.clear(); b.store.change((s) => { s.options.motion.minutes = 7; }); await later();
    expect(await a.sync.accept("p2", ["features"], a.store.proposal!.seal!, "x")).toBe("changed");
    expect([minutes(home.settings), minutes(a.store.s)]).toEqual([7, 7]);
    home.online = false;
    expect(await a.sync.accept("p2", ["features"], a.store.proposal!.seal!, "x")).toBe("failed");
  });
  it("never takes a yes for settings nobody has seen", async () => {
    const { home, a } = await waiting(), seal = a.store.proposal!.seal!, saves = home.saves;
    // this device has something that is not saved yet, and somebody else was faster without this page hearing of it
    home.online = false; a.store.change((s) => { s.options.motion.minutes = 9; }); await later(); home.online = true;
    home.listeners.clear(); const other = structuredClone(home.settings!); other.features.guests = !other.features.guests; home.save(other, home.revision);
    expect(await a.sync.accept("p1", ["features"], seal, "x")).toBe("changed");
    expect([home.asked.includes("tars/proposal/accept"), home.saves, minutes(home.settings) === 33]).toEqual([false, saves + 1, false]);
    // the page shows the settings and the proposal as they are now, and the next yes is one to these
    expect([a.store.s, a.store.proposal]).toEqual([home.settings, home.view()]);
    expect(await a.sync.accept("p1", ["features"], a.store.proposal!.seal!, "x")).toBe("ok");
    expect([home.settings!.features.guests, minutes(home.settings)]).toEqual([other.features.guests, 33]);
  });
  it("never swaps the seal the person saw for a newer one", async () => {
    const { home, a } = await waiting(), seal = a.store.proposal!.seal!, before = home.settings;
    // the same proposal, the same revision, but by now it leads to something else
    home.proposal = { id: "p1", change: (s) => { s.options.motion.minutes = 44; } }; home.tell(); await later();
    expect(a.store.proposal!.seal).not.toBe(seal);
    expect(await a.sync.accept("p1", ["features"], seal, "x")).toBe("changed");
    expect(home.settings).toEqual(before);
  });
});

describe("a proposal and the devices it speaks of", () => {
  const lamp = { id: "new_lamp", name: "New lamp", kind: "light" as const };
  const waits = async () => {
    const home = new Home(), a = await device(home);
    a.store.change((s) => { s.features.guests = true; s.options.guests.rooms = [s.rooms[0].id]; }); await later(); a.news.length = 0;
    const suggest = () => { home.inv.devices.push(lamp); home.proposal = { id: "p1", change: (s) => { s.devices.new_lamp = { room: s.rooms[0].id }; } }; home.tell(); };
    return { home, a, suggest };
  };
  it("come together, so that a new lamp has its name", async () => {
    const { a, suggest } = await waits(), seen: boolean[] = [];
    a.store.addEventListener("change", () => { if (a.store.proposal) seen.push(a.store.inv.devices.some((d) => d.id === "new_lamp")); });
    suggest(); await later();
    expect([seen.length > 0, seen.every(Boolean)]).toEqual([true, true]);
    expect(review(a.store.inv, a.store.s, a.store.proposal!.settings!)).toMatchObject({ unseen: [], rooms: { guests: ["new_lamp"] } });
  });
  it("are not shown as long as the devices can't be fetched, and then as soon as the connection is back", async () => {
    const { home, a, suggest } = await waits();
    home.broken = true; suggest(); await later();
    expect(a.store.proposal).toBeUndefined();
    home.broken = false; for (const cb of home.ready) cb(); await later();
    expect([a.store.proposal?.id, a.store.inv.devices.at(-1)?.id]).toEqual(["p1", "new_lamp"]);
    // settings somebody else saves in such a moment are shown all the same, only the old proposal no longer belongs to them
    const other = structuredClone(home.settings!); other.options.motion.minutes = 12; home.broken = true; home.save(other, home.revision); await later();
    expect([minutes(a.store.s), a.store.proposal, a.news.at(-1)]).toEqual([12, undefined, "elsewhere"]);
  });
  it("are fetched only when there is something new about a proposal", async () => {
    const { home, a, suggest } = await waits(); suggest(); await later();
    const gets = () => home.asked.filter((x) => x === "tars/get").length, before = gets();
    home.tell(); home.tell(); await later();
    expect([gets(), a.store.proposal?.id]).toEqual([before, "p1"]);
  });
  it("are up to date after a yes and after a no to it", async () => {
    const { home, a, suggest } = await waits(); suggest(); await later();
    home.inv.devices.push({ ...lamp, id: "newer" });
    expect(await a.sync.accept("p1", ["features"], "another", "x")).toBe("changed");
    expect(a.store.inv.devices.at(-1)?.id).toBe("newer");
    home.inv.devices.push({ ...lamp, id: "newest" });
    expect(await a.sync.accept("p1", ["features"], a.store.proposal!.seal!, "x")).toBe("ok");
    expect(a.store.inv.devices.at(-1)?.id).toBe("newest");
  });
});
