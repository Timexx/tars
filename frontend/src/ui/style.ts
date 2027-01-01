import { css, unsafeCSS } from "lit";

/** Windows in which the editor for light moments is a workbench: everything in sight, and only the list of lamps scrolls. */
export const WORK = unsafeCSS("(min-width: 900px) and (min-height: 560px)");

/** Colours, and how plain elements look without a class. All that an extra shares with TARS, see extras/kit.ts. */
export const base = css`
  :host {
    --bg: #1b1a18; --bg2: #211f1d; --card: #302e2a; --row: #3a3834; --row-hi: #45423c; --disc: #47443f; --sheet: #262522;
    --text: #f2efe9; --dim: rgba(242, 239, 233, .76); --faint: rgba(242, 239, 233, .2); --line: rgba(255, 255, 255, .11);
    --edge: inset 0 0 0 1px rgba(255, 255, 255, .09); --ink: #141311;
    --warm: #ffc58f; --warm-bg: rgba(255, 170, 90, .22); --green: #a8eac3; --green-bg: rgba(127, 214, 164, .2);
    --amber: #ffc46b; --amber-bg: rgba(255, 159, 10, .18); --blue: #92cbf6; --blue-bg: rgba(110, 180, 240, .18); --red: #ffb1a3; --red-bg: rgba(255, 107, 84, .2);
    --out: cubic-bezier(.2, .8, .2, 1); --spring: cubic-bezier(.34, 1.45, .64, 1);
    color: var(--text); font: 14.5px/1.5 "Geist Variable", "Geist", system-ui, -apple-system, "Segoe UI", sans-serif;
    -webkit-font-smoothing: antialiased; -webkit-tap-highlight-color: transparent;
  }
  @supports (transition-timing-function: linear(0, 1)) { :host { --spring: linear(0, .066, .22, .409, .597, .761, .89, .983, 1.042, 1.073, 1.083, 1.079, 1.067, 1.052, 1.036, 1.022, 1.011, 1.002, .997, .994, .993, .993, 1); } }
  *, *::before, *::after { box-sizing: border-box; min-width: 0; }
  h1, h2, h3, p, ul, ol { margin: 0; padding: 0; font-weight: inherit; font-size: inherit; list-style: none; }
  svg { display: block; flex: none; fill: currentColor; }
  button { font: inherit; color: inherit; margin: 0; border: 0; background: none; padding: 0; cursor: pointer; text-align: inherit; touch-action: manipulation; }
  :focus { outline: none; }
  :focus-visible { outline: 2px solid var(--text); outline-offset: 2px; }
  main:focus-visible, [role="dialog"]:focus-visible { outline: none; } /* they only receive the focus so that screen readers start there */
  @media (prefers-reduced-motion: reduce) { *, *::before, *::after { animation: none !important; transition: none !important; } }
`;
/** Everything with a name. */
export const looks = css`
  .h { font-size: clamp(34px, 5.2vw, 46px); font-weight: 420; letter-spacing: -.045em; line-height: 1.04; text-wrap: balance; overflow-wrap: break-word; }
  .lead { font-size: 16px; line-height: 1.45; color: var(--dim); text-wrap: pretty; max-width: 34em; }
  .note { font-size: 13.5px; line-height: 1.45; color: var(--dim); text-wrap: pretty; }
  .lab { display: block; font-size: 13.5px; color: var(--dim); margin-bottom: 10px; }
  .card { border-radius: 22px; background: var(--card); box-shadow: var(--edge); padding: 14px 16px; }
  .stack { display: grid; gap: 8px; }
  .btn { min-height: 50px; border-radius: 25px; padding: 0 22px; display: flex; align-items: center; justify-content: center; gap: 10px; font-weight: 500; width: 100%; background: var(--row); transition: transform .5s var(--spring), background-color .24s var(--out), color .24s, opacity .24s; }
  .btn:active, .tap:active { transform: scale(.97); transition-duration: .12s; }
  .btn.pri { background: var(--text); color: var(--ink); }
  .btn.line { background: none; box-shadow: inset 0 0 0 1px rgba(242, 239, 233, .4); }
  .btn.small { min-height: 40px; border-radius: 20px; padding: 0 16px; width: auto; font-size: 13.5px; }
  .btn:disabled { opacity: .45; cursor: default; transform: none; }
  .chip { min-height: 40px; padding: 0 16px; border-radius: 20px; background: var(--row); font-size: 13.5px; display: inline-flex; align-items: center; gap: 8px; flex: none; transition: transform .5s var(--spring), background-color .24s var(--out), color .24s; }
  .chip:active { transform: scale(.96); transition-duration: .12s; }
  .chip[aria-pressed="true"], .chip[aria-checked="true"] { background: var(--text); color: var(--ink); font-weight: 500; }
  .chips { display: flex; flex-wrap: wrap; gap: 8px; }
  .round { width: 40px; height: 40px; border-radius: 50%; display: grid; place-items: center; background: var(--row); flex: none; transition: transform .5s var(--spring), background-color .24s var(--out); }
  .round:active { transform: scale(.9); transition-duration: .12s; }
  .round:disabled { opacity: .4; cursor: default; }
  .r { display: flex; align-items: center; gap: 12px; min-height: 54px; width: 100%; padding: 8px 12px 8px 8px; border-radius: 16px; background: var(--row); transition: transform .5s var(--spring), background-color .24s var(--out), color .24s; }
  button.r:active { transform: scale(.985); transition-duration: .12s; }
  .r .disc, .disc { width: 36px; height: 36px; border-radius: 50%; display: grid; place-items: center; background: var(--disc); flex: none; transition: background-color .4s, color .4s; }
  .r.on .disc, .disc.on { background: var(--warm-bg); color: var(--warm); }
  .r .t { flex: 1; line-height: 1.3; }
  .r .t b { display: block; font-weight: 500; overflow-wrap: anywhere; }
  .r .t small { display: block; font-size: 12.5px; color: var(--dim); text-wrap: pretty; }
  /* on is warm, as everywhere. No white: a page full of switches stays calm */
  .sw { width: 44px; height: 26px; border-radius: 13px; background: rgba(242, 239, 233, .1); box-shadow: inset 0 0 0 1px rgba(242, 239, 233, .14); position: relative; flex: none; transition: background-color .4s var(--out), box-shadow .4s; }
  .sw::after { content: ""; position: absolute; left: 3px; top: 3px; width: 20px; height: 20px; border-radius: 10px; background: #a8a49c; transition: transform .5s var(--spring), width .2s var(--out), background-color .4s, box-shadow .4s; }
  :active > .sw::after { width: 24px; } [aria-checked="true"]:active > .sw::after { transform: translateX(14px); }
  [aria-checked="true"] > .sw { background: rgba(255, 170, 90, .26); box-shadow: inset 0 0 0 1px rgba(255, 197, 143, .3); }
  [aria-checked="true"] > .sw::after { transform: translateX(18px); background: var(--warm); box-shadow: 0 0 12px rgba(255, 178, 104, .45); }
  .seg { display: grid; grid-auto-flow: column; grid-auto-columns: minmax(0, 1fr); background: var(--row); border-radius: 24px; padding: 4px; }
  .seg button { min-height: 40px; border-radius: 20px; text-align: center; font-size: 13.5px; line-height: 1.2; padding: 4px 8px; transition: background-color .24s var(--out), color .24s; }
  .seg [aria-checked="true"] { background: var(--text); color: var(--ink); font-weight: 500; }
  .field { width: 100%; min-height: 50px; border: 0; border-radius: 16px; background: var(--row); box-shadow: var(--edge); color: var(--text); font: inherit; font-size: 16px; padding: 0 16px; }
  .field::placeholder { color: rgba(242, 239, 233, .5); }
  .field:focus-visible { outline: 2px solid var(--text); outline-offset: 0; }
  .pill { font-size: 12px; line-height: 1; padding: 5px 9px; border-radius: 12px; background: var(--row-hi); color: var(--dim); white-space: nowrap; flex: none; }
  .pill.green { background: var(--green-bg); color: var(--green); }
  .pill.amber { background: var(--amber-bg); color: var(--amber); }
  .num { font-variant-numeric: tabular-nums; }
  .hint { display: flex; gap: 12px; align-items: flex-start; border-radius: 16px; padding: 12px 14px; background: var(--amber-bg); color: var(--text); }
  .hint svg { color: var(--amber); margin-top: 1px; }
  .hint.calm { background: var(--card); } .hint.calm svg { color: var(--warm); }
  .hint b { font-weight: 500; }
  .sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  .spin { display: block; width: 26px; height: 26px; border-radius: 50%; border: 2.5px solid currentColor; border-right-color: transparent; animation: spin .9s linear infinite; } @keyframes spin { to { rotate: 1turn; } }
  /* What looks smaller than a fingertip can still be hit like one: a layer nobody sees reaches 44 px. Where the
     neighbours are closer than that, a part says with --reach how far it may go, so that both meet in the middle.
     In a segment and in a row of tabs they stand shoulder to shoulder: only up and down. */
  .chip, .round, .btn.small, .seg button, .tabs button, .swb, .r > .open, .top2 > .more, .toast button, button.dev, button.mini, button.leave, button.later, button.disc, .rh > .all { position: relative; }
  :is(.chip, .round, .btn.small, .seg button, .tabs button, .swb, .r > .open, .top2 > .more, .toast button, button.dev, button.mini, button.leave, button.later, button.disc, .rh > .all)::before { content: ""; position: absolute; inset: var(--reach, min(0px, calc((100% - 44px) / 2))); border-radius: inherit; }
  .seg button, .tabs button { --reach: min(0px, calc((100% - 44px) / 2)) 0; }
  @keyframes rise { from { opacity: 0; transform: translateY(14px); } }
  @media (hover: hover) and (pointer: fine) { .chip:not([aria-pressed="true"]):not([aria-checked="true"]):hover, .btn:not(.pri):not(.line):not(:disabled):hover, button.r:hover, .round:not(:disabled):hover { background: var(--row-hi); } }
`;
/** Look of TARS: warm, dark, calm. One large statement, few words, one main button. */
export const style = css`${base}${looks}`;

/** For the phone of a guest, who sees TARS for the first time: everything a little larger. Goes after `style`. */
export const roomy = css`
  :host { font-size: 16px; }
  .lead { font-size: 18px; } .note, .lab { font-size: 15px; } .card { padding: 16px; }
  .btn { min-height: 54px; border-radius: 27px; padding: 0 24px; } .btn.small { min-height: 44px; border-radius: 22px; padding: 0 18px; font-size: 15px; }
  .chip { min-height: 44px; padding: 0 17px; border-radius: 22px; font-size: 15px; } .round { width: 44px; height: 44px; }
  .r { min-height: 60px; padding: 9px 14px 9px 10px; border-radius: 18px; } .r .disc, .disc { width: 40px; height: 40px; } .r .t small { font-size: 14px; }
  .sw { width: 50px; height: 30px; border-radius: 15px; } .sw::after { width: 24px; height: 24px; border-radius: 12px; } :active > .sw::after { width: 28px; } [aria-checked="true"]:active > .sw::after { transform: translateX(16px); } [aria-checked="true"] > .sw::after { transform: translateX(20px); }
  .seg { border-radius: 26px; } .seg button { min-height: 44px; border-radius: 22px; font-size: 15px; }
  .field { min-height: 54px; border-radius: 18px; font-size: 17px; padding: 0 18px; } .pill { font-size: 13px; padding: 6px 10px; } .hint { border-radius: 18px; padding: 14px 16px; }
`;
