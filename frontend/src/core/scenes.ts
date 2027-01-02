// The order of the scenes of a room, while somebody sorts them. Where they finally stand is decided by the server, see
// custom_components/tars/scenes.py: it also knows what this person can't see right now.
import type { HomeScene } from "./home";
import type { States } from "./live";

/** On the page of the room, and only among all of them. By the id of each scene. */
export interface Order { top: string[]; more: string[] }
export type Part = keyof Order;

/** As the server tells it, without what can't be reached right now. */
export const orderOf = (scenes: HomeScene[]): Order => ({ top: scenes.filter((s) => !s.more).map((s) => s.id), more: scenes.filter((s) => s.more).map((s) => s.id) });
export const same = (a: Order, b: Order) => a.top.join("\n") === b.top.join("\n") && a.more.join("\n") === b.more.join("\n");
export const where = (o: Order, id: string): { part: Part; at: number } | undefined => {
  for (const part of ["top", "more"] as const) { const at = o[part].indexOf(id); if (at >= 0) return { part, at }; }
  return undefined;
};
/** Put one somewhere else. `at` counts without the scene itself. */
export function put(o: Order, id: string, part: Part, at: number): Order {
  if (!where(o, id)) return o;
  const next: Order = { top: o.top.filter((x) => x !== id), more: o.more.filter((x) => x !== id) };
  next[part].splice(Math.max(0, Math.min(at, next[part].length)), 0, id);
  return next;
}
/** One step with the arrow keys: sideways within its part, up and down into the other one. */
export function step(o: Order, id: string, key: string): Order {
  const now = where(o, id);
  if (!now) return o;
  const { part, at } = now;
  if (key === "ArrowLeft") return at > 0 ? put(o, id, part, at - 1) : o;
  if (key === "ArrowRight") return at < o[part].length - 1 ? put(o, id, part, at + 1) : o;
  if (key === "ArrowUp" && part === "more") return put(o, id, "top", o.top.length);
  if (key === "ArrowDown" && part === "top") return put(o, id, "more", 0);
  return o;
}
/** What came in the meantime is not lost while somebody is still sorting, and what is gone stays gone. */
export function kept(mine: Order, now: Order): Order {
  const there = new Set([...now.top, ...now.more]), next: Order = { top: mine.top.filter((id) => there.has(id)), more: mine.more.filter((id) => there.has(id)) };
  for (const part of ["top", "more"] as const) for (const id of now[part]) if (!where(next, id)) next[part].push(id);
  return next;
}
/** The place under the hand in a grid of equal fields. `x` and `y` count from the corner of the first one. */
export function slot(x: number, y: number, g: { columns: number; width: number; height: number; count: number }): number {
  if (!g.count || g.width <= 0 || g.height <= 0) return 0;
  const column = Math.max(0, Math.min(g.columns - 1, Math.floor(x / g.width))), row = Math.max(0, Math.floor(y / g.height));
  return Math.min(g.count, row * g.columns + column);
}
/** Of several scenes with the same name the one that was used last. */
export function usedLast(scene: HomeScene, states: States): string {
  const at = (id: string) => { const time = Date.parse(states[id]?.state ?? ""); return Number.isFinite(time) ? time : 0; };
  const there = [scene.id, ...(scene.twins ?? [])].filter((id) => states[id] && states[id]!.state !== "unavailable");
  return there.length ? there.reduce((best, id) => (at(id) > at(best) ? id : best)) : scene.id;
}
/** Whether it can be played right now. */
export const playable = (scene: HomeScene, states: States) => [scene.id, ...(scene.twins ?? [])].some((id) => states[id] && states[id]!.state !== "unavailable");
