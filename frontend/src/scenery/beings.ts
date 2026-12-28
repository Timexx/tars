// Who and what lives in the cover pictures: the animals, the hut with its four windows, the lighthouse and the ice.
import { f, name, rnd } from "./shapes";

/** A colour of the picture, see `tones` in scenes.ts. */
export const v = (n: string) => `var(--${n})`;
export const at = (x: number, y: number, k: number, what: string, cls = "") => `<g class="${cls}" transform="translate(${x} ${y}) scale(${k})">${what}</g>`;

export const WOLF = `<path fill="#493340" d="M-4 102 4 91 9 83 13 73 18 67 21 61.5 30 59.5 43 58.5 55 59.5 60 63 66 62 72 56 74 72 64 98 40 114 14 108Z"/><path fill="#553c4b" d="M13 73 19 71 24 80 17 94 4 102 -4 102 4 91 9 83Z"/><path fill="#3a2a37" d="M55 59.5 60 63 66 62 63 78 50 100 53 80 49 69Z"/>
  <path class="lit" opacity=".5" d="M21 61.5 30 59.5 43 58.5 55 59.5 60 63 54.5 64 49 71 44.5 64.5 38 66 33 75 28 66.5 19 72 9 83 13 73 18 67Z"/><g fill="#17141a">
  <path class="tail" d="M52.5 31C57 31 60.5 33.5 62.5 37.5 64.8 42 67.2 45.5 67.8 50.5 64.5 49.8 61.8 47.5 60 44 58.3 40.5 56.5 37.5 52.5 36.5Z"/><path d="M30 40 29 49 25.5 57 25 59H21.5L22 56.5 24.5 49 24 38Z M48 41 45.5 48 47.5 56 47.5 59H43.5L43.5 56.5 41.5 48 42 39Z"/>
  <path d="M32 29.5C38 30 45 29.5 50 30.5 54 31.3 56 34 55.8 38L54.8 42.5 57 48.5 54.8 53.5 55.2 59H51.2L51.4 53.5 52.4 49 48.5 42.5C44 41 40 42.5 34 44.5L33 50 33 59H29L29 50 26.5 43C24 40 23 36 24.5 32Z"/>
  <path class="head" d="M37 30.5C34 27.5 31.5 24 30 20.5L32.3 14.8 27 16.2C25.5 15.2 24.3 14.7 23.3 13.2L17.2 5.2 15.6 5.9 18.8 13.2 13 9.6 12.2 11.2 17.6 17.5C19.6 20 20.3 22 20.3 25 20.3 30 21.5 35 25 40Z"/></g>`;
export const OWL = `<g class="owl"><path fill="#17141a" d="M-4-3 -3.4 9H3.4L4-3Z"/><path fill="#1d1a22" d="M0 1C-11 0-14.5-13-12.6-23-12-29-12.4-33-11.6-38-8.4-35.4-5-34.6 0-34.6S8.4-35.4 11.6-38C12.4-33 12-29 12.6-23 14.5-13 11 0 0 1Z"/><path fill="#2f2a38" d="M-12.6-22C-14.5-12-11-2-3 .6-8-6-9.5-14-9-21ZM12.6-22C14.5-12 11-2 3 .6 8-6 9.5-14 9-21Z"/>
  <g class="owl-f"><path fill="#3a3446" d="M0-20C-4-17-10-19-10.5-25-10.5-31-3-32 0-28 3-32 10.5-31 10.5-25 10-19 4-17 0-20Z"/><g class="owl-e"><circle cx="-5" cy="-25" r="3.7" fill="#ffc46b"/><circle cx="5" cy="-25" r="3.7" fill="#ffc46b"/><circle cx="-5" cy="-25" r="1.7" fill="#17141a"/><circle cx="5" cy="-25" r="1.7" fill="#17141a"/></g><path fill="#8d7a60" d="M-1.5-22.5H1.5L0-18.5Z"/></g>
  <g stroke="#3a3446" stroke-width="1" stroke-linecap="round"><path d="M-4-13l1.5 2M1-14l1.5 2M-1-9l1.5 2M4-10l1 1.7"/></g></g>`;
export const CAMEL = `<g fill="#17141a"><g class="cm-a"><path d="M53-25 61-27 59-14 61 0H57.2L55.6-12ZM28-24 34-22 33-11 34.6 0H30.8L30-11Z"/></g><g class="cm-b"><path d="M48-23 54-23 52.6-12 53.4 0H49.7L49.2-11ZM22-26 29-23 27.5-12 28.5 0H24.6L24.4-11Z"/></g>
  <path d="M18-33C22-37 28-39 31-44 34-51 39-55 43-53 48-51 50-43 55-40 60-38 63-34 63-29L61-22C54-24 48-22 42-21 34-20 27-21 22-25 19-27 17-30 18-33Z"/><path d="M62-35C66-30 66-24 64.5-18L63-18C64-24 63.5-29 61-31Z"/>
  <g class="cm-h"><path d="M18-27C10-26 7-33 6-41 5.5-46 4.5-50 1-51L-7-49C-10-49-11-51.5-9.5-53.5-6-56.5-2-58.5 2.5-59.5 7-60 10-57 10.5-51 11-45 11.5-40 15-37 18-35 22-36 26-37L24-26ZM3.5-59 6.5-63.5 7.5-58.5Z"/></g></g>`;
export const FLUKE = `<path fill="#17161c" d="M-5 6C-3.6-6-3.4-12-6-17 -14 -16 -23 -20 -29-29-19-31-7-30 0-23.5 7-30 19-31 29-29 23-20 14-16 6-17 3.4-12 3.6-6 5 6Z"/><path class="lit" opacity=".45" d="M0-23.5C7-30 19-31 29-29 20-28.5 9-26 2-19Z"/>`;
export const MOOSE = `<g fill="#17141a"><path d="M55-28 62-27 60.5-14 62.5 0H58.6L56.6-13 52-23ZM48-22 54-22 52.5-11 53.4 0H49.8L48.6-11ZM23-24 30-23 28.2-11 29 0H25.3L24.6-11ZM30.5-22 36-21 33.8-10.5 34.8 0H31.2L30.6-10.5Z"/><path d="M17-32C19-40 27-46 35-44 43-41 50-40 57-38.5 62-37 64.5-32 63-26L61-20C53-17.5 41-17.5 31-19 23-20 16-25 17-32Z"/><path d="M62-35C65-34 66-31 65-28L62-30Z"/>
  <g class="ms-h"><path d="M32-43C27-47 21-48 15-47 9-46.5 3-42 -2-36.5-5-33-4.5-30-1.5-29.2 2-28.6 7-31.5 11.5-33.5L13.2-28 15.6-33.2C18-30 21-27.5 26-26Z"/><path d="M17-46C21-52 27-51 28-49 25-48.5 22-46.5 19-44.5Z"/><path d="M13-46.5C10-51.5 1.5-50.5-5-57L-3-60.5 1-57 .5-63.5 5-59 6.5-65.5 10.5-59.5 14.5-64 15.5-57C17-53 16.5-49.5 15.5-46.5ZM17-46.5C18.5-52 25-51.5 31.5-57L30.5-60.5 26.5-58 26.5-63.5 22.5-60 21-65 18-59Z"/></g></g>`;
export const CAT = `<g fill="#17120f"><path class="cat-t" d="M7-3C15-1 20-6 19-13 18.5-16 15.5-16 15.8-13 16.2-9 13-6 8-7Z"/><path d="M-7 0C-8-8-6-15-3-19-5-22-5.5-26-4.5-31L-1-27.5H3L6.5-31C7.5-26 7-22 5-19 9-15 11-7 9.5 0Z"/></g>`;
export const CRATER = `<g fill="#b3b5d6"><circle cx="21" cy="19" r="7"/><circle cx="41" cy="14" r="3.4"/><circle cx="12" cy="35" r="3.2"/><circle cx="34" cy="29" r="2"/><circle cx="49" cy="27" r="2.6"/><circle cx="38" cy="43" r="4"/></g>`;
/** What lies over a camel when it snows. */
export const BLANKET = `<path fill="#a5483a" d="M32-45C35-51 39-55.6 43-54.2 48-52.6 49.6-45 54-41L55.4-28.6C47-26.4 38-26.4 30.6-28.4Z"/><path fill="#e8b478" d="M31.4-34.6C38-32.4 47-32.4 54.8-34.8L55-32.6C47-30.2 38-30.2 31.2-32.4Z"/>`;

/** `floor`: it stands on earth, otherwise on rock */
export const hut = (x: number, y: number, k = 1, floor = true) => `<g transform="translate(${x} ${y}) scale(${k})">${floor ? `<path fill="#17141a" d="M2 60 8 54 64 53 71 60Z"/>` : ""}
  <path fill="#4d3743" d="M12 26 36 9 60 26V54H12Z"/><path fill="#3a2a37" d="M44 14.6 60 26V54H44Z"/><path fill="#2b2029" d="M48 7H53.5V21L48 17Z"/><path class="cap" opacity=".75" d="M47 5.6H54.5V8H47Z"/>
  <path fill="#2b2029" d="M36 5 6 27 9 31 36 11.5 63 31 66 27Z"/><path class="cap" opacity=".75" d="M36 2.6 5 25.4 6 27.6 36 6.4 66 27.6 67 25.4Z"/>
  <path class="pane" data-w="0" d="M27 20 36 13.6V33H27Z M37.4 14.6 42 18V33H37.4Z"/><path class="pane" data-w="1" d="M17 26H24V33H17Z"/><path class="pane" data-w="2" d="M48 27H55V33H48Z"/><path class="pane" data-w="3" d="M17 39H29V48H17Z"/><path fill="#2b2029" d="M35 40H42V54H35Z"/></g>`;
/** Smoke that rises from the chimney. */
export const smoke = (x: number, y: number, k = 1) => `<g transform="translate(${x} ${y}) scale(${k})" fill="${v("fog")}">${[0, 1, 2, 3, 4].map((i) => `<circle class="puff" style="--i:${i}" r="4.2"/>`).join("")}</g>`;

/** `on`: its light is lit */
export const tower = (on: boolean) => { const a = name(); return `<defs><linearGradient id="${a}"><stop offset="0" stop-color="#120e16" stop-opacity=".62"/><stop offset=".55" stop-color="#120e16" stop-opacity=".18"/><stop offset=".9" stop-color="#fff" stop-opacity=".12"/></linearGradient></defs>
  <path fill="#6f6268" d="M-13 1V-4H13V1Z"/><path fill="#e3d8d2" d="M-9.5-4C-8.5-20-7-38-6.2-55H6.2C7-38 8.5-20 9.5-4Z"/><path fill="#b0503f" d="M-8.7-15-7.8-28H7.8L8.7-15ZM-7.1-39-6.5-51H6.5L7.1-39Z"/><path fill="url(#${a})" d="M-9.5-4C-8.5-20-7-38-6.2-55H6.2C7-38 8.5-20 9.5-4Z"/>
  <path fill="#2a2129" d="M-2.4-4V-10Q0-13.5 2.4-10V-4ZM-1.2-22V-25.5Q0-27 1.2-25.5V-22ZM-1.1-44V-47Q0-48.5 1.1-47V-44Z"/><path fill="#1d1820" d="M-10-58H10V-55H-10Z"/><path stroke="#1d1820" stroke-width=".7" d="M-9.5-58V-62.5M-6.5-58V-62.5M6.5-58V-62.5M9.5-58V-62.5M-9.8-62.2H9.8"/>
  <path class="lamp ${on ? "on" : ""}" d="M-5-58V-69H5V-58Z"/><path stroke="#1d1820" stroke-width=".9" fill="none" d="M-5-58V-69M-1.7-58V-69M1.7-58V-69M5-58V-69"/><path fill="#1d1820" d="M-6.5-69C-5.5-75-2.5-78 0-78.5 2.5-78 5.5-75 6.5-69ZM-.5-84H.5V-78H-.5Z"/>`; };

// ------------------------------------------------------------------ ice: every piece is drawn around its waterline at y 0

const BERGS = [
  // jagged, with two tops
  `<path class="ice" d="M-37 0-32 -11 -24 -16 -19 -29-10-37-5-33 4-49 11-39 15-25 23-20 30-8 37 0Z"/><path class="ice3" d="M4-49 6-27-3-15-8 0H-37L-32 -11 -24 -16 -19 -29-10-37-5-33Z"/><path class="ice2" d="M-10-37-12-20-20-9-22 0H-37L-32 -11 -24 -16 -19 -29Z"/><path class="ice1" d="M4-49 11-39 15-25 9-13 6-27ZM23-20 30-8 37 0H22L17-9Z"/><path class="ice1" opacity=".55" d="M-10-37-5-33-3-15-9-22Z"/>`,
  // flat, a piece of a shelf that has broken off
  `<path class="ice" d="M-47 0-44-15-40-22 6-28 22-25 40-21 45-9 49 0Z"/><path class="ice1" d="M-40-22 6-28 22-25 40-21 12-17-22-17.5Z"/><path class="ice2" d="M-47 0-44 -15 -40 -22 -22 -17.5-19-8-24 0Z"/><path class="ice3" d="M12-17-22-17.5-19-8-24 0H7L10-8Z"/><path class="ice2" opacity=".6" d="M-6-17.2-3-9-7 0H-4L.5-9-3-17.2ZM27-19 25-9 30 0H33L28-9 30-19.6Z"/>`,
  // small and pointed
  `<path class="ice" d="M-24 0-20-9-11-15-5-27 3-22 9-12 18-8 24 0Z"/><path class="ice2" d="M-5-27-4-13-10-5-9 0H-24L-20-9-11-15Z"/><path class="ice1" d="M-5-27 3-22 9-12 3-7-4-13Z"/>`,
];
/** Icebergs far out and floes in front, all on their slow way from the right to the left. `from`, `to`: where they come into
 *  the picture and where they disappear behind the cliff. */
export function ice(from: number, to: number): string {
  const r = rnd(417), way = from - to, one = (n: number, of: number, y: number, k: number, pace: number, what: string) => `<g class="ice-way" style="--from:${f(from)}px;--to:${f(to)}px;--t:${Math.round(way / pace)}s;--at:${f(((n + .5) / of) * 100) / 100}"><g transform="translate(0 ${f(y)}) scale(${f(k * 100) / 100})"><g class="ice-bob" style="--i:${n}">${what}</g></g></g>`;
  const many = Math.max(3, Math.round(way / 104)), berg = (n: number) => { const what = BERGS[n % 3]; return `<g opacity=".3" transform="scale(1 -.34)">${what}</g>${what}<path fill="${v("lit")}" opacity=".5" d="M-42 0Q-20-1.6 0-.6T44 0Q20 1.8 0 1.2T-42 0Z"/>`; };
  const floe = () => { const n = 9, p = Array.from({ length: n }, (_, i) => { const g = (i / n) * Math.PI * 2, q = .76 + r() * .3; return [Math.cos(g) * 34 * q, Math.sin(g) * 7.4 * q]; }), d = p.map(([x, y]) => `${f(x)} ${f(y)}`).join("L"); return `<ellipse cy="4.5" rx="37" ry="8" fill="${v("low")}" opacity=".45"/><path class="ice2" d="M${d}Z" transform="translate(0 3.2)"/><path class="ice1" d="M${d}Z"/><path class="ice" opacity=".5" d="M-17-1.5 2-3 14 .5 4 3-12 2.5Z"/>`; };
  const rows: [number, number, number][] = [[139, .34, 3], [147, .46, 4], [157, .62, 3], [182, .98, 3]];
  return Array.from({ length: many }, (_, n) => one(n, many, 130 + (n % 3) * 1.6, [.9, 1.02, .8][n % 3], 1.5, berg(n))).join("") + rows.map(([y, k, n], j) => Array.from({ length: n }, (_, i) => one(i + j * .37, n, y + r() * 5, k * (.8 + r() * .4), 2 + j * .7, floe())).join("")).join("");
}
