// What somebody did counts at once. Lamps and the server need a moment, so their own change lies on top of what is
// reported for a little while. Pure, see own.test.ts.
import type { Stay, Timed, Wake } from "./types";

export const HOLD = 5000;

export interface Change {
  light: Partial<Stay["light"]>;
  off: Partial<Timed>;
  wake: { wake?: Partial<Wake>; waking?: boolean };
  blind: { blind: "up" | "down" };
  rest: { rest: "on" };
  room: { on: boolean };
}
export type Part = Exclude<keyof Change, "room"> | `room:${string}`;
type Of<P extends Part> = P extends `room:${string}` ? Change["room"] : Change[Exclude<keyof Change, "room"> & P];

export class Own {
  private kept = new Map<Part, { change: object; until: number }>();
  constructor(private readonly clock = () => Date.now()) {}

  /** Changes of the same thing add up, and the five seconds begin again. */
  keep<P extends Part>(part: P, change: Of<P>) {
    const before = this.live(part)?.change as { wake?: object } | undefined, now = change as { wake?: object };
    const merged = { ...before, ...now, ...(before?.wake || now.wake ? { wake: { ...before?.wake, ...now.wake } } : {}) };
    this.kept.set(part, { change: merged, until: this.clock() + HOLD });
  }
  /** The five seconds of a change begin again, when it only leaves now. */
  renew(part: Part) {
    const one = this.live(part);
    if (one) one.until = this.clock() + HOLD;
  }
  private live(part: Part) {
    const one = this.kept.get(part);
    if (one && one.until <= this.clock()) { this.kept.delete(part); return undefined; }
    return one;
  }
  holds(part: Part) { return !!this.live(part); }
  clear() { this.kept.clear(); }
  /** Milliseconds until the next one lets go, null if nothing is held. */
  next(): number | null {
    const ends = [...this.kept.keys()].map((part) => this.live(part)?.until).filter((x): x is number => x !== undefined);
    return ends.length ? Math.max(0, Math.min(...ends) - this.clock()) : null;
  }

  /** What the page shows: the report with the own changes on top. */
  over<S extends Stay>(stay: S): S {
    const get = <K extends Exclude<keyof Change, "room">>(part: K) => this.live(part)?.change as Change[K] | undefined;
    const light = get("light"), off = get("off"), wake = get("wake");
    return {
      ...stay,
      light: { ...stay.light, ...light },
      off: { ...stay.off, ...off },
      wake: { ...stay.wake, ...wake?.wake },
      waking: wake?.waking ?? stay.waking,
      ...get("blind"),
      ...get("rest"),
      rooms: stay.rooms.map((r) => ({ ...r, ...(this.live(`room:${r.id}`)?.change as Change["room"] | undefined) })),
    };
  }
}
