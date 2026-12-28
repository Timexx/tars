// The penguin that comes with the snow. It walks a little, waves, hops twice and walks back. One timeline of 29 seconds, from
// which all its movements are reckoned.
import { unsafeCSS } from "lit";

const T = 29, STEP = .4;
/** its ways: begin, end, from x, to x, in seconds and units of the drawing */
const WAYS = [[0, 5.2, -33, 0], [10.6, 15.8, 0, 34], [18.2, 28.2, 34, -33]], WAVES = [6.1, 10.1], HOPS = [16.2, 16.9];
type Frames = [number, string][];
const frames = (name: string, list: Frames) => `@keyframes ${name}{${[...list].sort((a, b) => a[0] - b[0]).map(([t, v]) => `${((Math.min(t, T) / T) * 100).toFixed(2)}%{transform:${v}}`).join("")}}`;
/** One value for each step, `side` is 1 or -1 in turn. Before and after each way it rests. */
function steps(value: (side: number) => string, rest: string): Frames {
  const out: Frames = [[0, rest], [T, rest]];
  for (const [a, b] of WAYS) {
    const n = Math.round((b - a) / STEP);
    if (a > 0) out.push([a, rest]);
    for (let i = 0; i < n; i++) out.push([a + ((i + .5) * (b - a)) / n, value(i % 2 ? 1 : -1)]);
    if (b < T) out.push([b, rest]);
  }
  return out;
}
const walk: Frames = [...WAYS.flatMap(([a, b, x0, x1]): Frames => [[a, `translateX(${x0}px)`], [b, `translateX(${x1}px)`]]), [T, `translateX(${WAYS[0][2]}px)`]];
const hop: Frames = [[0, "none"], [T, "none"], ...HOPS.flatMap((h): Frames => [[h, "translateY(0) scaleY(.93)"], [h + .28, "translateY(-11px) scaleY(1.04)"], [h + .56, "translateY(0) scaleY(.95)"]]), [HOPS[0] - .15, "none"], [HOPS[1] + .75, "none"]];
const body: Frames = [...steps((s) => `rotate(${7 * s}deg)`, "rotate(0deg)"), [WAVES[0], "rotate(-4deg)"], [WAVES[1], "rotate(-4deg)"]];
const face: Frames = [[0, "translateX(3.4px)"], ...WAYS.flatMap(([a, b, x0, x1]): Frames => {
  const to = `translateX(${3.4 * Math.sign(x1 - x0)}px)`;
  return [[Math.max(.01, a), to], [b, to], ...(b + .4 < T ? ([[b + .4, "none"], [Math.max(b + .41, (WAYS.find((w) => w[0] > b)?.[0] ?? T) - .4), "none"]] as Frames) : [])];
}), [T, "translateX(3.4px)"]];
/** `k` 1 is the wing on the right, which waves, -1 the one on the left. Both go up when it hops. */
const wing = (k: number): Frames => [
  ...steps((s) => `rotate(${-k * (16 + 7 * s * k)}deg)`, "rotate(0deg)"), ...HOPS.flatMap((h): Frames => [[h + .28, `rotate(${-k * 78}deg)`], [h + .56, `rotate(${-k * 20}deg)`]]), [HOPS[0] - .1, "rotate(0deg)"], [HOPS[1] + .9, "rotate(0deg)"],
  ...(k > 0 ? Array.from({ length: 9 }, (_, i): [number, string] => [WAVES[0] + .35 + i * .41, `rotate(${i % 2 ? -72 : -116}deg)`]) : []),
];
export const penguinStyle = unsafeCSS(`.pg :is(.x,.h,.w,.f,.l,.r,.fl,.fr){animation:29s ease-in-out infinite}
.pg .x{animation-name:pg-walk;animation-timing-function:linear}.pg .h{animation-name:pg-hop}.pg .w{animation-name:pg-body}.pg .f{animation-name:pg-face}.pg .fl{animation-name:pg-fl}.pg .fr{animation-name:pg-fr}
.pg .l{transform-origin:-16px -35px;animation-name:pg-l}.pg .r{transform-origin:16px -35px;animation-name:pg-r}
.pg .a{transform-origin:0 -46px;animation:pg-blink 4.3s linear infinite}.pg .s{transform-origin:11px -30px;animation:pg-scarf 1.7s ease-in-out infinite alternate}
@keyframes pg-blink{0%,94%,100%{transform:scaleY(1)}97%{transform:scaleY(.1)}}@keyframes pg-scarf{from{transform:rotate(5deg)}to{transform:rotate(-11deg)}}
${[frames("pg-walk", walk), frames("pg-hop", hop), frames("pg-body", body), frames("pg-face", face), frames("pg-fl", steps((s) => (s > 0 ? "translateY(-4px)" : "none"), "none")), frames("pg-fr", steps((s) => (s < 0 ? "translateY(-4px)" : "none"), "none")), frames("pg-l", wing(-1)), frames("pg-r", wing(1))].join("\n")}
@media (prefers-reduced-motion:reduce){.pg .r{transform:rotate(-104deg)}}`);

/** The top of a rock with snow on it, on which it stands in the mountains. */
export const LEDGE = `<path fill="#493340" d="M-14 134 2 114 12 100 20 90 30 82 46 79.5 76 78.5 106 79.5 120 82 134 80.5 148 87 158 104 168 134Z"/>
  <path fill="#553c4b" d="M20 90 30 84 38 96 28 116 8 134 -14 134 2 114 12 100Z"/>
  <path fill="#3a2a37" d="M112 81 134 81 148 87 158 104 168 134 120 134 110 112 118 96Z"/>
  <path class="snowy" d="M12 98C14 90 22 82 32 80 44 77.5 60 77 76 77 92 77 106 77.6 120 80 134 79 146 82 152 92 146 89 141 90 136 95 131 90 126 88 120 91 114 95 110 88 103 88 96 88 95 98 88 97 82 96 82 88 74 88 66 88 65 95 58 94 51 93 51 87 43 88 34 89 32 99 26 98 20 97 18 94 12 98Z"/>`;
export const PENGUIN = `<g class="x">
    <ellipse cx="0" cy="0" rx="21" ry="2.6" fill="#17141a" opacity=".28"/>
    <g class="h">
      <g fill="#f0a04b"><path class="fl" d="M-16 .5C-17-3-13-5.5-9-5.5-5-5.5-2-3.5-2.5 .5-4.5-.6-6 .8-7.4 .8-9 .8-9.8-.6-11.4 .4-13 1.4-14.4-.4-16 .5Z"/><path class="fr" d="M16 .5C17-3 13-5.5 9-5.5 5-5.5 2-3.5 2.5 .5 4.5-.6 6 .8 7.4 .8 9 .8 9.8-.6 11.4 .4 13 1.4 14.4-.4 16 .5Z"/></g>
      <g class="w">
        <path class="l" fill="#1c2031" d="M-15-37C-22 -35 -29 -25 -30 -13 -30 -10 -27 -10 -25 -12 -20 -16 -17 -21-15-27Z"/>
        <path fill="#262b40" d="M0-63C12-63 18-54 18.5-43 19-34 24-27 24-16 24-6 14-2.5 0-2.5-14-2.5-24-6-24 -16 -24 -27 -19 -34-18.5-43-18-54-12-63 0-63Z"/>
        <path fill="#3d4564" d="M-18.5-43C-18-54-12-63 0-63 3-63 5.6-62.4 7.8-61.4-3-61 -12 -54 -14 -43 -15-34-20-27-20.5-16-20.7-11-19-7.5-16-5.2-21-7.4-24 -11 -24 -16 -24 -27-19-34-18.5-43Z"/>
        <path fill="#eef0fb" d="M0-30C10-33 17-25 17.5-16 18-7.5 11-4 0-4-11-4-18-7.5-17.5-16-17-25-10-33 0-30Z"/>
        <g class="f">
          <path fill="#eef0fb" d="M0-48C-3-56-14.5-56-14.5-46-14.5-37-7-33.5 0-33.5 7-33.5 14.5-37 14.5-46 14.5-56 3-56 0-48Z"/>
          <g class="a" fill="#17141a"><circle cx="-6.6" cy="-46" r="2.7"/><circle cx="6.6" cy="-46" r="2.7"/><g fill="#fff"><circle cx="-5.7" cy="-47" r=".95"/><circle cx="7.5" cy="-47" r=".95"/></g></g>
          <g fill="#f3a493" opacity=".75"><ellipse cx="-10" cy="-40.6" rx="2.5" ry="1.7"/><ellipse cx="10" cy="-40.6" rx="2.5" ry="1.7"/></g>
          <path fill="#f0a04b" d="M-4.6-43C-2-45 2-45 4.6-43 3-39.6 1.4-38.2 0-38.2-1.4-38.2-3-39.6-4.6-43Z"/>
        </g>
        <path class="s" fill="#b84a3b" d="M7-29 14.5-31 19-15 15.6-15.6 13.8-13.4 11.6-14.6 9.6-12.6Z"/>
        <path fill="#d9634d" d="M-19-36C-12-31.5 12-31.5 19-36 20.5-33.5 20.8-31.5 20.4-29.5 12-24.5-12-24.5-20.4-29.5-20.8-31.5-20.5-33.5-19-36Z"/>
        <path class="r" fill="#1c2031" d="M15-37C22-35 29-25 30-13 30-10 27-10 25-12 20-16 17-21 15-27Z"/>
      </g>
    </g>
  </g>`;
