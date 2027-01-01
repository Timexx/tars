// Where a blind is while it moves. Some report the target as soon as they set off, and then say "opening" while they close.
// So TARS reckons: from where, to where, and how long that takes. Whoever sends a blind knows it at once, everybody else hears
// of it from the server (`Home.blinds`, blinds.py). What moves without TARS or Home Assistant is taken as told.
export interface Journey { from: number; to: number; at: number; seconds: number; /** what was told when it set off */ told: number; stopped?: boolean }
/** closed in percent, which way it moves, and how many seconds are left. Without them it takes longer than expected. */
export interface Place { closed: number; way?: "up" | "down"; left?: number; to?: number }
/** the same as the server tells it: `seconds` for the whole way, `passed` since it set off */
export interface Told { from: number; to: number; seconds: number; passed: number; stopped?: boolean }

/** until the motor turns */
const LATE = 600;
/** after a stop, and at the end, it takes a while until the true position is told */
const SETTLE = 4000;
/** seconds for the whole way, as long as nobody knows, and the longest anybody waits for one */
export const USUAL = 20, LONGEST = 180;

const on = new Map<string, Journey>();

export const lasts = (j: Journey) => LATE + (Math.abs(j.to - j.from) / 100) * j.seconds * 1000;
export function along(j: Journey, now: number): number {
  const k = Math.min(1, Math.max(0, (now - j.at - LATE) / Math.max(1, lasts(j) - LATE)));
  return j.from + (j.to - j.from) * k;
}
/** It sets off for `to`, from where it really is at this moment. */
export function sets(id: string, told: number, to: number, seconds = USUAL, now = Date.now()) {
  const from = place(id, told, false, now).closed;
  if (Math.abs(from - to) >= 1) on.set(id, { from, to, at: now, seconds, told }); else on.delete(id);
}
export function stops(id: string, told: number, now = Date.now()) {
  const is = place(id, told, true, now), j = on.get(id);
  if (j && is.way) on.set(id, { ...j, from: is.closed, to: is.closed, at: now, told, stopped: true });
}
/** What the server says about it, whenever it says something. What is known here already stays: it began a moment earlier. */
export function hears(id: string, run: Told | undefined, told: number, now = Date.now()) {
  const j = on.get(id);
  if (!run) { if (j && now - j.at > 1500) on.delete(id); return; }
  const at = now - run.passed * 1000;
  if (j && Math.abs(j.to - run.to) <= 1 && !!j.stopped === !!run.stopped && Math.abs(j.at - at) < 3000) return;
  if (j && j.at > at + 500) return;
  on.set(id, { from: run.from, to: run.to, at, seconds: run.seconds, told, ...(run.stopped ? { stopped: true } : {}) });
}
/** `told`: what Home Assistant says. `busy`: and that it is moving. */
export function place(id: string, told: number, busy = false, now = Date.now()): Place {
  let j = on.get(id);
  if (!j) return { closed: told };
  if (j.stopped) {
    if (now - j.at > SETTLE || (now - j.at > 1200 && told !== j.told && Math.abs(told - j.from) < 12)) { on.delete(id); return { closed: told }; }
    return { closed: j.from };
  }
  // one that tells where it is on the way is right
  const low = Math.min(j.from, j.to), high = Math.max(j.from, j.to);
  if (told !== j.told && told > low + 2 && told < high - 2) { j = { ...j, from: told, at: now - LATE, told }; on.set(id, j); }
  const end = j.at + lasts(j), way = j.to > j.from ? "down" as const : "up" as const;
  if (now >= end) {
    if (busy && now < j.at + LONGEST * 1000) return { closed: j.to, way, to: j.to };
    if (now > end + SETTLE || Math.abs(told - j.to) < 3) on.delete(id);
    return { closed: j.to };
  }
  return { closed: along(j, now), way, left: Math.ceil((end - now) / 1000), to: j.to };
}
export const moves = (id: string) => on.has(id);
