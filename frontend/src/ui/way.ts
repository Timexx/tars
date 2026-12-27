// A page with a few numbered steps and, beside them, what is in the text that is copied there: with an AI, and for help.
import { css } from "lit";

export const wayStyle = css`
    :host { display: block; container-type: inline-size; } .pg { display: grid; gap: 20px; align-content: start; } .pg > * { animation: rise .5s var(--out) backwards; } .pg > :nth-child(2) { animation-delay: 50ms; } .pg > :nth-child(n + 3) { animation-delay: 95ms; }
    aside { display: grid; gap: 10px; max-width: 46em; } @container (min-width: 500px) { .ask aside { grid-template-columns: repeat(2, minmax(0, 1fr)); } } .only { grid-column: 1 / -1; } .sees ul { display: grid; gap: 9px; } .sees li { display: flex; gap: 10px; line-height: 1.35; } .sees li svg { margin-top: 1px; } .ok svg { color: var(--green); } .no svg { color: var(--red); }
    .way, .steps, .side { display: grid; gap: 20px; align-content: start; } .steps section { display: grid; gap: 10px; } .steps h2 { display: flex; gap: 10px; align-items: baseline; font-size: 15.5px; line-height: 1.3; } .steps h2 i { flex: none; width: 24px; height: 24px; border-radius: 50%; display: grid; place-items: center; font: 500 12.5px/1 inherit; font-style: normal; background: var(--warm-bg); color: var(--warm); translate: 0 2px; } .steps .btn { justify-self: start; width: auto; min-width: 180px; } .steps .note { margin-top: -4px; }
    .side { gap: 12px; } .side aside { max-width: none; } .code { font: 13px/1.5 ui-monospace, "SF Mono", Menlo, monospace; padding: 12px 16px; resize: vertical; user-select: text; -webkit-user-select: text; } textarea.code { font-size: 16px; } @media (pointer: fine) { textarea.code { font-size: 13px; } } code.code { display: block; min-height: 0; overflow-wrap: anywhere; } .soon { display: grid; place-items: center; min-height: 140px; color: var(--dim); }
    @container (min-width: 760px) { .way { grid-template-columns: minmax(0, 1.5fr) minmax(260px, 1fr); gap: 36px; } }
`;
