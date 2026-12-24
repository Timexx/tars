import type { Inventory, Settings, Standing } from "./model";
import type { PageId } from "./flow";

export interface Place {
  page: PageId;
  done: boolean;
  way?: "self" | "ai";
}

/** Whether Home Assistant opens with TARS, and whether somebody has answered that question already. */
export interface Front { on: boolean; asked: boolean }

/** Settings with undo. Every change is handed to `save` at once, so nothing depends on this browser tab. */
export class Store extends EventTarget {
  private past: { s: Settings; label: string }[] = [];
  /** how far each replacement really is, by the id of what was found */
  standing: Record<string, Standing> = {};
  /** missing where it can't be changed */
  front?: Front;
  constructor(
    readonly inv: Inventory,
    public s: Settings,
    public place: Place,
    private readonly save: (s: Settings, place: Place, label: string) => void = () => {},
  ) {
    super();
  }
  /** `label` names the step for the undo message. Steps without a label (typing, dragging a time) are not offered. */
  change(fn: (s: Settings) => void, label = "") {
    const next = structuredClone(this.s);
    fn(next);
    if (label) this.past = [...this.past.slice(-19), { s: this.s, label }];
    this.s = next;
    this.tell(label);
  }
  replace(s: Settings, label: string) {
    this.past = [...this.past.slice(-19), { s: this.s, label }];
    this.s = s;
    this.tell(label);
  }
  undo() {
    const last = this.past.pop();
    if (!last) return;
    this.s = last.s;
    this.tell("");
  }
  /** Somebody else changed it. Older steps no longer fit, so they can't be undone here any more. */
  adopt(s: Settings) {
    this.s = s; this.past = [];
    this.dispatchEvent(new CustomEvent("change", { detail: "" }));
  }
  /** News from Home Assistant about the replacements. */
  stand(standing: Record<string, Standing>) {
    if (JSON.stringify(standing) === JSON.stringify(this.standing)) return;
    this.standing = standing;
    this.dispatchEvent(new CustomEvent("change", { detail: "" }));
  }
  opens(front?: Front | null) {
    if (JSON.stringify(front ?? undefined) === JSON.stringify(this.front)) return;
    this.front = front ?? undefined;
    this.dispatchEvent(new CustomEvent("change", { detail: "" }));
  }
  go(place: Partial<Place>) {
    this.place = { ...this.place, ...place };
    this.tell("");
  }
  private tell(label: string) {
    this.save(this.s, this.place, label);
    this.dispatchEvent(new CustomEvent("change", { detail: label }));
  }
}
