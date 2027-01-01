// The engine behind extras: loads their code, keeps what they say, and counts their mistakes. Whatever goes wrong in one of
// them is caught here or in <tars-extra> and never reaches the rest of TARS. What an extra gets is in x.ts.
import type { ExtraShown, Extras, Spot } from "../core/extras";
import { OURS } from "../core/extras";
import type { States } from "../core/live";
import { inShort, notes, seek } from "./notes";

/** What main.js hands over: a function that is given the kit and answers with the parts, each a function again. */
export interface Parts {
  styles?: unknown;
  overview?(x: unknown): unknown;
  room?(x: unknown): unknown;
  climate?(x: unknown): unknown;
  tech?(x: unknown): unknown;
  dialog?: ((x: unknown) => unknown) | { title?: unknown; sub?: unknown; body(x: unknown): unknown; side?(x: unknown): unknown };
  /** once, when the page is opened. What it returns is called when the page is left. */
  start?(x: unknown): unknown;
}
type Load = (address: string) => Promise<{ default?: unknown }>;

const NONE: Extras = { extras: [], order: {}, status: [], next: [], warn: [] };
/** So many mistakes within a minute, then it rests until somebody asks for it again. */
const MOST = 3, WHILE = 60_000;

interface Loaded { address: string; parts?: Parts; going?: Promise<void>; mistakes: number[]; error?: string }

const later = (then: () => void) => void (typeof requestAnimationFrame === "function" && !document.hidden ? requestAnimationFrame(then) : setTimeout(then));

/** Tells `change` after everything that has to be drawn anew, and `draw` when only one of them has to be, with its id. */
export class Engine extends EventTarget {
  data: Extras = NONE;
  private readonly code = new Map<string, Loaded>();
  /** what extras have read of Home Assistant. Only when that changes, they are drawn anew. */
  private readonly seen = new Set<string>();
  private all = false;
  private readonly due = new Set<string>();

  constructor(private readonly kit: unknown, private readonly load: Load = (address) => import(/* @vite-ignore */ address) as ReturnType<Load>) { super(); }

  hear(data: Extras) {
    this.data = data;
    for (const id of this.code.keys()) if (!data.extras.some((e) => e.id === id)) this.code.delete(id);
    this.tell();
  }
  tell() { this.dispatchEvent(new Event("change")); }
  /** All of it is drawn anew, wherever it is: what it remembers itself is the same everywhere. At most once for each picture on
   *  the screen, so one that asks for it while it is being drawn only keeps itself busy. */
  draw(id: string) {
    if (!this.due.size) later(() => { const ids = [...this.due]; this.due.clear(); for (const one of ids) this.dispatchEvent(new CustomEvent<string>("draw", { detail: one })); });
    this.due.add(id);
  }

  one(id: string): ExtraShown | undefined { return this.data.extras.find((e) => e.id === id); }
  /** Which of them stand in a place, from top to bottom. "*" is what TARS shows itself. */
  sequence(spot: Spot, room?: string): string[] {
    const here = new Set(this.data.extras.filter((e) => e.places[spot] && (spot !== "room" || !e.rooms || (!!room && e.rooms.includes(room)))).map((e) => e.id));
    return (this.data.order[spot] ?? [OURS]).filter((id) => id === OURS || here.has(id));
  }

  /** The parts of an extra, or nothing while they are on their way. */
  parts(id: string): Parts | undefined {
    const one = this.one(id);
    if (!one?.main) return undefined;
    let mine = this.code.get(id);
    // the files have changed: the new ones come, until then the old ones stay
    if (!mine || mine.address !== one.main) { mine = { address: one.main, parts: mine?.parts, mistakes: [] }; this.code.set(id, mine); }
    if (!mine.going) mine.going = this.fetch(id, mine);
    return mine.parts;
  }
  private async fetch(id: string, mine: Loaded) {
    try {
      const made = (await this.load(mine.address)).default;
      const parts = typeof made === "function" ? (made as (kit: unknown) => unknown)(this.kit) : made;
      if (!parts || typeof parts !== "object") throw new Error("main.js has to export a function that returns the parts");
      mine.parts = parts as Parts;
    } catch (error) {
      console.error(`TARS extra "${id}"`, error);
      notes.error(id, error, "load", error instanceof SyntaxError ? await seek(mine.address) : undefined);
      mine.parts = undefined; mine.error = inShort(notes.of(id)[0]); mine.mistakes = Array.from({ length: MOST }, () => Date.now());
    }
    if (this.code.get(id) === mine) this.tell();
  }

  /** Something in it went wrong, while it was `doing` this. */
  failed(id: string, error: unknown, doing = "") {
    const mine = this.code.get(id), now = Date.now();
    if (!mine) return;
    console.error(`TARS extra "${id}"`, error);
    const first = !mine.error;
    notes.error(id, error, doing);
    mine.error = inShort(notes.of(id)[0]);
    mine.mistakes = [...mine.mistakes.filter((at) => now - at < WHILE), now].slice(-MOST);
    if (first || mine.mistakes.length >= MOST) this.tell();
  }
  /** It rests: too much has gone wrong in it. */
  rests(id: string) { return (this.code.get(id)?.mistakes.length ?? 0) >= MOST; }
  error(id: string) { return this.code.get(id)?.error ?? ""; }
  /** Once more from the beginning. The same address would bring the same module, so it gets another one. */
  again(id: string) {
    const one = this.one(id), mine = this.code.get(id);
    if (one?.main && mine) { one.main = one.main.replace(/(\?\d+)?$/, `?${Date.now()}`); this.code.delete(id); }
    this.tell();
  }

  // ------------------------------------------------------------------ what they look at

  /** The states as an extra gets them: whatever it reads is remembered. */
  watch(states: States): States {
    return new Proxy(states, {
      get: (all, id) => { if (typeof id === "string") this.seen.add(id); return Reflect.get(all, id) as unknown; },
      has: (all, id) => { if (typeof id === "string") this.seen.add(id); return Reflect.has(all, id); },
      // whoever goes through all of them wants to hear of all of them
      ownKeys: (all) => { this.all = true; return Reflect.ownKeys(all); },
      set: () => false, deleteProperty: () => false, defineProperty: () => false,
    });
  }
  /** Whether something has changed that one of them has read. */
  cares(before: States, now: States): boolean {
    if (this.all) return true;
    for (const id of this.seen) if (before[id] !== now[id]) return true;
    return false;
  }
}
