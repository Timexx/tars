// One room that is different from the others, and one lamp that wakes differently: each has a line in a card, and a sheet behind it
// with one question after the other. See "One room of its own" and "Waking up" in docs/features.md.
import { css, html, nothing, svg, type TemplateResult } from "lit";
import { clock, devicesIn, isLamp, nameOf, type Inventory, type MotionRoom, type Room, type Settings, type WakeLamp, wakeSpan, WAKE_BEFORE, WAKE_RISE } from "../core/model";
import type { Say } from "../core/texts";
import { told } from "../moments/line";
import { icon, roomIcon } from "../ui/icons";
import { box, lines, line } from "./box";

/** What the page lends to these parts. */
export interface Desk {
  t: Say; s: Settings; inv: Inventory;
  change(what: (s: Settings) => void): void;
  segment<V extends string | number>(label: string, options: [V, string][], value: V, pick: (v: V) => void): TemplateResult;
  pick(name: string, on: boolean, flip: () => void, image?: TemplateResult): TemplateResult;
  time(value: number, set: (v: number) => void, label: string, range?: [number, number]): TemplateResult;
  /** what a light sensor says right now */
  lux?(entity: string): number | undefined;
}

export const AFTER = [5, 10, 15, 20, 30, 45, 60, 90, 120, 180, 240, 300, 420, 600, 900, 1200, 1800, 2700, 3600, 5400, 7200, 10800, 14400];
export const LUX = [5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 70, 80, 100, 120, 150, 200, 250, 300, 350, 400, 450, 500, 650, 800, 1000, 1300, 1600, 2000, 2500, 3000, 4000, 5000];
export const BACK = [5, 10, 15, 20, 25, 30, 45, 60, 90, 120, 180, 240];
const DARK = 40, DARKEST = LUX.indexOf(2000);
/** the next step up or down, also from a value that is none of them */
export const stepped = (steps: number[], now: number, by: 1 | -1) => (by > 0 ? steps.find((x) => x > now) : steps.findLast((x) => x < now)) ?? now;
export const nearest = (steps: number[], now: number) => steps.reduce((best, x, i) => (Math.abs(x - now) < Math.abs(steps[best] - now) ? i : best), 0);

const eachOf = (s: Settings, room: string): MotionRoom => s.options.motion.each[room] ?? {};
/** Changes what is different in a room. What is like in the others is not written down. */
export function differ(s: Settings, room: string, what: (e: MotionRoom) => void): void {
  const e = { ...eachOf(s, room) };
  what(e);
  // bright has to be above dark, or the light would go on and off by itself
  if (e.bright !== undefined && e.bright <= (e.lux ?? DARK)) e.bright = stepped(LUX, Math.round((e.lux ?? DARK) * 1.3), 1);
  if (Object.keys(e).length) s.options.motion.each[room] = e; else delete s.options.motion.each[room];
}

const long = (d: Desk, seconds: number) => told(seconds * 1000, d.t, d.s.language);
const luxOf = (d: Desk, room: string) => devicesIn(d.inv, d.s, room).map((x) => x.entities?.lux).filter((x): x is string => !!x);

const lampsIn = (d: Desk, room: string) => devicesIn(d.inv, d.s, room).filter((x) => isLamp(x, d.s));
const without = (d: Desk, room: string) => lampsIn(d, room).filter((x) => d.s.options.motion.without.includes(x.id)).length;
const different = (d: Desk, room: string) => !!d.s.options.motion.each[room] || without(d, room) > 0;
/** In a few words what is different in a room. */
export function summary(d: Desk, room: string): string {
  const { t } = d, e = eachOf(d.s, room), all = lampsIn(d, room).length, off = without(d, room);
  return ([
    e.after !== undefined && t("apart.sum.after", long(d, e.after)), off > 0 && t("apart.sum.lamps", all - off, all), e.back ? t("apart.sum.back") : e.empty && t("apart.sum.empty"),
    e.lux !== undefined && t("apart.sum.lux", e.lux), e.bright !== undefined && t("apart.sum.bright"), e.away && t("apart.sum.away"),
  ].filter(Boolean) as string[]).join(" · ");
}
/** Rooms that are different say how. All others are only a name to tap. */
export function apartRows(d: Desk, rooms: Room[], open: (room: string) => void) {
  const own = rooms.filter((r) => different(d, r.id)), rest = rooms.filter((r) => !different(d, r.id));
  return html`${own.length ? html`<div class="doorsteps">${own.map((r) => html`<button class="r step" @click=${() => open(r.id)}><span class="disc on">${roomIcon(r.icon, 20)}</span><span class="t"><b>${r.name}</b><small>${summary(d, r.id)}</small></span>${icon("chevron", 18)}</button>`)}</div>` : nothing}
    ${rest.length ? html`<div class="chips">${rest.map((r) => html`<button class="chip" @click=${() => open(r.id)}>${roomIcon(r.icon, 18)}${r.name}</button>`)}</div>` : nothing}`;
}

const stepper = (d: Desk, label: string, text: string, less: (() => void) | undefined, more: (() => void) | undefined) => html`<span class="time"><button class="round" aria-label=${`${label}: ${d.t("apart.sooner")}`} ?disabled=${!less} @click=${less}>${icon("minus")}</button><b class="num" aria-live="polite">${text}</b><button class="round" aria-label=${`${label}: ${d.t("apart.later")}`} ?disabled=${!more} @click=${more}>${icon("plus")}</button></span>`;
const walk = (d: Desk, label: string, text: string, steps: number[], now: number, set: (v: number) => void) => stepper(d, label, text, now > steps[0] ? () => set(stepped(steps, now, -1)) : undefined, now < steps.at(-1)! ? () => set(stepped(steps, now, 1)) : undefined);
const choice = (name: string, sub: string, on: boolean, pick: () => void) => html`<button class="r choice" role="radio" aria-checked=${on} @click=${() => on || pick()}><span class="t"><b>${name}</b><small>${sub}</small></span><i class="dot"></i></button>`;
const turn = (name: string, sub: string, on: boolean, flip: () => void) => html`<button class="bh" role="switch" aria-checked=${on} @click=${flip}><span class="t"><b>${name}</b><small>${sub}</small></span><span class="sw"></span></button>`;
const sun = "linear-gradient(90deg, #14110f, #4a3a2c 35%, #b98a55 68%, #ffe3b0)";

/** Everything about one room: first what people change, then behind "More" what is right without them. */
export function apartSheet(d: Desk, room: Room, head: (title: string, sub: string) => TemplateResult, close: () => void, more: (topics: string[], changed: boolean, body: () => unknown) => unknown) {
  const { t, s } = d, o = s.options.motion, e = eachOf(s, room.id), set = (what: (e: MotionRoom) => void) => d.change((x) => differ(x, room.id, what)), lamps = lampsIn(d, room.id);
  const sensors = luxOf(d, room.id), hand = e.back ? "back" : e.empty ? "empty" : "stays";
  const flip = (list: string[], id: string) => { const i = list.indexOf(id); if (i < 0) list.push(id); else list.splice(i, 1); };
  const topics = [t("apart.more.dark"), ...(sensors.length ? [t("apart.more.sun")] : []), ...(e.back ? [t("apart.more.back")] : []), ...(s.house.modes.away ? [t("apart.more.away")] : [])];
  return html`${head(room.name, t("feature.motion"))}
    <section class="ask1"><h3 class="q1">${t("ask.motion.time")}</h3>
      ${d.segment(t("ask.motion.time"), [["usual", t("apart.after.usual", t("ask.minutes", o.minutes))], ["own", t("apart.after.own")]], e.after === undefined ? "usual" : "own", (v) => set((x) => { if (v === "own") x.after = x.after ?? Math.min(14400, o.minutes * 60); else delete x.after; }))}
      ${e.after === undefined ? nothing : lines(line(t("apart.after"), walk(d, t("apart.after"), long(d, e.after), AFTER, e.after, (v) => set((x) => (x.after = v)))))}</section>
    ${lamps.length > 1 ? html`<section class="ask1"><h3 class="q1">${t("ask.motion.lamps")}</h3><div class="chips">${lamps.map((x) => d.pick(nameOf(s, x), !o.without.includes(x.id), () => d.change((y) => flip(y.options.motion.without, x.id))))}</div></section>` : nothing}
    <section class="ask1"><h3 class="q1">${t("apart.hand")}</h3><div class="stack" role="radiogroup" aria-label=${t("apart.hand")}>
      ${choice(t("apart.hand.stays"), t(`apart.hand.stays.${s.house.hold}`), hand === "stays", () => set((x) => { delete x.back; delete x.empty; }))}
      ${choice(t("apart.hand.empty"), t("apart.hand.empty.sub"), hand === "empty", () => set((x) => { delete x.back; x.empty = true; }))}
      ${choice(t("apart.hand.back"), t("apart.hand.back.sub"), hand === "back", () => set((x) => { delete x.empty; x.back = { minutes: 20 }; }))}</div></section>
    ${more(topics, e.lux !== undefined || e.bright !== undefined || !!e.away || !!e.back?.with || (!!e.back && e.back.minutes !== 20), () => finer(d, room, e, set))}
    <div class="acts2">${different(d, room.id) ? html`<button class="btn" @click=${() => d.change((x) => { delete x.options.motion.each[room.id]; x.options.motion.without = x.options.motion.without.filter((id) => !lamps.some((l) => l.id === id)); })}>${icon("undo", 18)}${t("apart.reset")}</button>` : nothing}<button class="btn pri" @click=${close}>${t("nav.done")}</button></div>`;
}
function finer(d: Desk, room: Room, e: MotionRoom, set: (what: (e: MotionRoom) => void) => void) {
  const { t, s } = d, sensors = luxOf(d, room.id), now = sensors.map((x) => d.lux?.(x)).find((x) => x !== undefined), limit = e.lux ?? DARK, dark = s.options.motion.dark.includes(room.id);
  const others = s.rooms.filter((r) => r.id !== room.id && lampsIn(d, r.id).length), word = t(`apart.lux.${limit < 25 ? 0 : limit < 80 ? 1 : limit < 350 ? 2 : 3}`);
  return html`${e.back ? html`<section class="ask1"><h3 class="q1">${t("apart.hand.back")}</h3>${lines(
      line(t("apart.back.minutes"), walk(d, t("apart.back.minutes"), t("ask.minutes", e.back.minutes), BACK, e.back.minutes, (v) => set((x) => (x.back = { ...x.back!, minutes: v }))), t("apart.back.minutes.sub")),
      html`<div class="line"><span class="t"><b>${t("apart.back.with")}</b></span><div class="more chips">${d.pick(t("apart.back.any"), !e.back.with, () => set((x) => (x.back = { minutes: x.back!.minutes })))}${others.map((r) => d.pick(r.name, e.back!.with === r.id, () => set((x) => (x.back = { minutes: x.back!.minutes, with: r.id })), roomIcon(r.icon, 18)))}</div></div>`)}</section>` : nothing}
    ${sensors.length ? html`<section class="ask1"><h3 class="q1">${t("apart.lux")}</h3><p class="note">${t("apart.lux.sub")} ${now === undefined ? nothing : t(now < limit ? "apart.lux.on" : "apart.lux.off", Math.round(now))}</p>
      <div class="lv"><div class="l2"><span>${word}</span><b class="num">${t("apart.lx", limit)}</b></div><tars-slide .value=${nearest(LUX, limit)} .min=${0} .max=${DARKEST} .step=${1} .label=${t("apart.lux")} .text=${`${t("apart.lx", limit)}, ${word}`} .track=${sun} @slide=${(y: CustomEvent<number>) => set((x) => { const v = LUX[y.detail]; if (v === DARK) delete x.lux; else x.lux = v; })}></tars-slide>${now === undefined ? nothing : html`<i class="here" style="--x:${nearest(LUX, Math.min(2000, now)) / DARKEST}" aria-hidden="true"></i>`}</div></section>
      <section class="ask1">${turn(t("apart.bright"), t("apart.bright.sub"), e.bright !== undefined, () => set((x) => { if (x.bright === undefined) x.bright = Math.max(450, stepped(LUX, Math.round(limit * 1.5), 1)); else delete x.bright; }))}
      ${e.bright === undefined ? nothing : lines(line(t("apart.bright.at"), walk(d, t("apart.bright.at"), t("apart.lx", e.bright), LUX.filter((x) => x > limit), e.bright, (v) => set((x) => (x.bright = v)))))}</section>`
      : html`<section class="ask1">${turn(t("apart.dark"), t("ask.motion.dark.sub"), dark, () => d.change((x) => { const list = x.options.motion.dark, i = list.indexOf(room.id); if (i < 0) list.push(room.id); else list.splice(i, 1); }))}</section>`}
    ${s.house.modes.away ? html`<section class="ask1">${turn(t("apart.away"), t("apart.away.sub"), !!e.away, () => set((x) => { if (x.away) delete x.away; else x.away = true; }))}</section>` : nothing}`;
}

// ---------------------------------------------------------------- lamps that wake

/** How bright a lamp is so many minutes after the first light, as features/wake.py works it out. `rise`: until the brightest */
export const rises = (minute: number, goal: number, own: WakeLamp = {}, rise = WAKE_RISE): number => {
  const begins = Math.min(own.after ?? 0, rise - 1), top = Math.min(goal, own.most ?? 100);
  return minute < begins ? 0 : Math.round(1 + (top - 1) * ((minute - begins) / (rise - begins)) ** 2);
};
const ramp = (goal: number, own: WakeLamp, rise: number) => {
  const wide = 88 / rise, y = (m: number) => (28 - (26 * rises(m, goal, own, rise)) / goal).toFixed(1), from = Math.min(own.after ?? 0, rise - 1), points = Array.from({ length: rise - from + 1 }, (_, i) => `${((from + i) * wide).toFixed(1)} ${y(from + i)}`);
  return svg`<svg class="ramp" viewBox="0 0 88 28" preserveAspectRatio="none" aria-hidden="true"><path class="fl" d=${`M${(from * wide).toFixed(1)} 28 L${points.join(" L")} L88 28Z`}/><path class="ln" d=${`M${points.join(" L")}`}/></svg>`;
};
/** The alarm time that serves as the example: that of a workday, if there is one. */
const alarm = (d: Desk) => d.s.house.plan[d.s.house.skip.work.includes("waking") ? "free" : "work"].waking;
const span = (d: Desk) => wakeSpan(alarm(d), d.s.options.wake.before);
const begins = (d: Desk, own: WakeLamp) => span(d).begins + Math.min(own.after ?? 0, span(d).rise - 1);

const LEADS = [10, 20, 30];
/** Before the alarm time or with it. How long before is only asked of whoever wants that. `wide`: nothing stands beside it. */
export function wakeWhen(d: Desk, wide: boolean) {
  const { t, s } = d, before = s.options.wake.before ?? WAKE_BEFORE, { begins, full } = span(d), lead = before || WAKE_BEFORE;
  const set = (n: number) => d.change((x) => { if (n === WAKE_BEFORE) delete x.options.wake.before; else x.options.wake.before = n; });
  return box({ title: t("wake.when"), note: t("wake.when.sub", clock(begins), clock(full)), wide }, html`<div>
    ${d.segment(t("wake.when"), [["before", t("wake.when.before")], ["at", t("wake.when.at")]], before ? "before" : "at", (v) => { if ((v === "at") !== !before) set(v === "at" ? 0 : WAKE_BEFORE); })}
    <div class="lead ${before ? "shown" : ""}" ?inert=${!before}><div><h3 class="lab">${t("wake.when.lead")}</h3>${d.segment(t("wake.when.lead"), [...new Set([...LEADS, lead])].sort((a, b) => a - b).map((n) => [n, t("ask.minutes", n)] as [number, string]), lead, set)}</div></div></div>`);
}
export function wakeRows(d: Desk, open: (lamp: string) => void) {
  const w = d.s.options.wake, goal = d.s.house.curve.waking.level, { rise } = span(d), list = d.inv.devices.filter((x) => w.lamps.includes(x.id)).map((x) => ({ x, own: w.each?.[x.id] ?? {} })).sort((a, b) => (a.own.after ?? 0) - (b.own.after ?? 0));
  // what can only be on or off waits for the alarm time anyway
  return html`<div class="doorsteps">${list.filter(({ x }) => x.can).map(({ x, own }) => html`<button class="r step bare" @click=${() => open(x.id)}><span class="t"><b>${nameOf(d.s, x)}</b><small>${d.t("wake.order.from", clock(begins(d, own)), Math.min(goal, own.most ?? 100))}</small></span>${ramp(goal, own, rise)}${icon("chevron", 18)}</button>`)}</div>`;
}
/** Changes how one lamp wakes. What is like in the others is not written down. */
export function wakes(s: Settings, lamp: string, what: (e: WakeLamp) => void): void {
  const w = s.options.wake, e = { ...w.each?.[lamp] };
  what(e);
  if (!e.after) delete e.after;
  if (e.most === undefined || e.most >= s.house.curve.waking.level) delete e.most;
  const each = { ...w.each, [lamp]: e };
  if (!Object.keys(e).length) delete each[lamp];
  if (Object.keys(each).length) w.each = each; else delete w.each;
}
export function wakeSheet(d: Desk, lamp: string, head: (title: string, sub: string) => TemplateResult, close: () => void) {
  const { t, s } = d, x = d.inv.devices.find((y) => y.id === lamp);
  if (!x) return nothing;
  const own = s.options.wake.each?.[lamp] ?? {}, goal = s.house.curve.waking.level, most = Math.min(goal, own.most ?? 100), { rise, full } = span(d), after = Math.min(own.after ?? 0, rise - 1), set = (what: (e: WakeLamp) => void) => d.change((y) => wakes(y, lamp, what));
  return html`${head(nameOf(s, x), t("feature.wake"))}
    <div class="card rampbox">${ramp(goal, own, rise)}<span class="num">${clock(begins(d, {}))}</span><span class="num">${clock(full)}</span></div>
    <section class="ask1">${lines(line(t("wake.order.begins"), stepper(d, t("wake.order.begins"), clock(begins(d, own)), after > 0 ? () => set((e) => (e.after = after - 1)) : undefined, after < Math.min(rise, 20) - 1 ? () => set((e) => (e.after = after + 1)) : undefined)))}
      <div class="lv"><div class="l2"><span>${t("wake.most")}</span><b class="num">${most} %</b></div><tars-slide .value=${most} .min=${1} .max=${goal} .step=${1} .label=${t("wake.most")} .text=${`${most} %`} .track=${"linear-gradient(90deg, #2b1d12, #ffb066)"} @slide=${(e: CustomEvent<number>) => set((y) => (y.most = e.detail))}></tars-slide></div></section>
    <div class="acts2">${s.options.wake.each?.[lamp] ? html`<button class="btn" @click=${() => d.change((y) => wakes(y, lamp, (e) => { delete e.after; delete e.most; }))}>${icon("undo", 18)}${t("apart.reset")}</button>` : nothing}<button class="btn pri" @click=${close}>${t("nav.done")}</button></div>`;
}

export const apartStyle = css`
  .doorsteps { display: grid; gap: 8px; } .step { min-height: 64px; padding-right: 16px; background: var(--row); } .step.bare { padding-left: 18px; } .step > svg:last-child { flex: none; color: var(--dim); } .step small { text-wrap: pretty; }
  @container (min-width: 620px) { .doorsteps { grid-template-columns: repeat(2, minmax(0, 1fr)); } .step:last-child:nth-child(odd) { grid-column: 1 / -1; } }
  .morebar { display: flex; align-items: center; gap: 14px; width: 100%; min-height: 64px; padding: 12px 18px; border-radius: 22px; text-align: left; box-shadow: inset 0 0 0 1px var(--line); transition: background-color .3s; } .morebar .t { flex: 1; display: grid; gap: 2px; min-width: 0; } .morebar b { font-weight: 500; } .morebar small { color: var(--dim); font-size: 14px; line-height: 1.35; } .morebar > svg { flex: none; color: var(--dim); rotate: 90deg; transition: rotate .45s var(--out); } .morebar[aria-expanded="true"] > svg { rotate: -90deg; } .morebar .own { width: 9px; height: 9px; flex: none; border-radius: 50%; background: var(--amber); }
  .morebar[aria-expanded="true"] ~ :is(.box, .ask1) { animation: rise .45s var(--out) backwards; } @media (hover: hover) and (pointer: fine) { .morebar:hover { background: var(--row); } }
  .lead { display: grid; grid-template-rows: 0fr; opacity: 0; transition: grid-template-rows .45s var(--out), opacity .3s; } .lead.shown { grid-template-rows: 1fr; opacity: 1; } .lead > div { overflow: hidden; min-height: 0; display: grid; gap: 8px; } .lead .lab { margin: 16px 0 0; }
  .ramp { width: 88px; height: 28px; flex: none; overflow: visible; } .ramp .fl { fill: rgba(255, 176, 102, .2); } .ramp .ln { fill: none; stroke: var(--amber); stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; vector-effect: non-scaling-stroke; }
  .rampbox { display: grid; grid-template-columns: 1fr auto; gap: 8px; padding: 20px; color: var(--dim); font-size: 14px; } .rampbox .ramp { grid-column: 1 / -1; width: 100%; height: 96px; }
  .ask1 { display: grid; gap: 14px; padding-top: 22px; box-shadow: 0 -1px 0 var(--line); } .q1 { font-size: 17px; font-weight: 500; letter-spacing: -.015em; line-height: 1.28; } .ask1 > .note { margin: -8px 0 0; } .ask1 .t { display: grid; gap: 3px; min-width: 0; } .ask1 .t small { font-size: 14px; line-height: 1.4; color: var(--dim); text-wrap: pretty; } .ask1 .choice { background: var(--row); }
  .lv { position: relative; display: grid; gap: 8px; } .l2 { display: flex; justify-content: space-between; gap: 12px; font-size: 15px; } .here { position: absolute; left: calc(24px + var(--x) * (100% - 48px)); bottom: -9px; width: 7px; height: 7px; margin-left: -3.5px; border-radius: 50%; background: var(--amber); transition: left .6s var(--out); }
  .acts2 { display: grid; gap: 10px; padding-top: 4px; } .sheet.apart > div, .sheet.waking > div { gap: 22px; }
`;
