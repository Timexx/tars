// The look of <tars-guest-room>, on top of ui/style.ts. One column, large and calm.
import { css } from "lit";

export const roomStyles = css`
  /* a column, so that the morning page can fill whatever height there is */
  :host { display: flex; flex-direction: column; container-type: inline-size; }
  main { width: 100%; max-width: 480px; margin: 0 auto; display: flex; flex-direction: column; gap: 18px; padding: calc(14px + env(safe-area-inset-top)) calc(16px + env(safe-area-inset-right)) calc(32px + env(safe-area-inset-bottom)) calc(16px + env(safe-area-inset-left)); transition: scale .5s var(--out), filter .5s var(--out); }
  /* inside TARS the sheet around it has a name and a margin already */
  :host([host]) main { padding: 0 0 8px; max-width: none; } :host([host]) header .line { min-height: 0; }
  main.back { scale: .95; filter: brightness(.8); }
  main > * { flex: none; }
  .cascade > * { animation: come .56s var(--out) backwards; }
  .cascade > :nth-child(2) { animation-delay: 50ms; } .cascade > :nth-child(3) { animation-delay: 95ms; } .cascade > :nth-child(4) { animation-delay: 135ms; } .cascade > :nth-child(n + 5) { animation-delay: 170ms; }
  @keyframes come { from { opacity: 0; transform: translateY(16px); } }

  header .line { display: flex; align-items: center; justify-content: space-between; gap: 12px; min-height: 44px; }
  header .helped { color: var(--warm); }
  header h1 { margin-top: 4px; overflow-wrap: anywhere; }
  /* a new greeting comes up like light, when the evening turns into a good night */
  .greet { animation: greet 1.1s var(--out); } @keyframes greet { from { opacity: 0; filter: blur(6px); } }
  section > .lab, .lab { margin-bottom: 10px; }

  .light { padding: 0 0 16px; overflow: hidden; display: grid; gap: 14px; }
  .light > .btn { margin: 0 16px; width: auto; }
  .pic { display: block; width: 100%; height: 190px; background: #221d1a; }
  .pic:active { filter: brightness(1.08); }
  .level { display: grid; grid-template-columns: auto 1fr auto; align-items: center; gap: 10px; padding: 0 16px; }
  .level p { text-align: center; font-size: 34px; font-weight: 350; letter-spacing: -.03em; line-height: 1.15; }
  .level p.isoff { font-size: 19px; letter-spacing: 0; font-weight: 400; color: var(--dim); text-wrap: balance; }
  .round.big { width: 56px; height: 56px; touch-action: manipulation; user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; }

  .scenes { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
  @container (min-width: 440px) { .scenes { grid-template-columns: repeat(4, minmax(0, 1fr)); } }
  .scene { display: flex; flex-direction: column; border-radius: 18px; overflow: hidden; background: var(--card); box-shadow: var(--edge); text-align: center; transition: transform .5s var(--spring), background-color .24s var(--out), color .24s, box-shadow .24s; }
  .scene:active { transform: scale(.95); transition-duration: .12s; }
  .scene .small { display: block; height: 76px; transition: filter .55s var(--out), opacity .55s var(--out); }
  .scene .name { flex: 1; display: grid; place-items: center; min-height: 44px; padding: 6px 8px; font-size: 15px; line-height: 1.2; overflow-wrap: anywhere; }
  .scene[aria-pressed="true"] { background: var(--text); color: var(--ink); font-weight: 500; box-shadow: 0 0 0 2px var(--text); }
  .dark .scene .small { opacity: .45; filter: saturate(.6); }

  .row { padding-left: 14px; display: grid; grid-template-columns: 62px minmax(0, 1fr) auto; }
  .row .when { font-size: 22px; font-weight: 350; letter-spacing: -.02em; text-align: left; color: var(--text); }
  .row .when svg { color: var(--dim); }
  .row .chip { background: var(--row-hi); padding: 0 14px; }
  .row .t small + small { margin-top: 1px; }
  /* on a narrow phone the button goes below, the words need the width */
  @container (max-width: 379px) { .row { grid-template-columns: 56px minmax(0, 1fr); } .row .chip { grid-column: 2; justify-self: start; margin-top: 2px; } }
  .end { text-align: center; padding: 4px 8px 0; }

  .dead { display: flex; gap: 16px; align-items: center; background: color-mix(in srgb, var(--amber) 16%, var(--card)); }
  .dead b, .again b { display: block; font-weight: 500; text-wrap: balance; }
  .dead .note { display: block; margin-top: 4px; }
  .again { display: grid; gap: 14px; background: var(--card); }
  .two { display: flex; flex-wrap: wrap; gap: 8px; } .two .btn { flex: 1 1 170px; width: auto; }

  .sheetbody { display: grid; gap: 16px; }
  .stepper { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
  .stepper .time { font-size: clamp(56px, 22cqw, 84px); font-weight: 300; letter-spacing: -.05em; line-height: 1; }
  .chips.mid { justify-content: center; }
  .choice .dot { width: 22px; height: 22px; margin: 0 4px; border-radius: 50%; flex: none; box-shadow: inset 0 0 0 2px var(--dim); transition: box-shadow .24s var(--out); }
  .choice[aria-checked="true"] { box-shadow: inset 0 0 0 2px var(--text); } .choice[aria-checked="true"] .dot { box-shadow: inset 0 0 0 7px var(--text); }

  .notes { position: fixed; left: 0; right: 0; top: calc(10px + env(safe-area-inset-top)); z-index: 40; display: grid; justify-items: center; gap: 8px; padding: 0 16px; pointer-events: none; }
  .toast { display: flex; gap: 10px; align-items: center; max-width: 440px; padding: 13px 18px; border-radius: 22px; background: #f2efe9; color: #141311; font-size: 15px; line-height: 1.35; box-shadow: 0 10px 30px rgba(0, 0, 0, .45); animation: drop .5s var(--spring); }
  @keyframes drop { from { opacity: 0; transform: translateY(-14px); } }
  .toast.off { background: #4a3a22; color: #ffe2b3; }

  /* morning: the colours of a sunrise, dark writing on them */
  .morning { flex: 1; max-width: none; justify-content: space-between; gap: 32px; position: relative; isolation: isolate; overflow: hidden; color: #24140c; background: linear-gradient(180deg, #f28a4b 0%, #ffa964 45%, #ffcf9a 100%); padding-top: calc(56px + env(safe-area-inset-top)); animation: dawn 1.4s var(--out); }
  .morning .sun { position: absolute; z-index: -1; left: 50%; bottom: -34%; width: 190%; aspect-ratio: 1; translate: -50% 0; background: radial-gradient(closest-side, rgba(255, 244, 214, .95), rgba(255, 236, 190, .55) 35%, rgba(255, 214, 150, .2) 65%, transparent); animation: sunup 2.4s var(--out); }
  .morning .hello { width: 100%; max-width: 448px; margin: 0 auto; text-align: center; display: grid; gap: 8px; }
  .morning .time { font-size: clamp(72px, 28cqw, 128px); font-weight: 280; letter-spacing: -.06em; line-height: 1; }
  .morning .hello p:last-child { font-size: 18px; }
  .morning .stack { width: 100%; max-width: 448px; margin: 0 auto; }
  .morning .up { background: #24140c; color: #fff3e4; min-height: 64px; border-radius: 32px; font-size: 19px; }
  .morning .more { background: rgba(255, 248, 238, .62); color: #24140c; }
  .morning .quiet { min-height: 44px; text-align: center; font-size: 15px; text-decoration: underline; text-underline-offset: 3px; }
  .morning button:focus-visible { outline-color: #24140c; }
  @keyframes dawn { from { filter: brightness(.35) saturate(1.2); } }
  @keyframes sunup { from { translate: -50% 18%; opacity: .4; } }
  @media (prefers-reduced-motion: reduce) { *, *::before, *::after { animation: none !important; transition: none !important; } }
`;
