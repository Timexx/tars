// The air of a room on one line: where it is good, and where a whole day in this room was.
import { css, html } from "lit";
import type { Home } from "../core/home";

/** Drier than the first and damper than the last is not drawn. */
const LOW = 20, HIGH = 80;
const at = (v: number) => `${((Math.min(HIGH, Math.max(LOW, v)) - LOW) / (HIGH - LOW)) * 100}%`;

export const band = (good: { from: number; to: number }, air: Home["air"][string]) =>
  html`<i class="band ${air.bad ?? ""}" style="--a:${at(good.from)};--b:${at(good.to)};--v:${at(air.mean ?? good.from)}" aria-hidden="true"></i>`;

export const bandStyle = css`
  .band { position: relative; display: block; height: 6px; margin: 7px 0; border-radius: 3px; background: linear-gradient(90deg, rgba(255, 255, 255, .1) calc(var(--a) - 3%), rgba(127, 214, 164, .5) calc(var(--a) + 3%), rgba(127, 214, 164, .5) calc(var(--b) - 3%), rgba(255, 255, 255, .1) calc(var(--b) + 3%)); }
  .band::after { content: ""; position: absolute; top: -4px; left: var(--v); width: 14px; height: 14px; margin-left: -7px; border-radius: 50%; background: var(--green); box-shadow: 0 0 0 3px var(--ground, var(--bg)); transition: left 1.2s var(--out), background-color .6s; animation: settle 1.1s .25s var(--out) backwards; } .band:is(.damp, .dry)::after { background: var(--amber); }
  @keyframes settle { from { left: 50%; opacity: 0; } }
`;
