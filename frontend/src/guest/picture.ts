// The drawn pictures of the pages for guests: a room in its light, and the light switch on the wall. Light has no edge
// anywhere: it falls off like a bell, as in `glow` of ui/motion.ts.
import { css, html, svg } from "lit";
import { toneCss } from "../core/tone";
import type { Scene } from "./types";

/** What a scene looks like before the lamps have said so themselves. */
export const SCENE_COLOUR: Record<Scene, string> = { bright: toneCss({ k: 3200 }), cosy: toneCss({ k: 2200 }), read: toneCss({ k: 2700 }), night: toneCss({ h: 20, s: 92 }) };
export const SCENE_LEVEL: Record<Scene, number> = { bright: 100, cosy: 45, read: 75, night: 8 };
/** How much each lamp of the picture has of the light: the one at the ceiling, the standing one, the small one at the floor. */
const SHARE: Record<Scene, [number, number, number]> = { bright: [1, 0, 0], cosy: [.55, .9, 0], read: [0, 1, 0], night: [0, 0, 1.9] };

/** 0 when off. Low light can still be seen, the eye sees much more in the dark than the number says. */
export const power = (on: boolean, level: number) => (on ? .25 + .75 * Math.pow(Math.min(100, Math.max(0, level)) / 100, .7) : 0);

const bell = (id: string) => svg`<radialGradient id=${id}>${Array.from({ length: 9 }, (_, i) => svg`<stop offset=${i / 8} stop-opacity=${(.5 + .5 * Math.cos((Math.PI * i) / 8)).toFixed(3)}></stop>`)}</radialGradient>`;

export interface Look { on: boolean; level: number; scene: Scene | null; colour: string | null }

/** `id` keeps the gradients of several pictures apart. `view` is the part that is shown. */
export function roomPicture(id: string, look: Look, view = "0 0 360 190") {
  const scene = look.scene ?? "bright", k = power(look.on, look.level), [top, side, low] = SHARE[scene];
  const c = look.colour ?? (look.scene ? SCENE_COLOUR[look.scene] : toneCss({ k: 2700 }));
  const url = (name: string) => `url(#${id}-${name})`;
  return html`<svg class="room" viewBox=${view} preserveAspectRatio="xMidYMid slice" aria-hidden="true" style="--c:${c};--k:${k.toFixed(3)};--a:${(k * top).toFixed(3)};--b:${(k * side).toFixed(3)};--n:${(k * low).toFixed(3)}">
    <defs>${bell(`${id}-bell`)}<linearGradient id="${id}-cone" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-opacity=".5"></stop><stop offset=".55" stop-opacity=".2"></stop><stop offset="1" stop-opacity="0"></stop></linearGradient>
      <filter id="${id}-soft" x="-40%" y="-20%" width="180%" height="140%"><feGaussianBlur stdDeviation="9"></feGaussianBlur></filter></defs>
    ${svg`
    <rect class="wall" x="-60" y="-40" width="480" height="196"></rect>
    <rect class="wash" x="-60" y="-40" width="480" height="196"></rect>
    <rect class="floor" x="-60" y="156" width="480" height="80"></rect>

    <g class="a">
      <ellipse class="light" cx="180" cy="62" rx="220" ry="160" fill=${url("bell")} opacity=".55"></ellipse>
      <path class="light" d="M160 55h40L292 176H68z" fill=${url("cone")} filter=${url("soft")}></path>
      <ellipse class="light" cx="180" cy="166" rx="150" ry="26" fill=${url("bell")} opacity=".6"></ellipse>
    </g>
    <g class="b">
      <ellipse class="light" cx="292" cy="90" rx="124" ry="112" fill=${url("bell")} opacity=".8"></ellipse>
      <ellipse class="light" cx="288" cy="164" rx="76" ry="17" fill=${url("bell")} opacity=".65"></ellipse>
    </g>
    <g class="n">
      <ellipse class="light" cx="262" cy="156" rx="96" ry="62" fill=${url("bell")}></ellipse>
      <ellipse class="light" cx="240" cy="166" rx="120" ry="18" fill=${url("bell")} opacity=".8"></ellipse>
    </g>

    <g class="things">
      <path class="frame" d="M66 44h44v34H66z"></path><path class="art" d="M70 74l12-15 8 9 7-8 9 14z"></path>
      <path class="leaf" d="M70 140q-19-6-18-30 18 6 18 30zm0-6q18-8 17-35-19 9-17 35zm0 2q-7-21-1-37 13 14 1 37z"></path>
      <path class="pot" d="M60 138h21l-3 22H63z"></path>
      <path class="sofa" d="M112 122q0-16 16-16h92q16 0 16 16v12h-124z"></path>
      <path class="seat" d="M100 133q0-10 10-10t10 10v6h108v-6q0-10 10-10t10 10v22q0 6-6 6H106q-6 0-6-6z"></path>
      <path class="line" d="M174 108v30M120 139h108"></path>
      <path class="leg" d="M108 161h6v6h-6zm126 0h6v6h-6z"></path>
      <path class="pole" d="M290.500 96h3v68h-3zM280 163h24v4h-24z"></path>
    </g>

    <path class="pole" d="M179 -40h2v75h-2z"></path>
    <path class="shade top" d="M167 34h26l13 23h-52z"></path>
    <ellipse class="bulb top" cx="180" cy="57" rx="17" ry="3.500"></ellipse>
    <ellipse class="light a" cx="180" cy="55" rx="46" ry="30" fill=${url("bell")} opacity=".85"></ellipse>
    <path class="shade side" d="M281 76h22l9 21h-40z"></path>
    <ellipse class="light b" cx="292" cy="92" rx="34" ry="28" fill=${url("bell")} opacity=".85"></ellipse>
    <path class="globe" d="M254 162a8 8 0 0 1 16 0z"></path>
    <ellipse class="light n" cx="262" cy="158" rx="20" ry="16" fill=${url("bell")}></ellipse>
    `}
  </svg>`;
}

export const pictureStyles = css`
  .room { display: block; width: 100%; height: 100%; fill: none; isolation: isolate; }
  .room * { transition: fill .55s var(--out), opacity .55s var(--out), stop-color .55s; }
  .room stop { stop-color: var(--c); }
  .room .wall { fill: #221d1a; } .room .floor { fill: color-mix(in oklab, var(--c) calc(var(--k) * 12%), #171310); }
  .room .wash { fill: var(--c); opacity: calc(var(--k) * .16); }
  .room .light { mix-blend-mode: screen; }
  .room g.a, .room .light.a { opacity: var(--a); } .room g.b, .room .light.b { opacity: var(--b); } .room g.n, .room .light.n { opacity: var(--n); }
  .room .sofa { fill: color-mix(in oklab, var(--c) calc(var(--k) * 30%), #37302b); }
  .room .seat { fill: color-mix(in oklab, var(--c) calc(var(--k) * 40%), #413934); }
  .room .line { stroke: rgba(10, 7, 5, .3); stroke-width: 2; }
  .room .leg, .room .pole { fill: color-mix(in oklab, var(--c) calc(var(--k) * 14%), #4a433e); }
  .room .frame { fill: color-mix(in oklab, var(--c) calc(var(--k) * 48%), #322c28); }
  .room .art { fill: color-mix(in oklab, var(--c) calc(var(--k) * 20%), #26211e); }
  .room .leaf { fill: color-mix(in oklab, color-mix(in oklab, #7fae7a calc(var(--k) * 75%), #34392f) 82%, var(--c)); }
  .room .pot { fill: color-mix(in oklab, var(--c) calc(var(--k) * 42%), #3d342f); }
  .room .shade.top { fill: color-mix(in oklab, var(--c) calc(var(--a) * 92%), #6c6660); }
  .room .shade.side { fill: color-mix(in oklab, var(--c) calc(var(--b) * 88%), #59534e); }
  .room .bulb.top { fill: color-mix(in oklab, #fff calc(var(--a) * 70%), #3b3734); }
  .room .globe { fill: color-mix(in oklab, var(--c) calc(var(--n) * 160%), #4f4843); }
`;

/** Somebody presses the rocker of a light switch. */
export const switchPicture = () => html`<svg class="wallswitch" viewBox="0 0 96 96" width="96" height="96" aria-hidden="true">
  ${svg`<rect class="plate" x="14" y="6" width="68" height="84" rx="14"></rect>
  <rect class="well" x="27" y="20" width="42" height="56" rx="8"></rect>
  <g class="rocker"><rect x="30" y="23" width="36" height="50" rx="6"></rect><path d="M44 34h8M44 62a4 4 0 1 0 8 0 4 4 0 1 0-8 0"></path></g>
  <circle class="ring" cx="48" cy="36" r="12"></circle><circle class="tip" cx="48" cy="36" r="9"></circle>`}
</svg>`;

export const switchStyles = css`
  .wallswitch { flex: none; fill: none; }
  .wallswitch .plate { fill: #e9e5de; } .wallswitch .well { fill: #b9b4ac; } .wallswitch .rocker rect { fill: #f7f4ee; } .wallswitch .rocker path { stroke: #8b857d; stroke-width: 2; }
  .wallswitch .rocker { transform-origin: 48px 48px; animation: rock 2.4s var(--out) infinite; }
  .wallswitch .tip { fill: rgba(255, 178, 104, .92); transform-origin: 48px 36px; animation: press 2.4s var(--out) infinite; }
  .wallswitch .ring { stroke: #ffb268; stroke-width: 2; transform-origin: 48px 36px; opacity: 0; animation: ripple 2.4s var(--out) infinite; }
  @keyframes rock { 0%, 30% { transform: none; } 42%, 78% { transform: scaleY(.93) translateY(-1.5px); } 92%, 100% { transform: none; } }
  @keyframes press { 0% { transform: translateY(16px); opacity: 0; } 25% { opacity: 1; } 40% { transform: scale(.82); } 55%, 70% { transform: none; opacity: 1; } 90%, 100% { transform: translateY(16px); opacity: 0; } }
  @keyframes ripple { 0%, 38% { transform: scale(.8); opacity: 0; } 42% { opacity: .9; } 72%, 100% { transform: scale(2); opacity: 0; } }
`;
