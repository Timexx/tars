// Lets an element listen to the store it was given, also when it is given another one later.
import type { ReactiveController, ReactiveControllerHost } from "lit";
import type { Store } from "./store";

export class Follow implements ReactiveController {
  private now?: Store;
  constructor(host: ReactiveControllerHost, private store: () => Store | undefined, private changed: (e: Event) => void) { host.addController(this); }
  private set(next?: Store) {
    if (next === this.now) return;
    this.now?.removeEventListener("change", this.changed);
    this.now = next;
    next?.addEventListener("change", this.changed);
  }
  hostConnected() { this.set(this.store()); }
  hostUpdate() { this.set(this.store()); }
  hostDisconnected() { this.set(undefined); }
}
