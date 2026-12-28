// The cover pictures themselves. The five of nature are each one world (x 0 to 900, the horizon at y 100 to 145) into which
// every device looks with a camera of its own. The others are built anew for each format. See "Cover pictures" in docs/home.md.
//
// A picture is a pile of layers. What stands still is drawn once, only the layers above that move are painted again and again:
// this is what lets an old tablet on the wall show a whole forest.
//
// Nothing from the home goes into the text of a drawing, only numbers and choices. Colours of lamps come in as variables
// (`--sky-a`, `--sky-b`, `--c0` to `--c3`, `--tint`), and which window or bulb shines is a class. Both can change without
// drawing anything again.
import type { Nature, Picture } from "../core/model";
import { BLANKET, CAMEL, CAT, CRATER, FLUKE, MOOSE, OWL, WOLF, at, hut, ice, smoke, tower, v } from "./beings";
import type { View } from "./light";
import { LEDGE, PENGUIN } from "./penguin";
import { clouds, f, grass, name, peaks, rnd, rock, row, treeDefs } from "./shapes";

export type Light = "day" | "dusk" | "dark";
export interface Scene {
  view: View;
  sky: Light;
  /** it snows right now */
  snow: boolean;
  /** it snows, or will within two days */
  cold: boolean;
  away: boolean;
  animals: boolean;
  /** no light is on in the home */
  dim: boolean;
  /** how many bulbs hang on the string */
  bulbs: number;
  /** where the sun is on its way, or the moon at night, from 0 to 1, and what is still to come: where and in which colour */
  way: { up: boolean; k: number; marks: [number, string][] };
}
export type Layer = { svg: string; moves: boolean } | "aurora" | "flow";
type Draw = (s: Scene) => Layer[];
const stands = (svg: string): Layer => ({ svg, moves: false }), moves = (svg: string): Layer => ({ svg, moves: true });

/** How high a picture is, compared with how wide. */
export const SHAPE: Record<View, number> = { tall: 1.667, phone: .66, wide: .42, tile: .66 };
/** Where each device looks: the middle, how wide, and the lower edge. */
const CAMERA: Partial<Record<Picture, Record<View, [number, number, number]>>> = {
  mountains: { tall: [548, 345, 300], phone: [552, 318, 204], wide: [498, 610, 222], tile: [548, 330, 214] },
  sea: { tall: [496, 350, 300], phone: [492, 330, 216], wide: [470, 600, 222], tile: [492, 330, 214] },
  forest: { tall: [512, 345, 304], phone: [512, 322, 220], wide: [474, 560, 226], tile: [512, 330, 222] },
  dunes: { tall: [496, 356, 304], phone: [494, 354, 222], wide: [462, 620, 230], tile: [494, 352, 218] },
  aurora: { tall: [494, 350, 296], phone: [492, 330, 214], wide: [462, 600, 216], tile: [492, 330, 212] },
};
const BOX: Record<View, [number, number]> = { tall: [480, 800], phone: [400, 264], wide: [840, 353], tile: [400, 264] };
/** What of the world is in the picture: x, y, width, height. */
export function boxOf(picture: Picture, view: View): number[] {
  const c = CAMERA[picture]?.[view];
  return c ? [c[0] - c[1] / 2, c[2] - c[1] * SHAPE[view], c[1], c[1] * SHAPE[view]] : [0, 0, ...BOX[view]];
}

// ------------------------------------------------------------------ what several pictures have in common

const SNOW = "#dfe3f4";
const bell = (id: string, color: string, k = 1) => `<radialGradient id="${id}">${[1, .82, .5, .22, .06, 0].map((o, i) => `<stop offset="${i / 5}" stop-color="${color}" stop-opacity="${f(o * k * 100) / 100}"/>`).join("")}</radialGradient>`;
const down = (id: string, y0: number, y1: number, stops: [number, string, number?][]) => `<linearGradient id="${id}" gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="${y0}" y2="${y1}">${stops.map(([o, c, a = 1]) => `<stop offset="${o}" stop-color="${c}" stop-opacity="${a}"/>`).join("")}</linearGradient>`;
/** The sky: above the light of the home, towards the horizon the colour of the time of day. */
const air = (hor: number) => { const id = name(); return `<defs>${down(id, hor - 420, hor, [[0, v("horizon"), 0], [.35, v("horizon"), .1], [.62, v("horizon"), .38], [.84, v("horizon"), .74], [1, v("horizon2"), .96]])}</defs><rect x="-100" y="${hor - 420}" width="1100" height="424" fill="url(#${id})"/>`; };
/** `cls` only in a layer that moves: its light then grows and fades a little */
const sun = (x: number, y: number, r: number, cls = "") => { const id = name(); return `<defs>${bell(id, v("sun"), .62)}</defs><circle cx="${x}" cy="${y}" r="${r * 5}" fill="url(#${id})" opacity=".75"/><circle class="${cls}" cx="${x}" cy="${y}" r="${r * 2.4}" fill="url(#${id})"/><circle cx="${x}" cy="${y}" r="${r}" fill="${v("sun")}"/>`; };
const moon = (x: number, y: number, r: number) => { const id = name(); return `<defs>${bell(id, "#8fa4ee", .5)}</defs><circle cx="${x}" cy="${y}" r="${r * 3.6}" fill="url(#${id})" opacity=".55"/><circle cx="${x}" cy="${y}" r="${r * 2}" fill="url(#${id})"/><circle cx="${x}" cy="${y}" r="${r}" fill="#c9cae8"/><g transform="translate(${x - r} ${y - r}) scale(${r / 30})">${CRATER}</g>`; };
/** Stars up to high above the words, fewer and fainter towards the top. `band`: most of them in a milky way */
const stars = (n: number, seed: number, y1: number, big = 1, band?: number[]) => { const r = rnd(seed); return `<g fill="#e8eafa">${Array.from({ length: n }, (_, i) => { let x = r() * 900, y = y1 - Math.pow(r(), .8) * 400; if (band && i % 3) { const u = r() * 700 + 120, q = (r() + r() + r() - 1.5) * 46; x = u + q * .4; y = band[0] - (u - 450) * band[1] + q; if (y > y1) y = y1 - r() * 60; } const up = Math.max(.25, Math.min(1, 1 - (y1 - y) / 460)); return `<circle ${i % 5 ? "" : `class="tw" style="--i:${i}"`} cx="${f(x)}" cy="${f(y)}" r="${f((.35 + Math.pow(r(), 3) * 1.1) * big)}" opacity="${f((.35 + r() * .65) * up)}"/>`; }).join("")}</g>`; };
const fog = (x: number, y: number, rx: number, ry: number, k: number, cls = "") => { const id = name(); return `<defs>${bell(id, v("fog"), k)}</defs><ellipse class="${cls}" cx="${x}" cy="${y}" rx="${rx}" ry="${ry}" fill="url(#${id})"/>`; };
/** Light on the water: many flat lenses that light up one after the other. */
const glints = (seed: number, n: number, xc: number, spread: number, y0: number, y1: number, color: string, op: number) => { const r = rnd(seed), g = ["", "", "", "", "", ""]; for (let i = 0; i < n; i++) { const t = Math.pow(r(), .85), y = y0 + t * (y1 - y0), w = (2.2 + t * 11) * (.4 + r()), x = xc + (r() + r() - 1) * (spread * (.35 + t)), h = .35 + t * .8; g[i % 6] += `M${f(x - w)} ${f(y)}Q${f(x)} ${f(y - h)} ${f(x + w)} ${f(y)}Q${f(x)} ${f(y + h)} ${f(x - w)} ${f(y)}Z`; } return g.map((d, i) => `<path class="gl" style="--i:${i}" fill="${color}" opacity="${op}" d="${d}"/>`).join(""); };
const wave = (y: number, a: number, len: number, fill: string, cls: string, rim = 0) => { let d = `M-${len * 2} ${y}`; for (let x = -len * 2; x < 900 + len * 2; x += len) d += `q${len / 4} ${-a} ${len / 2} 0t${len / 2} 0`; return `<g class="wv ${cls}" style="--len:${len}px"><path fill="${fill}" d="${d}V420H-${len * 2}Z"/>${rim ? `<path fill="none" stroke="${v("lit")}" stroke-opacity="${rim}" stroke-width=".8" d="${d}"/>` : ""}</g>`; };
/** Towards the bottom everything sinks softly into the colour of the page. */
const sink = (y0: number, y1: number, k = .9) => { const id = name(); return `<defs>${down(id, y0, y1, [[0, v("front"), 0], [1, v("front"), k]])}</defs><rect x="-100" y="${y0}" width="1100" height="${y1 - y0 + 60}" fill="url(#${id})"/>`; };
const floor = (y: number) => `<rect x="-100" y="${y}" width="1100" height="400" fill="${v("front")}"/>`;
const penguin = (x: number, y: number, k: number, under: string) => `<g class="pg" transform="translate(${x} ${y}) scale(${k})">${under}${PENGUIN}</g>`;
/** A small hill of snow on which it can stand anywhere. */
const mound = `<path fill="${v("near")}" d="M-96 40C-70 14-54 2-34-1 -12-4 14-4 36-1 56 2 74 14 98 40Z"/><path class="snowy" d="M-72 17C-60 4-46-1-34-3-12-6 14-6 36-3 50-1 62 5 74 17 68 14 63 15 58 20 52 13 46 11 40 14 34 18 30 11 22 11 14 11 13 21 5 20-2 19-2 11-10 11-18 11-19 18-27 17-34 16-35 10-43 12-50 14-53 21-59 19-64 17-66 13-72 17Z"/>`;

// ------------------------------------------------------------------ nature

const RIDGE = `<path fill="${v("far")}" d="M0 70 40 68 60 74 78 62 84 58 96 46 112 58 128 70 142 78 158 62 171 51 181 46 194 32 212 45 228 58 250 74 262 64 269 60 278 50 293 61 308 71 322 76 340 64 373 54 410 74 480 45V180H0Z"/>
  <path fill="${v("far2")}" opacity=".7" d="M96 46 100 57 98 69 105 84 104 95 30 95 60 74 78 62 84 58Z M194 32 199 45 196 58 204 74 202 95 121 95 142 78 158 62 171 51 181 46Z M278 50 282 61 280 72 286 95 225 95 250 74 262 64 269 60Z"/>
  <path class="lit" opacity=".5" d="M96 46 100 57 104 56.5 115 69 110.5 61.5 131 76 128 70 112 58Z M96 46 84 58 78 62 72 66 85 60.5 92 58Z M194 32 199 45 203.5 44.5 216 59 211 50 231 66 228 58 212 45Z M194 32 181 46 171 51 162 58.5 182 49.5 189 47Z M278 50 282 61 285.5 60.5 296 72 291.5 65 311 77 308 71 293 61Z M278 50 269 60 262 64 255 70 270 62.5 275 62Z"/>
  <path fill="${v("mid")}" d="M0 60 14 58 25 50 34 46 44 34 62 48 80 62 104 77 138 91 172 80 190 83 214 76 245 92 276 88 292 74 300 69 309 58 324 69 334 75 342 70 367 40 380 44 404 24 424 5 438 26 447 29 461 46 480 34V180H0Z"/>
  <path fill="${v("mid2")}" opacity=".62" d="M44 34 49.5 49 46 63 54 80 50 95 0 95 0 60 14 58 25 50 34 46Z M309 58 313 69 311 81 317 96 315 118 242 118 276 88 292 74 300 69Z"/>
  <path class="lit" opacity=".6" d="M44 34 49.5 49 54 48.5 68 65 62.5 54 84 71 80 62 62 48Z M44 34 34 46 25 50 17 56 34.5 49.5 40 49Z M309 58 313 69 316.5 68.5 326 80 322.5 73.5 338 84 334 75 324 69Z M309 58 300 69 292 74 286 79.3 301 71.5 306 70.5Z M424 5 414 31 405 30 380 57 390 39 358 67 380 44 404 24Z M367 40 359 57 356 57.5 342 70Z M424 5 438 26 447 29 457 42 437 31 432 32Z"/>
  <path fill="${v("mid2")}" d="M424 5 432 32 437 31 457 42 461 46 480 34V110L261 125 326 99 366 76 394 66 415 39Z"/>
  <path fill="${v("near")}" d="M0 61 39 80 66 77 94 93 154 107 211 103 259 118 308 105 373 90 413 74 433 75 480 51V180H0Z"/><path fill="${v("low")}" d="M0 102 56 94 99 105 145 123 216 134 305 120 344 109 378 107 480 75V180H0Z"/><path fill="${v("front")}" d="M0 81 73 112 118 118 195 144 255 151 316 144 379 128 412 125 480 101V190H0Z"/>`;
/** Wide and free. */
const mountains: Draw = (s) => {
  const dark = s.sky === "dark", who = s.cold ? "penguin" : dark ? "wolf" : "";
  return [
    moves(`${air(150)}${dark ? stars(170, 11, 96) : ""}${dark ? moon(575, 47, 35) : s.sky === "dusk" ? sun(573, 86, 25, "breath") : sun(566, 30, 19, "breath")}${dark ? clouds(5, [[470, 74, 130, 6], [640, 40, 120, 6], [330, 60, 130, 6]]) : clouds(5, [[400, 34, 120, 9], [610, 62, 130, 8], [250, 58, 130, 9]])}`),
    stands(`<g transform="translate(210 56)">${RIDGE}</g><g transform="translate(211 56) scale(-1 1)">${RIDGE}</g><g transform="translate(1169 56) scale(-1 1)">${RIDGE}</g>`),
    moves(`${fog(470, 150, 210, 15, .4, "drift")}${fog(610, 166, 230, 15, .36, "drift back")}${sink(164, 212, .8)}${floor(238)}
      ${!s.animals ? "" : who === "wolf" ? at(551, 50, .76, WOLF, "wolf") : who === "penguin" ? penguin(580, 96, .72, `<g transform="translate(-75 -80)">${LEDGE}</g>`) : ""}${s.away ? `${smoke(481, 130, .7)}${hut(430, 124, .95)}` : ""}`),
  ];
};

const EDGE = [[0, 33], [6, 36], [14, 40], [23, 45], [31, 44], [40, 50], [50, 55], [58, 54], [68, 62], [80, 66], [92, 74], [118, 82]], edge = (y: number) => { let i = 1; while (i < EDGE.length - 1 && EDGE[i][0] < y) i++; const [a, b] = [EDGE[i - 1], EDGE[i]]; return a[1] + (b[1] - a[1]) * Math.max(0, Math.min(1, (y - a[0]) / (b[0] - a[0]))); }, brow = (x: number) => x > 20 ? (x - 20) * .3 : x < -60 ? 2 + 3 * Math.sin(x / 60) - (x + 60) * .012 : 0;
const cliff = () => { let t = "", l = ""; for (let x = -560; x <= 34; x += 12) { t += `${f(x)} ${f(brow(x))} `; l = `${f(x)} ${f(brow(x) + 2.6 + 1.7 * Math.sin(x / 7) + 1.2 * Math.sin(x / 17))} ` + l; }
  const side = EDGE.map(([y, x]) => `${x} ${y}`).join(" ");
  return `<path fill="${v("mid")}" d="M${t}${side} -560 118Z"/>${rock(19, -290, edge, brow, 118, 19, 8)}<path class="lit" opacity=".55" d="M${t}${l}Z"/><path fill="${v("mid2")}" d="${grass(9, [[-52, 1, 6, 9, 16], [-96, 3, 7, 12, 22], [25, 2, 4, 7, 10], [-150, 4, 6, 12, 30]])}"/>
  <path fill="${v("mid2")}" d="M70 118 77 101 86 95 97 99 104 118ZM106 118 111 108 119 105 127 118Z"/><path class="lit" opacity=".22" d="M86 95 97 99 104 118H94L89 104ZM119 105 127 118H121Z"/>`; };
/** The lighthouse keeps watch: safe. When it snows, icebergs and floes drift by. */
const sea: Draw = (s) => {
  const dark = s.sky === "dark", g = name(), wide = s.view === "wide", X = wide ? 330 : 418, k = s.view === "tall" ? 1.18 : 1.05, mx = wide ? 590 : 578, ty = 98, on = s.sky !== "day", [mid, width] = CAMERA.sea![s.view];
  return [
    moves(`${air(128)}${dark ? stars(190, 23, 118) : clouds(12, [[470, 60, 150, 11], [560, 88, 170, 8], [250, 74, 150, 10], [640, 40, 120, 8]])}${dark ? moon(mx, 58, 27) : s.sky === "dusk" ? sun(mx - 14, 121, 27) : sun(mx - 10, 46, 17)}`),
    stands(`<path fill="${v("far")}" opacity=".8" d="M618 129C650 119 676 123 704 114 742 102 772 109 812 100 850 94 880 97 910 95V131H618Z"/><path class="lit" opacity=".14" d="M704 114C742 102 772 109 812 100 790 110 760 112 740 122 728 117 714 115 704 114Z"/>
      <defs>${down(g, 127, 226, [[0, v("far")], [.12, v("far")], [.5, v("near")], [1, v("low")]])}${bell(g + "h", v("horizon2"), .9)}</defs><rect x="-100" y="127" width="1100" height="200" fill="url(#${g})"/><ellipse cx="${mx}" cy="128" rx="210" ry="15" fill="url(#${g}h)" opacity=".55"/>`),
    moves(`${glints(61, 130, mx, 40, 129.5, 208, dark ? "#cfd2f2" : v("sun"), .7)}${glints(77, 60, 470, 420, 134, 214, v("lit"), .16)}
      ${dark || s.away || s.cold ? "" : `<g class="boat"><path fill="${v("sun")}" opacity=".25" d="M-10 5 0 26 9 5Z"/><path fill="#1a151a" d="M-17-1C-6 1 8 1 18-2 15 4 11 7 7 7H-9C-13 6-16 3-17-1Z"/><path stroke="#1a151a" stroke-width="1" d="M0-1V-41"/><path fill="${v("sun")}" d="M-1.5-39C-4-26-9-13-15-4-10-5-5-5-1.5-4Z"/><path fill="${v("sun")}" opacity=".66" d="M1.5-36C8-27 12-15 13-4 9-5 5-5 1.5-4Z"/></g>`}
      ${dark || !s.animals ? "" : `<g class="gulls" fill="none" stroke="#1d1820" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round"><path d="M500 40q5-5 8 0 3-5 9-1M524 54q4-4 6.5 0 2.5-4 7-1M484 62q3.5-3.5 5.5 0 2.5-3.5 6-1"/></g>`}
      ${s.cold ? ice(mid + width / 2 + 62, X + 2) : ""}${wave(188, 2.5, 84, v("low"), "w1", .16)}
      ${dark && s.animals ? `<g class="whale" style="--x:${mx - 22}px"><clipPath id="${g}w"><rect x="-70" y="-80" width="140" height="81"/></clipPath><g clip-path="url(#${g}w)"><g transform="scale(1.15)"><g class="whale-t">${FLUKE}</g></g></g><g class="whale-r" fill="none" stroke="#c5c6e4" stroke-opacity=".5"><ellipse rx="17" ry="2.6"/><ellipse rx="29" ry="4.4" stroke-opacity=".28"/></g></g>` : ""}`),
    stands(`${s.away ? hut(X - 92, 51, .82, false) : ""}${at(X, ty, k * .92, cliff())}${at(X, ty, k, tower(on))}`),
    moves(`${s.away ? smoke(X - 53, 57, .6) : ""}<g class="foam" fill="${v("lit")}" opacity=".4" transform="translate(${X} ${ty + 97 * k})"><path d="M-40 0Q-20-4 0-1T34-2 66 0 104-2 130 1Q100 3 70 2T20 3-40 0Z"/></g>
      ${dark ? `<defs><linearGradient id="${g}b"><stop offset="0" stop-color="#ffe2ad" stop-opacity=".78"/><stop offset=".5" stop-color="#ffe2ad" stop-opacity=".22"/><stop offset="1" stop-color="#ffe2ad" stop-opacity="0"/></linearGradient><linearGradient id="${g}c" x1="1" x2="0"><stop offset="0" stop-color="#ffe2ad" stop-opacity=".78"/><stop offset=".5" stop-color="#ffe2ad" stop-opacity=".22"/><stop offset="1" stop-color="#ffe2ad" stop-opacity="0"/></linearGradient>${bell(g + "l", "#ffe2ad", .8)}</defs><g transform="translate(${X} ${ty - 63.5 * k})"><g class="beam"><path fill="url(#${g}b)" d="M0-2.5 300-40V40L0 2.5Z"/><path fill="url(#${g}c)" opacity=".5" d="M0-2.5-300-40V40L0 2.5Z"/></g><circle r="26" fill="url(#${g}l)"/></g>` : ""}
      ${wave(205, 3.5, 120, v("low"), "w2", .14)}${sink(186, 218, .8)}${wave(219, 4, 150, v("front"), "w3")}${floor(228)}`),
  ];
};

/** The hut in the forest: cosy, and a little like a fairy tale. */
const forest: Draw = (s) => {
  const dark = s.sky === "dark", wide = s.view === "wide", r = rnd(77), n = name(), sn = s.snow ? .8 : 0, X = wide ? 420 : 410, who = !s.animals ? "" : s.cold ? "penguin" : dark ? "owl" : "";
  const gap = (x: number, c: number, w: number, soft: number) => Math.min(1, Math.max(0, (Math.abs(x - c) - w) / soft));
  const sy = s.sky === "dusk" ? 70 : 38, rays = !dark && !s.snow ? `<defs>${down(n + "r", sy, 204, [[0, v("sun"), 0], [.2, v("sun"), .3], [1, v("sun"), 0]])}</defs><g class="rays" fill="url(#${n}r)">${[[360, 404], [436, 486], [520, 560], [592, 644]].map(([b, c], i) => `<path style="--i:${i}" d="M566 ${sy}L${c} 204H${b}Z"/><path style="--i:${i}" opacity=".5" d="M566 ${sy}L${c + 14} 204H${b - 14}Z"/>`).join("")}</g>` : "";
  const flies = dark && s.animals && !s.cold ? `<defs>${bell(n + "f", "#ffdf8a", .9)}</defs>${Array.from({ length: 20 }, (_, i) => `<g class="fly" style="--i:${i};--dx:${f((r() - .5) * 46)}px;--dy:${f((r() - .7) * 30)}px"><g transform="translate(${f(350 + r() * 290)} ${f(120 + r() * 84)})"><circle r="5" fill="url(#${n}f)"/><circle r="1.1" fill="#fff0bd"/></g></g>`).join("")}` : "";
  const owl = who === "owl";
  return [
    moves(`${air(142)}${dark ? stars(150, 31, 96) : ""}${dark ? moon(583, 62, 38) : s.sky === "dusk" ? sun(566, 70, 22) : sun(566, 38, 17)}`),
    stands(`${treeDefs()}${row({ seed: 41, step: 9, at: (x) => 126 + Math.sin(x / 82) * 9, tall: (x) => 34 + Math.sin(x / 47) * 9, kinds: "stu", top: v("t1"), foot: v("fog"), mist: .75, snow: sn * .5 })}${fog(480, 138, 380, 20, .6)}
    ${row({ seed: 52, step: 15, at: (x) => 150 + Math.sin(x / 110 + 1) * 6, tall: (x) => 46 + 40 * gap(x, 560, 40, 150), kinds: "stuabfg", top: v("t2"), foot: v("fog"), mist: .62, snow: sn * .7, hi: .14 })}${fog(600, 158, 280, 18, .5, "drift")}
    ${row({ seed: 65, step: 17, at: (x) => 174 + Math.sin(x / 130 + 2) * 4, tall: (x) => 118 * gap(x, 506, 62, 80), kinds: "abcdfe", top: v("t3"), foot: v("fog"), mist: .34, snow: sn, hi: .2 })}`),
    moves(rays),
    stands(`<defs>${bell(n + "w", "#ffb765", .55)}${down(n + "g", 172, 236, [[0, v("near")], [1, v("front")]])}</defs><path fill="url(#${n}g)" d="M-50 186C90 176 230 190 340 188 420 180 520 184 610 190 720 196 810 182 950 186V330H-50Z"/>${s.snow ? `<path class="snowy" opacity=".5" d="M-50 186C90 176 230 190 340 188 420 180 520 184 610 190 720 196 810 182 950 186V194C810 190 720 206 610 200 520 192 420 190 340 198 230 200 90 186-50 196Z"/>` : ""}
      <g class="warm"><ellipse cx="${X + 42}" cy="194" rx="98" ry="27" fill="url(#${n}w)"/><circle cx="${X + 42}" cy="166" r="66" fill="url(#${n}w)" opacity=".6"/></g>${hut(X, 122, 1.22)}
      <path fill="${v("front")}" d="${grass(17, [[X - 22, 194, 9, 12, 26], [X + 100, 197, 10, 14, 30], [540, 200, 9, 16, 60], [620, 202, 12, 16, 50], [360, 200, 11, 14, 40]])}"/>`),
    moves(`${smoke(X + 60, 130, 1)}${flies}${who === "penguin" ? penguin(566, 196, .7, mound) : ""}
      ${owl ? `<defs>${down(n + "t", -150, 20, [[0, "#141216", 0], [1, "#141216"]])}</defs><path fill="url(#${n}t)" d="M656-420C668-200 664-60 662 20 660 70 664 110 659 150 655 190 644 214 622 228H752C730 214 718 190 714 150 710 100 716 60 713 20 716-60 712-200 720-420Z"/><g fill="#141216"><path d="M680 124C646 111 628 114.5 606 113.5 590 113 572 109 549 99L548.5 96.5C566 101.5 582 104.5 600 105.5 630 106 652 103 680 104Z"/><path d="M574 104C566 108 558 110 549 109.5L548.5 108C556 107.5 562 105.5 569 101.5ZM604 107C602 100 598 95 592 92L593 90.5C600 93 605 99 608 106ZM628 107C634 114 636 121 635 128L633.5 128C633 121 630 116 624 111ZM680 70C654 50 640 44 620 42L620.5 40C642 40 660 44 680 54ZM641 46C637 40 632 37 626 36L626.5 34.5C634 35 641 39 646 46Z"/></g><path fill="none" stroke="${v("lit")}" stroke-opacity=".1" stroke-width="1.1" stroke-linecap="round" d="M668 0C673 40 669 70 668 94M675 20C678 60 675 130 672 190M668 140C667 160 664 180 659 196M650 104.5C634 106 618 106.5 608 106"/>${at(583, 104, 1.22, OWL)}` : ""}`),
    stands(`${row({ seed: 1201, step: 26, at: () => 222, tall: (x) => 178 * gap(x, wide ? 474 : 508, wide ? 190 : 126, 22) * (owl && x > 560 && x < 735 ? 0 : 1), kinds: "abcd", top: "#151517", foot: v("front"), mist: .3, ground: false, snow: sn * .55 })}${sink(190, 222, .7)}${floor(222)}<path fill="${v("front")}" d="${grass(5, [[350, 224, 15, 26, 90], [470, 224, 12, 22, 100], [600, 224, 15, 26, 100], [240, 224, 16, 24, 120], [720, 224, 16, 24, 120]])}"/>`),
  ];
};

/** Silence, and wanderlust. When it snows, the crests turn white and the caravan passes with blankets over the humps. */
const dunes: Draw = (s) => {
  const dark = s.sky === "dark", wide = s.view === "wide", m = name(), X = wide ? 330 : 424, Y = (x: number) => 112 - 9 * Math.cos((x - X) / 78) + 5 * Math.sin(x / 60);
  let far = "M-60 340"; for (let x = -60; x <= 960; x += 12) far += `L${x} ${f(Y(x))}`; let back = "M-60 340"; for (let x = -60; x <= 960; x += 15) back += `L${x} ${f(108 + 10 * Math.sin(x / 95 + 2) + 4 * Math.sin(x / 37))}`;
  const lit = "M556 82C598 92 654 128 712 146 790 166 860 158 960 168V260H500C574 206 532 168 555 142 572 120 552 104 556 82Z";
  const ripples = Array.from({ length: 22 }, (_, i) => { const u = i / 21, y = 104 + u * 112; return `M${f(552 + 14 * Math.sin(u * 9))} ${f(y)}C${f(600 + u * 20)} ${f(y - 6 - u * 5)} ${f(650 + u * 20)} ${f(y + 20 + u * 6)} ${f(724)} ${f(y + 32)}S840 ${f(y + 30)} 960 ${f(y + 44)}`; }).join("");
  const crescent = `<defs>${bell(m + "h", "#8fa4ee", .5)}<mask id="${m}"><rect x="400" y="-100" width="400" height="300" fill="#fff"/><circle cx="592" cy="19" r="26" fill="#000"/></mask></defs><circle cx="576" cy="30" r="96" fill="url(#${m}h)" opacity=".6"/><circle cx="576" cy="30" r="30" fill="#dcdcf1" mask="url(#${m})"/>`;
  const caravan = s.animals && (dark || s.cold) ? `<g class="caravan">${[-52, -4, 40].map((d, i) => { const x = X + d, k = [.66, .6, .63][i]; return `<g transform="translate(${f(x - 20)} ${f(Y(x) + 1)}) scale(${k})" style="--i:${i}">${CAMEL}${s.cold ? BLANKET : ""}</g>`; }).join("")}</g>` : "";
  return [
    moves(`${air(132)}${dark ? `<g transform="rotate(-24 450 20)">${fog(440, 10, 430, 46, .3)}${fog(400, 6, 260, 20, .3)}</g>${stars(430, 91, 122, 1, [16, .45])}<path class="shoot" stroke="#f3f4ff" stroke-width="1.3" stroke-linecap="round" d="M470-14l-50 21"/>${crescent}` : `${clouds(31, [[400, 40, 190, 4], [600, 58, 170, 4], [220, 64, 180, 4]])}${s.sky === "dusk" ? sun(560, 84, 34, "breath") : sun(556, 28, 19, "breath")}`}`),
    stands(`<defs>${down(m + "a", 96, 170, [[0, v("far")], [1, v("fog")]])}${down(m + "b", 96, 200, [[0, v("far3")], [1, v("far2")]])}</defs>
      <path fill="url(#${m}a)" opacity=".7" d="${back}L960 340Z"/>${fog(480, 126, 460, 14, .5)}<path fill="url(#${m}b)" d="${far}L960 340Z"/>${s.snow ? `<defs>${down(m + "e", 98, 122, [[0, SNOW, .85], [1, SNOW, 0]])}</defs><path fill="url(#${m}e)" d="${far}L960 340Z"/>` : ""}`),
    moves(caravan),
    stands(`<defs>${down(m + "c", 82, 220, [[0, v("mid3")], [.5, v("mid")], [1, v("near")]])}${down(m + "d", 82, 220, [[0, v("mid2")], [1, v("near2")]])}<clipPath id="${m}k"><path d="${lit}"/></clipPath>${down(m + "f", 82, 168, [[0, SNOW, .92], [.4, SNOW, .6], [1, SNOW, 0]])}</defs>
      <path fill="url(#${m}d)" d="M236 232C330 196 430 156 492 122 522 105 540 90 556 82 552 104 572 120 555 142 532 168 574 206 520 240Z"/><path fill="url(#${m}c)" d="${lit}"/><g clip-path="url(#${m}k)">${s.snow ? `<rect x="480" y="80" width="480" height="100" fill="url(#${m}f)"/>` : ""}<path fill="none" stroke="${v("mid2")}" stroke-width=".9" stroke-opacity=".34" d="${ripples}"/></g>
    <path class="lit" opacity=".75" d="M492 122C522 105 540 90 556 82 598 92 654 128 712 146 654 131 598 96 557 85 541 93 523 107 492 122Z"/>
      ${s.snow ? `<path fill="none" stroke="${SNOW}" stroke-width="1.5" stroke-opacity=".34" transform="translate(0 2.6)" clip-path="url(#${m}k)" d="${ripples}"/>` : ""}
      ${s.away ? `<g transform="translate(${wide ? 392 : 384} 164) scale(1.08)"><path fill="#0f0d13" opacity=".3" d="M-12 41Q34 34 100 40 60 48-12 41Z"/><path fill="#5a4048" d="M0 40V12H20V0Q31-13 42 0V12H66V40Z"/><path fill="#3a2a37" d="M34-6Q40-4 42 0V12H66V40H48V12H34Z"/><path class="lit" opacity=".45" d="M20 0Q31-13 42 0 31-9 20 0ZM-1 11H21V13.5H-1ZM42 11H67V13.5H42Z"/><path class="pane" data-w="0" d="M26 21Q31 14 36 21V30H26Z"/><path class="pane" data-w="1" d="M6 21Q9 17 12 21V28H6Z"/><path class="pane" data-w="2" d="M52 21Q55.5 17 59 21V28H52Z"/><path class="pane" data-w="3" d="M28 2Q31-2 34 2V8H28Z"/><path fill="#2b2029" d="M15 29Q18.5 23 22 29V40H15Z"/><path fill="#1a1c1c" d="M80 41C81 32 80.5 24 82.5 14L84.5 14C83.5 24 84.5 32 85 41Z"/><path fill="#1d2a25" d="M83 14C76 6 68 7 62 14 69 11 76 12 83 16ZM83 14C79 4 72 0 65 2 73 4 79 9 83 15ZM83 14C82 3 86-4 92-5 88 1 86 8 84 15ZM84 14C90 5 98 5 103 11 96 9 90 11 84 16ZM84 14C91 11 98 14 101 21 95 17 90 16 84 16ZM83 14C76 14 71 18 69 25 74 20 78 17 83 16Z"/></g>` : ""}`),
    moves(`<defs><linearGradient id="${m}w"><stop offset="0" stop-color="${v("lit")}" stop-opacity=".6"/><stop offset="1" stop-color="${v("lit")}" stop-opacity="0"/></linearGradient></defs>${[0, 1, 2].map((i) => `<path class="wisp" style="--i:${i}" fill="url(#${m}w)" d="M556 82C584 72 616 76 660 66 628 84 592 84 562 85Z"/>`).join("")}<g clip-path="url(#${m}k)" fill="none" stroke="${v("lit")}" stroke-width="1.1" stroke-linecap="round">${ripples.split("M").slice(1).filter((_, i) => i % 2).map((d, i) => `<path class="sand" style="--i:${i}" d="M${d}"/>`).join("")}</g>${fog(430, 128, 240, 12, .7, "drift")}${fog(560, 196, 260, 12, .4, "drift back")}`),
    stands(`<path fill="url(#${m}d)" d="M-60 172C90 146 190 156 268 176 326 190 366 200 402 188 394 200 418 208 398 222 380 236 400 244 380 260H-60Z"/><path fill="${v("near")}" d="M402 188C462 198 512 214 590 216 700 218 790 200 960 206V280H376C402 246 380 236 398 222 418 208 394 200 402 188Z"/><path class="lit" opacity=".34" d="M268 176C326 190 366 200 402 188 462 198 512 214 590 216 520 216 460 206 404 191 366 203 326 194 268 176Z"/>${sink(176, 226, .82)}<path fill="${v("front")}" d="M-60 222C140 206 280 226 420 228 580 230 720 214 960 224V400H-60ZM${grass(23, [[372, 229, 15, 13, 14], [604, 228, 17, 15, 16], [622, 229, 10, 9, 14], [270, 226, 15, 13, 16], [740, 224, 15, 13, 16]]).slice(1)}"/>`),
  ];
};

/** Wonder. */
const aurora: Draw = (s) => {
  const dark = s.sky === "dark", g = name(), sn = s.snow ? .7 : 0, hx = s.view === "wide" ? 330 : 390, who = !s.animals ? "" : s.cold ? "penguin" : dark ? "moose" : "";
  const hills = peaks(33, [[140, 74, 250], [300, 60, 230], [760, 58, 260], [880, 78, 220], [430, 84, 190], [640, 74, 210], [536, 98, 170]], 146, v("far"), v("far2"), dark ? 480 : 566, dark ? .34 : .5) + fog(470, 146, 480, 14, .45);
  const shore = row({ seed: 29, step: 6, at: (x) => 143 + Math.sin(x / 60) * .8, tall: (x) => 17 + 12 * Math.abs(Math.sin(x / 71)) + (x < 380 || x > 640 ? 13 : 0), kinds: "abcdfgu", top: v("mid"), foot: v("mid2"), mist: .5, snow: sn, hi: dark ? .1 : .16 }) + (s.away ? hut(hx, 98, .86, false) : "");
  return [
    moves(`${air(146)}${dark ? stars(260, 47, 110) : `${clouds(8, [[430, 44, 150, 11], [580, 66, 150, 8], [230, 56, 150, 10]])}${s.sky === "dusk" ? sun(560, 88, 24, "breath") : sun(556, 34, 17, "breath")}`}<rect x="-100" y="144" width="1100" height="200" fill="${v("low")}"/>`),
    ...(dark ? (["aurora"] as const) : []),
    stands(`${treeDefs()}<defs>${down(g, 144, 232, [[0, v("low"), .1], [.5, v("low"), .32], [1, v("front"), 1]])}<clipPath id="${g}t"><rect x="-100" y="-500" width="1100" height="645"/></clipPath><clipPath id="${g}b"><rect x="-100" y="144" width="1100" height="200"/></clipPath></defs>
    <g clip-path="url(#${g}t)"><g id="${g}m">${hills}${shore}</g></g><g clip-path="url(#${g}b)"><g transform="translate(0 288) scale(1 -1)" opacity=".55">${dark ? "" : s.sky === "dusk" ? sun(560, 88, 24) : sun(556, 34, 17)}<use href="#${g}m"/></g></g><rect x="-100" y="144" width="1100" height="200" fill="url(#${g})"/>`),
    moves(`${s.away ? smoke(hx + 43, 104, .62) : ""}${glints(71, 90, 480, 460, 147, 214, dark ? "#9fe8cf" : v("sun"), dark ? .2 : .34)}${fog(400, 146, 300, 8, .5, "drift")}${fog(590, 149, 280, 8, .45, "drift back")}`),
    stands(`<path fill="${v("near")}" d="M960 170C840 160 760 172 690 174 620 176 566 182 520 192 580 198 680 210 960 216Z"/><path class="lit" opacity=".3" d="M960 170C840 160 760 172 690 174 620 176 566 182 520 192 580 184 640 181 692 179 760 176 840 167 960 176Z"/><path fill="${v("mid2")}" d="${grass(41, [[560, 186, 6, 10, 24], [650, 180, 7, 12, 30], [690, 180, 8, 12, 30]])}"/>`),
    moves(`${who === "moose" ? `<path fill="#0c1016" opacity=".35" d="M546 191Q584 185 622 190 584 196 546 191Z"/>${at(548, 191, 1.08, MOOSE)}` : ""}${who === "penguin" ? penguin(584, 188, .68, mound) : ""}`),
    stands(`${sink(184, 214, .7)}<path fill="${v("front")}" d="M-60 206C110 196 240 212 360 216 520 222 700 204 960 210V420H-60Z"/><path fill="${v("front")}" d="${grass(63, [[352, 218, 30, 14, 26], [372, 218, 17, 12, 26], [634, 214, 26, 12, 22], [250, 212, 26, 14, 30], [740, 210, 26, 14, 30]])}"/><g fill="${v("front")}"><path d="M346 184h3l.4 12h-3.6zM357 176h3.2l.3 13h-3.7zM366 188h2.8l.4 10h-3.3zM630 184h3l.4 12h-3.6zM641 191h2.8l.4 10h-3.3zM347 194h1.2l1 24h-1.5zM358 188h1.2l-2 30h-1.5zM367 197h1l-2 22h-1.3zM631 195h1.2l1.5 22h-1.5zM642 200h1l-1.5 18h-1.3z"/></g>`),
  ];
};

// ------------------------------------------------------------------ the others, built for each format

/** Coming home: a warm corridor, and at its end a door stands open. In the evening without any light only the last glow of the
 *  sky falls in. */
const door: Draw = (s) => {
  const { view, sky } = s, [W, H] = BOX[view], late = s.dim && sky === "dusk", dark = sky === "dark", id = name();
  const [cx, by, w0, h0] = ({ tall: [250, 634, 74, 116], phone: [212, 194, 52, 80], wide: [420, 262, 74, 112], tile: [200, 204, 54, 82] } as Record<View, number[]>)[view];
  const n = 9, q = view === "wide" ? 1.42 : 1.36, qh = { tall: 1.36, phone: 1.25, wide: 1.27, tile: 1.25 }[view], rings: string[] = [], gloom = late ? 46 : 0;
  const arch = (w: number, h: number, y: number) => { const a = w / 2, r = Math.min(a, h * .5); return `M${f(cx - a)} ${f(y)}V${f(y - h + r)}A${f(a)} ${f(r)} 0 0 1 ${f(cx + a)} ${f(y - h + r)}V${f(y)}Z`; };
  for (let i = n; i >= 1; i--) {
    const k = Math.pow(q, i), w = w0 * k, h = h0 * Math.pow(qh, i) * (1 - i * .012), y = by + (k - 1) * 15, near = i / n, far = near > .42;
    const wall = `color-mix(in oklab, color-mix(in oklab, color-mix(in oklab, ${v("sky-a")} ${Math.round(100 - near * 46)}%, ${v("sky-b")}), ${far ? "#1b1a18" : late ? "#e59a63" : "#ffdfb4"} ${Math.round(far ? Math.pow((near - .42) / .58, .8) * 84 : (.42 - near) * (late ? 60 : 110))}%), #16141a ${gloom}%)`;
    rings.push(`<linearGradient id="${id}${i}" x1="0" x2="1" y1="0" y2="0"><stop offset="0" stop-color="#000" stop-opacity=".3"/><stop offset=".5" stop-color="#000" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".14"/></linearGradient><g class="ar" style="--i:${i}"><path fill="${wall}" d="${arch(w, h, y)}"/><path fill="url(#${id}${i})" d="${arch(w, h, y)}"/><path fill="none" stroke="#ffe9cc" stroke-opacity="${f((1 - near) * (late ? 16 : 34)) / 100}" stroke-width="${f(.5 + (1 - near))}" d="${arch(w, h, y).replace("Z", "")}"/></g>`);
  }
  const r = rnd(12), hills = `<path fill="${dark ? "#46548c" : "#3a2a3c"}" d="M${cx - w0} ${by}V${f(by - h0 * .2)}Q${cx - w0 * .2} ${f(by - h0 * .32)} ${cx + w0 * .1} ${f(by - h0 * .17)}T${cx + w0} ${f(by - h0 * .2)}V${by}Z"/>`;
  const outside = dark ? `<path fill="url(#${id}n)" d="${arch(w0, h0, by)}"/><g clip-path="url(#${id}c)">${Array.from({ length: 16 }, (_, i) => `<circle ${i % 3 ? "" : `class="tw" style="--i:${i}"`} cx="${f(cx + (r() - .5) * w0)}" cy="${f(by - 10 - r() * h0 * .9)}" r="${f(.4 + r() * .6)}" fill="#eef0ff"/>`).join("")}<circle cx="${cx + w0 * .14}" cy="${f(by - h0 * .66)}" r="${f(w0 * .15)}" fill="#dfe0f5"/>${hills}</g>`
    : `<path fill="url(#${id}d)" d="${arch(w0, h0, by)}"/>${late ? `<g clip-path="url(#${id}c)">${hills}</g>` : ""}`;
  const day = sky === "day", [up, low] = late ? ["#54426a", "#e08a55"] : day ? ["#fff8ea", "#ffe9c6"] : ["#ffe2b0", "#ffb566"], beam = dark ? "#aab4f0" : late ? "#d98a5c" : "#ffe3b8", deep = H + 40, wide = w0 * (view === "wide" ? 3.4 : 2.6);
  return [moves(`<defs><linearGradient id="${id}n" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#1c2347"/><stop offset="1" stop-color="#4a5590"/></linearGradient><linearGradient id="${id}d" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${up}"/><stop offset="${late ? .82 : 1}" stop-color="${low}"/></linearGradient>${bell(id + "g", dark ? "#9aa6ea" : late ? "#c97a55" : day ? "#fff0d2" : "#ffc079", dark ? .42 : late ? .34 : .8)}<linearGradient id="${id}f" gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="${by}" y2="${f(by + (H - by) * .92)}"><stop offset="0" stop-color="${beam}" stop-opacity="${dark ? .5 : late ? .42 : .8}"/><stop offset="1" stop-color="${dark ? "#aab4f0" : "#ffb566"}" stop-opacity="0"/></linearGradient><clipPath id="${id}c"><path d="${arch(w0, h0, by)}"/></clipPath>${down(id + "z", by + (H - by) * .2, H, [[0, v("front"), 0], [.62, v("front"), .86], [1, v("front"), 1]])}</defs>
    <rect width="${W}" height="${H}" fill="color-mix(in oklab, ${v("sky-b")} ${late ? 6 : 14}%, #1b1a18)"/>${rings.join("")}<circle class="breath" cx="${cx}" cy="${f(by - h0 * .5)}" r="${w0 * 2.5}" fill="url(#${id}g)"/>${outside}
    <path fill="url(#${id}f)" d="M${cx - w0 / 2} ${by}H${cx + w0 / 2}L${f(cx + wide)} ${deep}H${f(cx - wide)}Z"/><path fill="url(#${id}f)" opacity=".5" d="M${cx - w0 / 2} ${by}H${cx + w0 / 2}L${f(cx + wide * .6)} ${deep}H${f(cx - wide * .6)}Z"/>
    ${s.animals ? `<path fill="#140f0c" opacity=".34" d="M${cx - 21} ${by + 7}L${cx - 1} ${by + 7}L${cx - 14} ${f(by + 7 + w0 * .5)}H${cx - 46}Z"/>${at(cx - 11, by + 8, f((w0 / 74) * 100) / 100, CAT)}` : ""}<rect x="-10" y="${by}" width="${W + 20}" height="${H - by + 10}" fill="url(#${id}z)"/>`)];
};

/** The day, seen from space: confident. Something always stands on the arc, the sun by day and the moon by night. */
const arc: Draw = (s) => {
  const { view } = s, { up, k: u, marks } = s.way, late = s.dim && s.sky === "dusk", id = name(), r = rnd(321), [W, H] = BOX[view], big = view === "tall";
  const [cx, top, R, rx, ry] = ({ tall: [240, 640, 640, 196, 196], phone: [200, 200, 480, 164, 132], wide: [440, 268, 1050, 330, 186], tile: [200, 208, 480, 164, 138] } as Record<View, number[]>)[view];
  const P = (k: number) => [cx - Math.cos(k * Math.PI) * rx, top + 16 - Math.sin(k * Math.PI) * ry], [x, y] = P(u), line = (a: number, b: number) => Array.from({ length: 61 }, (_, i) => { const [p, q] = P(a + ((b - a) * i) / 60); return `${i ? "L" : "M"}${f(p)} ${f(q)}`; }).join("");
  const edge = (px: number) => top + R - Math.sqrt(R * R - (px - cx) ** 2), glow = up ? v("sun") : "#8ea2ff", [first, last] = !up ? ["#a9b6ff", "#e4e8ff"] : late ? ["#a8603f", "#e59a63"] : ["#ffcf9a", "#fff0d6"], size = big ? 17 : 14;
  // cities on the side of the earth where it is night, also in the evening once no light at home outshines them
  const cities = up && !late ? "" : `<g fill="#ffcf8d" opacity="${up ? .5 : .75}">${Array.from({ length: 11 }, () => [cx + (r() - .5) * W * .95, 14 + r() * 40, 5 + r() * 9]).map(([a, b, n], i) => `<g class="tw" style="--i:${i}">${Array.from({ length: Math.round(n * 2) }, () => { const px = a + (r() + r() - 1) * n * 3.2; return `<circle cx="${f(px)}" cy="${f(edge(px) + b + (r() - .5) * n * .9)}" r="${f(.4 + r() * .8)}"/>`; }).join("")}</g>`).join("")}</g>`;
  const part = (k: number) => f((k / 1.16) * 1000) / 1000, air = late ? .42 : 1;
  return [moves(`<defs>${bell(id, up ? (late ? "#e58a55" : v("sun")) : "#a9b6ff", late ? .42 : .8)}<radialGradient id="${id}a" gradientUnits="userSpaceOnUse" cx="${cx}" cy="${top + R}" r="${R * 1.16}"><stop offset="${part(1)}" stop-color="${v("sky-a")}" stop-opacity="${.95 * air}"/><stop offset="${part(1.025)}" stop-color="${v("sky-a")}" stop-opacity="${.5 * air}"/><stop offset="${part(1.07)}" stop-color="${v("sky-b")}" stop-opacity="${.2 * air}"/><stop offset="1" stop-color="${v("sky-b")}" stop-opacity="0"/></radialGradient>
    <radialGradient id="${id}s" gradientUnits="userSpaceOnUse" cx="${f(x)}" cy="${top + 10}" r="${rx * (late ? .8 : 1.25)}"><stop offset="0" stop-color="${late ? "#ffc08a" : "#fff3dc"}"/><stop offset=".3" stop-color="${glow}" stop-opacity="${late ? .6 : .9}"/><stop offset="1" stop-color="${glow}" stop-opacity=".08"/></radialGradient><radialGradient id="${id}p" gradientUnits="userSpaceOnUse" cx="${f(x)}" cy="${top - 20}" r="${rx * 1.3}"><stop offset="0" stop-color="color-mix(in oklab, ${glow} ${late ? 18 : 40}%, #1b1a18)"/><stop offset=".5" stop-color="color-mix(in oklab, ${glow} ${late ? 5 : 12}%, #1b1a18)"/><stop offset="1" stop-color="#1b1a18"/></radialGradient>
    <linearGradient id="${id}l" gradientUnits="userSpaceOnUse" x1="${cx - rx}" x2="${cx + rx}" y1="0" y2="0"><stop offset="0" stop-color="${first}" stop-opacity="0"/><stop offset=".25" stop-color="${first}"/><stop offset="1" stop-color="${last}"/></linearGradient>${down(id + "z", top + (H - top) * .3, H, [[0, v("front"), 0], [1, v("front"), 1]])}</defs>
    <g fill="#e8eafa">${Array.from({ length: big ? 150 : 80 }, (_, i) => `<circle ${i % 5 ? "" : `class="tw" style="--i:${i}"`} cx="${f(r() * W)}" cy="${f(r() * top)}" r="${f(.35 + Math.pow(r(), 3) * 1.1)}" opacity="${f((up && !late ? .12 : .3) + r() * .5)}"/>`).join("")}</g>
    <circle cx="${cx}" cy="${top + R}" r="${R * 1.16}" fill="url(#${id}a)"/><path fill="none" stroke="#f2efe9" stroke-opacity=".26" stroke-width="1.2" stroke-dasharray=".5 6" stroke-linecap="round" d="${line(0, 1)}"/><path fill="none" stroke="url(#${id}l)" stroke-width="2.2" stroke-linecap="round" d="${line(0, u)}"/>
    ${marks.map(([k, c]) => { const [a, b] = P(k); return `<circle cx="${f(a)}" cy="${f(b)}" r="4" fill="#1b1a18" stroke="${c}" stroke-width="1.8"/>`; }).join("")}
    <circle cx="${cx}" cy="${top + R}" r="${R}" fill="url(#${id}p)"/><circle cx="${cx}" cy="${top + R}" r="${R}" fill="none" stroke="url(#${id}s)" stroke-width="2.6"/>${cities}
    <circle class="breath" cx="${f(x)}" cy="${f(y)}" r="${(big ? 92 : 74) * (late ? .8 : 1)}" fill="url(#${id})"/>${up ? `<circle cx="${f(x)}" cy="${f(y)}" r="${size}" fill="${late ? "#f0a36c" : "#fff0d2"}"/>` : `<circle cx="${f(x)}" cy="${f(y)}" r="${size}" fill="#d2d3ee"/><g transform="translate(${f(x - size)} ${f(y - size)}) scale(${big ? .57 : .47})">${CRATER}</g>`}
    <rect y="${top}" x="-10" width="${W + 20}" height="${H - top + 10}" fill="url(#${id}z)"/>`)];
};

/** An evening in summer under a string of lights: cosy. Every bulb is a room, and shines in the colour of its lamps. By day the
 *  sun falls through green leaves, and a light breeze runs along the strings. */
const GLASS = "M-3 7.5C-5 11-8.5 13.5-8.5 19.5A8.5 8.5 0 0 0 8.5 19.5C8.5 13.5 5 11 3 7.5Z";
const lights: Draw = (s) => {
  const { view, bulbs: n } = s, [W, H] = BOX[view], tall = view === "tall", day = s.sky === "day", id = name(), r = rnd(88), y0 = { tall: 452, phone: 62, wide: 74, tile: 34 }[view], span = tall || view === "wide" ? 190 : 150, tint = v("tint");
  const sag = (x: number, a: number[], b: number[], d: number) => { const u = (x - a[0]) / (b[0] - a[0]); return a[1] + (b[1] - a[1]) * u + d * 4 * u * (1 - u); };
  const lines: [number[], number[], number][] = view === "wide" ? [[[-30, y0 - 34], [W * .52, y0 - 6], 58], [[W * .52, y0 - 6], [W + 30, y0 - 40], 62]] : [[[-24, y0 - 8], [W + 24, y0 - 34], span * .24], [[-24, y0 + span * .24], [W + 24, y0 + span * .4], span * .26]];
  const each = [Math.ceil(n / 2), Math.floor(n / 2)];
  const wood = day ? "#2c3724" : "#141210", glass = day ? "#eef6e0" : "#c9cdea";
  let k = 0, ropes = "";
  lines.forEach(([a, b, d], j) => {
    const wire = Array.from({ length: 31 }, (_, i) => { const x = a[0] + ((b[0] - a[0]) * i) / 30; return `${i ? "L" : "M"}${f(x)} ${f(sag(x, a, b, d))}`; }).join("");
    let bulbs = "";
    for (let i = 0; i < each[j]; i++, k++) {
      // beside a narrow page a quarter of the width is cut away, and no bulb should hang half outside
      const side = tall ? 56 : 24, lo = Math.max(side, a[0]), hi = Math.min(W - side, b[0]), x = lo + ((hi - lo) * (i + .5)) / each[j] + (j && view !== "wide" ? 8 : 0), size = (tall ? 1.35 : 1.12) * (j ? 1.12 : 1), g = `${id}${k}`;
      bulbs += `<g transform="translate(${f(x)} ${f(sag(x, a, b, d))}) scale(${f(size * 100) / 100})"><g class="bulb" data-b="${k}" style="--i:${k}"><g class="shine"><defs>${bell(g, tint, .85)}</defs><circle cy="19" r="58" fill="url(#${g})"/><circle cy="19" r="24" fill="url(#${g})"/></g><path fill="${day ? "#2a2c22" : "#1a1613"}" d="M-3.2-1H3.2V6H-3.2ZM-2.2 6H2.2V8H-2.2Z"/><path d="${GLASS}" fill="${glass}" fill-opacity="${day ? .2 : .1}" stroke="${glass}" stroke-opacity="${day ? .55 : .32}" stroke-width=".7"/><g class="shine"><path d="${GLASS}" fill="color-mix(in oklab, ${tint} 55%, #fff3dc)" stroke="#fff3dc" stroke-opacity=".5" stroke-width=".7"/><path d="M-2.5 18Q-1.2 13 0 17T2.5 18" fill="none" stroke="#fff" stroke-width="1.2" stroke-linecap="round"/></g><path d="M-5 16Q-5.5 20-3.5 23" fill="none" stroke="#fff" stroke-opacity="${day ? .7 : .34}" stroke-linecap="round"/></g></g>`;
    }
    ropes += `<g class="rope" style="--i:${view === "wide" ? 0 : j};transform-origin:${W / 2}px ${y0 - 20}px"><path fill="none" stroke="${wood}" stroke-width="1.8" d="${wire}"/>${bulbs}</g>`;
  });
  const base = { tall: 690, phone: 226, wide: 280, tile: 236 }[view], high = { tall: 210, phone: 130, wide: 170, tile: 150 }[view];
  const discs = Array.from({ length: view === "wide" ? 58 : 44 }, (_, i) => { const big = Math.pow(r(), 1.6), R = 3 + big * (tall ? 30 : 22), x = r() * W, y = base - Math.pow(r(), 1.4) * high, c = day ? ["#a8c46e", "#d7e08f", "#7ea862", "#f0eab0"][i % 4] : v(`c${i % 4}`), o = (.1 + r() * .24) * (1 - big * .45) * (day ? 1.15 : 1); return `<g class="bk" style="--i:${i}"><circle cx="${f(x)}" cy="${f(y)}" r="${f(R)}" fill="${c}" fill-opacity="${f(o * 100) / 100}" stroke="${c}" stroke-opacity="${f(o * 90) / 100}" stroke-width="${f(R * .09)}"/></g>`; }).join("");
  const leaf = (x: number, y: number, a: number, q: number) => `<path transform="translate(${f(x)} ${f(y)}) rotate(${f(a)}) scale(${f(q * 100) / 100})" d="M0 0C5-7 15-9 25-4 17 5 7 6 0 0Z"/>`;
  const twig = (x: number, y: number, to: number, len: number, i: number) => `<g class="twig" style="--i:${i};--to:${to};transform-origin:${x}px ${y}px"><path d="M${x} ${y}q${to * len * .5} ${-len * .5} ${to * len} ${f(-len * .34)}" fill="none" stroke="${wood}" stroke-width="2"/>${Array.from({ length: 8 }, (_, i) => { const u = (i + 1) / 8; return leaf(x + to * len * u, y - len * (u - u * u * .66), (to > 0 ? -50 : 230) + (i % 2 ? -30 : 62) + r() * 20, .75 + r() * .35); }).join("")}</g>`;
  // sunlit leaves far behind, out of focus, and a few that the breeze carries along
  const green = day ? `<defs>${down(id + "s", base - high * 2, base, [[0, "#6f8f56", 0], [.45, "#64864f", .5], [.8, "#5b7a4a", .72], [1, "#4a6640", .6]])}${bell(id + "u", "#fff3bd", .62)}</defs><rect x="-10" y="${base - high * 2}" width="${W + 20}" height="${high * 2 + 60}" fill="url(#${id}s)"/><circle class="breath" cx="${W * .8}" cy="${f(base - high * 1.1)}" r="${f(high * 1.15)}" fill="url(#${id}u)"/>` : "";
  const fly = day ? [0, 1, 2].map((i) => `<g class="leaf-way" style="--i:${i};--to:${W + 60}px"><g transform="translate(-30 ${f(base - high * (.35 + i * .26))})"><g class="leaf-turn"><path fill="${["#b6cf78", "#8fb35f", "#d3dc8c"][i]}" transform="scale(.42)" d="M-12 0C-7-7 3-9 13-4 5 5-5 6-12 0Z"/></g></g></g>`).join("") : "";
  const leaves = (c: string, what: string) => `<g fill="${c}">${what}</g>`, low = tall ? 104 : 74, up = Math.max(6, y0 - (tall ? 30 : 34));
  return [
    moves(`<defs>${bell(id + "g", day ? "#9dbd6a" : v("c0"), .5)}${down(id + "z", base - high * .16, H - (tall ? 96 : 0), [[0, v("front"), 0], [.7, v("front"), .9], [1, v("front"), 1]])}</defs>${green}<g class="party"><ellipse cx="${W * .5}" cy="${base - high * .3}" rx="${W * .8}" ry="${high * .95}" fill="url(#${id}g)" opacity="${day ? .5 : .75}"/>${discs}</g><rect x="-10" y="${f(base - high * .2)}" width="${W + 20}" height="${H}" fill="url(#${id}z)"/>${fly}`),
    moves(leaves(day ? "#3d5531" : "#141210", twig(-8, base + 14, 1, low, 0) + twig(W + 8, base + 6, -1, low - 6, 1)) + leaves(day ? "#2f4427" : "#141210", twig(-6, base + 34, 1, tall ? 74 : 52, 2)) + (day ? leaves("#55753f", twig(W + 10, up + (tall ? 26 : 58), -1, tall ? 92 : 66, 3)) + leaves("#6d9150", twig(-10, up + (tall ? 34 : 64), 1, tall ? 70 : 50, 4)) : "")),
    moves(ropes),
  ];
};

const DRAW: Record<Exclude<Picture, "none">, Draw> = { mountains, sea, forest, dunes, aurora, door, flow: () => ["flow"], arc, lights };
export const layersOf = (picture: Picture, s: Scene): Layer[] => (picture === "none" ? [] : DRAW[picture](s));

// ------------------------------------------------------------------ colours, by picture and time of day

/** far, its shade, middle, its shade, near, low, and what the light touches */
const TONES: Record<Nature, Record<Light, string[]>> = {
  mountains: { day: ["#5c4a5c", "#40334a", "#4a3a49", "#30293a", "#37303c", "#2a262f", "#ffe2bf"], dusk: ["#5a4152", "#3f2d3d", "#493340", "#2f2632", "#352936", "#28232c", "#ffd7ae"], dark: ["#4d3d55", "#36293c", "#443144", "#2b2433", "#322836", "#26222b", "#bcc0e2"] },
  sea: { day: ["#4d6172", "#3a4a58", "#4b4a4e", "#35343b", "#33424e", "#27323a", "#ffe9c8"], dusk: ["#6b4a55", "#4c3644", "#4b3a40", "#32272f", "#45333f", "#2d242c", "#ffc99a"], dark: ["#39415f", "#2c334c", "#38323f", "#25212c", "#2b3047", "#21222f", "#bcc0e2"] },
  forest: { day: ["#5d6b62", "#46534b", "#43524a", "#2c3832", "#2e3a33", "#242b27", "#f3e6b8"], dusk: ["#6b5148", "#54403a", "#4b3f3a", "#302926", "#332d29", "#272421", "#ffc48e"], dark: ["#3f4a5c", "#2f394a", "#323d48", "#212a33", "#26303a", "#20252b", "#a9c3dc"] },
  dunes: { day: ["#7d6250", "#5f4a3e", "#8a674b", "#57412f", "#644c39", "#372c24", "#ffe0ae"], dusk: ["#7a4d45", "#5c3a36", "#8a5540", "#4c302d", "#5e3c32", "#33251f", "#ffb77f"], dark: ["#453f5c", "#332f48", "#4b4361", "#2b2840", "#363148", "#25222d", "#c0c2e6"] },
  aurora: { day: ["#5b6a78", "#45525f", "#3c4a4c", "#2b3638", "#33393a", "#2f3c45", "#ffeccb"], dusk: ["#73525c", "#573f4a", "#453940", "#2f272d", "#352c30", "#4a3640", "#ffc49b"], dark: ["#2c3a4c", "#212c3b", "#1f2a33", "#17212a", "#2a343c", "#1a2632", "#a8d9d0"] },
};
const TREES: Record<Light, string[]> = { day: ["#7f9088", "#5f746b", "#3d5148"], dusk: ["#86665a", "#644c46", "#40332f"], dark: ["#4a5a74", "#354560", "#212c3c"] };
const HORIZON: Record<Light, string[]> = { day: ["#7f9dbd", "#b9c4c6"], dusk: ["#c4683f", "#f0a064"], dark: ["#3f4779", "#5a5c93"] };
const OWN: Partial<Record<Picture, Partial<Record<Light, string[]>>>> = { aurora: { dark: ["#1f4550", "#2f6a68"] }, dunes: { day: ["#a99a86", "#e0c49a"], dusk: ["#b4553f", "#f39a5c"], dark: ["#3b3a70", "#5f5792"] }, forest: { day: ["#8fa79c", "#cfd3b4"], dark: ["#33446a", "#4f6488"] } };
const ICE: Record<Light, string[]> = { day: ["#cfe3ea", "#f3fafc", "#a3c4d2", "#86abbd"], dusk: ["#c9a7b0", "#ffd9c0", "#94809c", "#75688a"], dark: ["#7d8fbb", "#c3cff0", "#56658f", "#46527a"] };
/** All colours of a picture as variables. The sky takes some of the light of the home. `dim`: no light is on there. In the
 *  evening the sun is then almost gone. */
export function tones(picture: Picture, sky: Light, dim = false): string {
  const late = dim && sky === "dusk", mix = (a: string, share: number, b: string) => `color-mix(in oklab, ${a} ${share}%, ${b})`, sink = (c: string) => (late ? mix(c, 66, "#17121c") : c);
  const own = TONES[picture as Nature]?.[sky], base = `--sun:${late ? "#dd7f4c" : sky === "dusk" ? "#ffc58a" : "#ffe9c4"};--front:#1b1a18;`;
  if (!own) return base;
  const [far, far2, mid, mid2, near, low, lit] = own.map(sink), [h1, h2] = (OWN[picture]?.[sky] ?? HORIZON[sky]).map((c) => (late ? mix(c, 62, "#2a1a30") : c)), [t1, t2, t3] = TREES[sky].map(sink), [i0, i1, i2, i3] = ICE[sky].map(sink);
  return `${base}--far:${far};--far2:${far2};--far3:${mix(far, 82, lit)};--mid:${mid};--mid2:${mid2};--mid3:${mix(mid, 66, lit)};--near:${near};--near2:${mix(near, 72, "#1b1a18")};--low:${low};--lit:${lit};--fog:${mix(far, 62, h2)};--t1:${t1};--t2:${t2};--t3:${t3};--ice:${i0};--ice1:${i1};--ice2:${i2};--ice3:${i3};--horizon:${mix(h1, 72, "var(--sky-a)")};--horizon2:${mix(h2, 78, "var(--sky-a)")};`;
}
