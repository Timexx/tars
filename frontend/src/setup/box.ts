// The grid of the pages behind the features. All of them are built alike: a picture with the name and the switch, then cards on two
// equal columns, each with one question. In a card the same again and again: what it is on the left, what changes it on the right.
import { css, html, nothing, type TemplateResult } from "lit";

type Part = TemplateResult | typeof nothing | (TemplateResult | typeof nothing)[];
/** `wide`: over both columns. `turn`: the question is a switch itself, and what is in the card only counts while it is on. */
interface Box { title: string; note?: string; wide?: boolean; turn?: { on: boolean; flip: () => void; disabled?: boolean } }

export function box({ title, note, wide, turn }: Box, body: Part = nothing) {
  const words = html`<span class="t"><b role="heading" aria-level="2">${title}</b>${note ? html`<small>${note}</small>` : nothing}</span>`;
  return html`<section class="card box ${wide ? "wide" : ""}">${turn
    ? html`<button class="bh" role="switch" aria-checked=${turn.on} aria-label=${title} ?disabled=${turn.disabled} @click=${turn.flip}>${words}<span class="sw"></span></button>`
    : html`<div class="bh">${words}</div>`}${body}</section>`;
}
export const lines = (...all: Part[]) => html`<div class="lines">${all}</div>`;
export const line = (name: string, control: Part, sub?: string) => html`<div class="line"><span class="t"><b>${name}</b>${sub ? html`<small>${sub}</small>` : nothing}</span>${control}</div>`;
/** Rooms below each other: the name, its lamps, and all of them at once. */
export const roomLine = (icon: TemplateResult, name: string, chips: Part, all: Part = nothing) => html`<div class="room"><h3>${icon}<span>${name}</span></h3><div class="chips">${chips}</div>${all}</div>`;

export const boxStyle = css`
  .ask { gap: 14px; } .pg > .ask { display: grid; align-content: start; }
  .card.hero { max-width: none; padding: 0; display: grid; overflow: hidden; } .hero .im { order: -1; aspect-ratio: 320 / 144; min-height: 0; overflow: hidden; } .hero .im .art { display: block; width: 100%; height: 100%; transition: filter .4s; } .hero.rests .art { filter: saturate(.35) brightness(.72); }
  .hero .tx { display: grid; gap: 8px; align-content: center; padding: 20px 18px 18px; } .hero .h { font-size: 31px; } .hero .r { margin-top: 10px; padding-right: 14px; }
  .box { display: grid; gap: 16px; align-content: start; padding: 18px; min-width: 0; }
  .bh { display: flex; align-items: center; justify-content: space-between; gap: 16px; width: 100%; text-align: left; } .box .t { display: grid; gap: 3px; min-width: 0; } .bh b { font-size: 17px; font-weight: 500; letter-spacing: -.015em; line-height: 1.28; text-wrap: balance; } .box .t small { font-size: 14px; line-height: 1.4; color: var(--dim); text-wrap: pretty; } button.bh { min-height: 44px; } .bh:disabled { opacity: .5; cursor: default; }
  .box > .taken { margin-top: -6px; } .box > .note { margin: 0; } .box .hint { background: var(--amber-bg); } .box > .btn.small { justify-self: start; width: auto; }
  .lines { display: grid; container: lines / inline-size; margin: -8px 0 -10px; } .lines > .line { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 4px 14px; min-height: 64px; padding: 8px 0; } .lines > .line + .line { box-shadow: 0 -1px 0 var(--line); } .lines .t { flex: 1 1 130px; } .lines .t b { font-weight: 450; } .lines .time { margin-right: -4px; } .lines .more { flex: 1 1 100%; padding: 4px 0 8px; } .lines .ctl { display: flex; align-items: center; gap: 12px; } .lines .swb { display: grid; place-items: center; min-height: 44px; flex: none; } .lines .swb .sw { display: block; }
  /* too narrow for a time and a switch beside the name: the switch stays where all of them are, the time goes below */
  @container lines (max-width: 350px) { .lines .ctl { display: contents; } .ctl .swb { order: 1; } .ctl .time { order: 2; flex: 1 1 100%; margin-left: -4px; } }
  .byroom { display: grid; margin: -12px 0; } .byroom > .room { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 8px 12px; padding: 14px 0; } .byroom > .room + .room { box-shadow: 0 -1px 0 var(--line); } .byroom h3 { display: flex; align-items: center; gap: 10px; min-height: 28px; font-size: 15px; font-weight: 500; line-height: 1.25; } .byroom h3 svg { flex: none; color: var(--dim); } .byroom .chips { grid-column: 1 / -1; grid-row: 2; }
  .byroom .all { --reach: -8px min(0px, calc((100% - 44px) / 2)) 0; position: relative; min-height: 28px; padding: 0 10px; margin-right: -10px; border-radius: 16px; color: var(--dim); font-size: 14px; } .byroom .all::before { content: ""; position: absolute; inset: var(--reach); } .byroom .all:hover { color: var(--text); }
  .doors { display: grid; gap: 18px; } .door { display: grid; gap: 14px; } .door + .door { padding-top: 18px; box-shadow: 0 -1px 0 var(--line); } .door .view { aspect-ratio: 320 / 104; max-height: 184px; border-radius: 16px; overflow: hidden; } .door .view svg { display: block; width: 100%; height: 100%; } .door .in { display: grid; gap: 12px; align-content: start; } .door h3:not(.lab) { display: flex; align-items: center; gap: 10px; font-weight: 500; } .door h3 svg { color: var(--dim); } .to { display: grid; gap: 10px; animation: rise .45s var(--out); } .to .lab { margin: 4px 0 0; }
  /* the picture begins where the second column does, or would */
  @container (min-width: 540px) { .hero { grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: 14px; min-height: 210px; } .hero .im { order: 0; aspect-ratio: auto; position: relative; } .hero .im .art { position: absolute; inset: 0; } .hero .tx { padding: 22px 6px 22px 18px; } }
  @container (min-width: 620px) {
    .door { grid-template-columns: minmax(0, 5fr) minmax(0, 7fr); gap: 20px; align-items: start; }
    .byroom > .room { grid-template-columns: 148px minmax(0, 1fr) 44px; align-items: start; gap: 12px; padding: 12px 0; } .byroom .chips { grid-column: 2; grid-row: 1; } .byroom h3, .byroom .all { min-height: 44px; } .byroom .all { grid-column: 3; justify-self: end; --reach: 0 min(0px, calc((100% - 44px) / 2)); }
  }
  @container (min-width: 760px) {
    .ask { grid-template-columns: repeat(2, minmax(0, 1fr)); } .ask > * { grid-column: 1 / -1; } .ask > .box:not(.wide) { grid-column: auto; }
    .hero { min-height: 248px; } .hero .tx { padding: 28px 10px 28px 24px; } .hero .h { font-size: clamp(32px, 4.2cqi, 44px); } .hero .r { max-width: 400px; }
    .box { padding: 22px 24px 24px; gap: 18px; } .bh b { font-size: 18.5px; } .box .t small { font-size: 14.5px; }
  }
  @container (min-width: 1000px) { .byroom > .room { grid-template-columns: 190px minmax(0, 1fr) 44px; } .hero .tx { padding: 32px 24px 32px 32px; } .box { padding: 26px 30px 28px; } }
`;
