// The last 24 hours, or the last week, of what sensors measured, for the small lines and the charts in the sheets. Asked once for all
// entities of a page and kept for five minutes. Without an answer there is simply no line.
export interface Line {
  from: number;
  to: number;
  /** equally long stretches from `from` to `to`. null: the sensor was away */
  points: (number | null)[];
  min: number;
  max: number;
}
export interface Sample { s: string; lu: number; a?: Record<string, unknown> }
export type Ask = <T>(message: { type: string; [key: string]: unknown }) => Promise<T>;

export const DAY = 86_400_000, WEEK = 7 * DAY, KEEP = 300_000, AGAIN = 60_000, POINTS = 120, LONG = 168;

/** `samples` as Home Assistant compresses them: each one holds until the next. With `attribute` that is read instead
 *  of the state. Each point is the average of its stretch over time; lowest and highest are really measured values. */
export function lineOf(samples: Sample[], from: number, to: number, attribute?: string, count = POINTS): Line | undefined {
  const read = (x: Sample): number | null => {
    if (x.s === "unavailable" || x.s === "unknown") return null;
    const raw = attribute ? x.a?.[attribute] : x.s, n = typeof raw === "number" ? raw : typeof raw === "string" && raw.trim() ? Number(raw) : NaN;
    return Number.isFinite(n) ? n : null;
  };
  const steps = samples.map((x) => ({ at: x.lu * 1000, value: read(x) })).sort((a, b) => a.at - b.at);
  const parts = steps.map((x, i) => ({ start: Math.max(from, x.at), end: Math.min(to, steps[i + 1]?.at ?? to), value: x.value })).filter((p): p is { start: number; end: number; value: number } => p.value !== null && p.end > p.start);
  if (!parts.length || to <= from) return undefined;
  const width = (to - from) / count;
  let first = 0;
  const points = Array.from({ length: count }, (_, i) => {
    const a = from + i * width, b = a + width;
    let sum = 0, covered = 0;
    while (first < parts.length && parts[first].end <= a) first++;
    for (let j = first; j < parts.length && parts[j].start < b; j++) {
      const share = Math.min(b, parts[j].end) - Math.max(a, parts[j].start);
      sum += parts[j].value * share;
      covered += share;
    }
    return covered >= width / 2 ? sum / covered : null;
  });
  let min = Infinity, max = -Infinity;
  for (const p of parts) { min = Math.min(min, p.value); max = Math.max(max, p.value); }
  return { from, to, points, min, max };
}

/** by span and key, such as "86400000 sensor.air" */
interface Entry { at: number; line?: Line; loading: boolean; waiting: Set<() => void> }
const cache = new Map<string, Entry>();
export const forget = () => cache.clear();

const named = (key: string, span: number) => `${span} ${key}`;
async function load(ask: Ask, keys: string[], now: number, span: number) {
  const split = keys.map((key) => { const [id, attribute] = key.split("@"); return { key, id, attribute }; }), attributes = split.some((k) => k.attribute);
  let answer: Record<string, Sample[] | undefined> | undefined;
  try {
    answer = await ask<Record<string, Sample[] | undefined>>({
      type: "history/history_during_period", start_time: new Date(now - span).toISOString(), end_time: new Date(now).toISOString(), entity_ids: [...new Set(split.map((k) => k.id))],
      minimal_response: !attributes, no_attributes: !attributes, significant_changes_only: false,
    });
  } catch { answer = undefined; }
  for (const { key, id, attribute } of split) {
    const entry = cache.get(named(key, span));
    if (!entry) continue;
    let line: Line | undefined;
    try { line = lineOf(answer?.[id] ?? [], now - span, now, attribute, span === DAY ? POINTS : LONG); } catch { line = undefined; }
    entry.line = line;
    entry.at = answer ? now : now - KEEP + AGAIN;
    entry.loading = false;
    const waiting = [...entry.waiting];
    entry.waiting.clear();
    for (const done of waiting) done();
  }
}

/** What is known about these right now. A key is an entity, or "entity@attribute". Everything that is missing or old is
 *  asked for in one question, and `done` is called once it is there. Keep `done` the same function between calls. */
export function past(ask: Ask, keys: string[], now: number, done: () => void, span = DAY): (key: string) => Line | undefined {
  const want: string[] = [];
  for (const key of new Set(keys)) {
    let entry = cache.get(named(key, span));
    if (!entry) cache.set(named(key, span), (entry = { at: -Infinity, loading: false, waiting: new Set() }));
    if (!entry.loading && now - entry.at >= KEEP) { entry.loading = true; want.push(key); }
    if (entry.loading) entry.waiting.add(done);
  }
  if (want.length) void load(ask, want, now, span);
  return (key) => cache.get(named(key, span))?.line;
}
/** Whether an answer for one of these is still on its way, so that its place can be kept. */
export const coming = (keys: string[], span = DAY) => keys.some((key) => { const e = cache.get(named(key, span)); return !!e?.loading && !e.line; });
