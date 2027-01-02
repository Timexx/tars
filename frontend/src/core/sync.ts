// Keeps the settings in this browser and in Home Assistant the same. Every step is saved at once. If somebody else saved
// in between, nothing is overwritten: their state is shown, and the person is told.
import { suggest, type Inventory, type Lang, type Settings, type Standing } from "./model";
import { leads, type Entrance, type Part, type Proposal } from "./review";
import { Store, type Front, type Place } from "./store";

export interface Connection {
  sendMessagePromise<T>(message: { type: string; [key: string]: unknown }): Promise<T>;
  subscribeMessage<T>(callback: (event: T) => void, message: { type: string }, options?: { resubscribe?: boolean }): Promise<() => Promise<void>>;
  addEventListener(event: "ready", callback: () => void): void;
  removeEventListener(event: "ready", callback: () => void): void;
}
interface Saved { revision: number; settings: Settings | null; place: Place; others?: Record<string, Standing>; start_page?: Front | null; proposal?: Proposal | null; ai?: Entrance }
type All = Saved & { inventory: Inventory };
export type News = "elsewhere" | "conflict" | "refused" | "offline" | "disk" | "saved";

export class Sync {
  store!: Store;
  private revision = 0;
  private known = ""; // what Home Assistant has, as text
  private page = "";
  private label = "";
  private busy = false;
  private again = false;
  private stop?: () => Promise<void>;
  /** the last news with a proposal that is not shown yet, because the devices it speaks of are still on their way */
  private waits?: Saved;
  private looking = false;
  constructor(private readonly link: Connection, private readonly tell: (news: News) => void) {}

  async open(language: Lang): Promise<Store> {
    const all = await this.all();
    this.revision = all.revision; this.known = all.settings ? JSON.stringify(all.settings) : ""; this.page = JSON.stringify([all.place.page, all.place.way]);
    this.store = new Store(all.inventory, all.settings ?? suggest(all.inventory, language), all.place, (_s, _p, label) => { this.label = label; void this.push(); });
    this.store.stand(all.others ?? {});
    this.store.opens(all.start_page); this.store.hears(all.proposal, all.ai);
    this.link.addEventListener("ready", this.retry);
    this.stop = await this.link.subscribeMessage<Saved>((e) => this.hear(e), { type: "tars/subscribe" });
    return this.store;
  }
  close() { this.link.removeEventListener("ready", this.retry); void this.stop?.().catch(() => {}); }
  /** The connection is back. What came in the meantime was told to nobody here. */
  private retry = () => { void this.push().then(() => this.look()); };
  private all() { return this.link.sendMessagePromise<All>({ type: "tars/get" }); }
  private get unsaved() { return JSON.stringify(this.store.s) !== this.known; }

  /** One after the other, always with the latest state. What is typed quickly is sent together. */
  private async push(): Promise<void> {
    if (this.busy) { this.again = true; return; }
    this.busy = true;
    try {
      do {
        this.again = false;
        const { s, place } = this.store, text = JSON.stringify(s), page = JSON.stringify([place.page, place.way]);
        if (text !== this.known) {
          const done = await this.link.sendMessagePromise<{ revision: number }>({ type: "tars/save", settings: s, revision: this.revision, label: this.label });
          this.revision = done.revision; this.known = text; this.label = "";
        }
        if (page !== this.page && place.page !== "done") {
          await this.link.sendMessagePromise({ type: "tars/place", page: place.page, ...(place.way ? { way: place.way } : {}) });
          this.page = page;
        }
      } while (this.again);
      this.tell("saved");
    } catch (error) {
      const code = (error as { code?: string | number })?.code;
      if (code === "conflict") { await this.take(); this.tell("conflict"); } else if (code === "invalid_settings" || code === "invalid_format") { await this.take(); this.tell("refused"); } else this.tell(code === "not_saved" ? "disk" : "offline"); // tried again when the connection is back
    } finally { this.busy = false; }
  }
  /** Everything as Home Assistant has it. */
  private async take() {
    const all = await this.all();
    this.revision = all.revision; this.waits = undefined;
    this.store.knows(all.inventory); this.store.hears(all.proposal, all.ai);
    if (all.settings) { this.known = JSON.stringify(all.settings); this.store.adopt(all.settings); }
  }
  /** Somebody said yes to a proposal they have looked at. `seal` names the result they saw, a newer one is never taken by itself.
   *  "changed": it is not the one they saw any more, or the settings are others. */
  async accept(proposal: string, parts: Part[], seal: string, label: string): Promise<"ok" | "changed" | "failed"> {
    const seen = this.store.s, p = this.store.proposal, scenes = !!p && !!leads(p, parts)?.scenes?.length;
    if (!(await this.settled())) return "failed";
    // while this device was still saving, somebody else was faster: their settings are shown now, and nobody has said yes to those
    if (this.store.s !== seen) return "changed";
    this.busy = true;
    try {
      await this.link.sendMessagePromise({ type: "tars/proposal/accept", proposal, revision: this.revision, parts, seal });
      const all = await this.all();
      this.revision = all.revision; this.known = JSON.stringify(all.settings); this.waits = undefined;
      this.store.knows(all.inventory); this.store.hears(all.proposal, all.ai); 
      // scenes are kept beside the settings, so they have to be taken back there
      this.store.accepted(all.settings!, label, scenes ? () => void this.link.sendMessagePromise({ type: "tars/proposal/back", proposal }).catch(() => {}) : undefined);
      return "ok";
    } catch (error) {
      if (!["conflict", "not_found", "invalid_settings"].includes((error as { code?: string })?.code ?? "")) return "failed";
      await this.take().catch(() => {});
      return "changed";
    } finally { this.busy = false; if (this.again || this.unsaved) void this.push(); }
  }
  /** Another device saved, or this one: then there is nothing to do. */
  private hear(e: Saved) {
    this.store.stand(e.others ?? {});
    this.store.opens(e.start_page);
    // it may speak of devices this page has never heard of, and it belongs to the settings it comes with
    if (e.proposal && JSON.stringify(e.proposal) !== JSON.stringify(this.store.proposal)) { this.store.hears(this.store.proposal, e.ai); this.waits = e; void this.look(); return; }
    this.waits = undefined;
    this.store.hears(e.proposal, e.ai); this.follow(e);
  }
  /** Fetches the devices, and shows them together with the proposal and its settings. As long as that fails, nothing of the proposal is shown. */
  private async look() {
    if (this.looking) return; // the answer that is on its way is newer than any news before it
    this.looking = true;
    try {
      const all = await this.all();
      this.waits = undefined;
      this.store.knows(all.inventory); this.store.hears(all.proposal, all.ai); this.follow(all);
    } catch { if (this.waits) { this.store.hears(null); this.follow(this.waits); } } finally { this.looking = false; }
  }
  /** The settings of somebody else. */
  private follow(e: Saved) {
    if (e.revision <= this.revision || !e.settings) return;
    if (this.busy || this.unsaved) return; // our own echo, or our save will find out
    const text = JSON.stringify(e.settings), same = text === this.known;
    this.revision = e.revision; this.known = text;
    if (same) return;
    this.store.adopt(e.settings);
    this.tell("elsewhere");
  }
  /** Until everything is on its way. */
  async settled(): Promise<boolean> {
    for (let i = 0; i < 100 && (this.busy || this.unsaved); i++) { if (!this.busy) await this.push(); else await new Promise((r) => setTimeout(r, 50)); }
    return !this.unsaved;
  }
}
