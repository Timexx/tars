// Small drawn scenes, one per feature. Flat shapes, one light, the same evening colours everywhere.
import { css, html, svg, type TemplateResult } from "lit";
import type { Feature } from "../core/model";

type S = TemplateResult<2>;
let count = 0;
/** 160 x 96, `light` = where the glow sits */
const scene = (body: S, o: { wall?: string; floor?: string; glow?: string; x?: number; y?: number; r?: number; kind?: string } = {}) => {
  const id = `a${++count}`, { wall = "#6d3f1e", floor = "#46280f", glow = "#ffb765", x = 80, y = 30, r = 80, kind = "" } = o;
  return html`<svg class="art ${kind}" viewBox="0 0 160 96" preserveAspectRatio="xMidYMid slice" aria-hidden="true">${svg`
    <defs><radialGradient id=${id}><stop offset="0" stop-color=${glow}/><stop offset=".35" stop-color=${glow} stop-opacity=".55"/><stop offset="1" stop-color=${glow} stop-opacity="0"/></radialGradient></defs>
    <rect width="160" height="96" fill=${wall}/><rect y="78" width="160" height="18" fill=${floor}/><circle class="glow" cx=${x} cy=${y} r=${r} fill="url(#${id})"/>${body}`}</svg>`;
};
/** Light around a lamp. It falls off like a bell, so there is no circle to be seen. `fill` is for the shape that gets it. */
const soft = (color: string) => {
  const id = `h${++count}`;
  return { fill: `url(#${id})`, defs: svg`<defs><radialGradient id=${id}>${[1, .82, .5, .22, .06, 0].map((o, i) => svg`<stop offset=${i / 5} stop-color=${color} stop-opacity=${o}/>`)}</radialGradient></defs>` };
};
const D = "#2a170a"; // furniture
const N = { wall: "#1c1f33", floor: "#12131f", glow: "#ffb765" }; // outside at night

const phone = (x: number, y: number, inside: S, h = 56) => svg`<rect x=${x} y=${y} width="32" height=${h} rx="5" fill="#120c08"/><rect x=${x + 2} y=${y + 2} width="28" height=${h - 4} rx="3.5" fill="#f2e6d3"/>${inside}`;

export const featureArt: Record<Feature, () => TemplateResult> = {
  motion: () => scene(svg`<path d="M104 24h30v54h-30z" fill=${D}/><circle cx="109" cy="52" r="1.6" fill="#ffcf8d"/><path d="M52 0v10" stroke=${D} stroke-width="1.6"/><path d="M41 19a11 9 0 0 1 22 0z" fill=${D}/><ellipse cx="52" cy="19.6" rx="8" ry="1.7" fill="#fff6e2"/>
    <rect x="84" y="12" width="9" height="12" rx="3" fill="#efe2cc"/><circle cx="88.500" cy="18" r="2.200" fill="#8d7a60"/><g class="wave" fill="none" stroke="#ffdcae" stroke-width="1.800" stroke-linecap="round"><path d="M80 27a11 11 0 0 0 17 0"/><path d="M76 32a17 17 0 0 0 25 0"/></g>
    <path d="M26 78V56h3v22zM18 56h19v3H18z" fill=${D}/>`, { x: 52, y: 22, r: 74, kind: "m-motion" }),
  evening: () => {
    const lit = soft("#ffb765"), chair = (x: number, d: number) => svg`<path d="M${x} 58h3v24h-3zM${x + 11 * d} 70h3v12h-3z"/><rect x=${d > 0 ? x : x - 11} y="68" width="14" height="3.500" rx="1.500"/>`;
    return scene(svg`${lit.defs}<rect width="160" height="80" fill="#2b2b4a"/><path d="M0 80V52q40-12 80-5t80-6v39z" fill="#7a4038"/><path d="M0 80V62q50-9 90-2t70-5v25z" fill="#b8623a"/><path d="M0 80V71q46-7 84-2t76-3v14z" fill="#e0904f"/><path d="M0 13q40 22 80 12t80-8" fill="none" stroke="#120d14" stroke-width="1.400"/>
      ${[[12, 19], [36, 26], [60, 27.500], [84, 24], [108, 20], [132, 17.500], [154, 16.500]].map(([x, y], i) => svg`<g class="bulb" style="--i:${i}"><circle class="halo" cx=${x} cy=${y + 4} r="21" fill=${lit.fill}/><circle cx=${x} cy=${y + 4} r="3.200" fill="#fff1d6"/></g>`)}
      <g fill="#1a1013"><rect x="60" y="64" width="40" height="3.500" rx="1.700"/><path d="M78.500 66h3v16h-3zM70 80h20v2.500H70z"/>${chair(44, 1)}${chair(113, -1)}<path d="M77 64v-6h6v6z"/></g><circle class="halo" cx="80" cy="54" r="14" fill=${lit.fill}/><path d="M78.600 58q-1.200-4.500 1.700-7 2.700 2.500 1.400 7z" fill="#fff1d6"/>`, { floor: "#33201c", r: 1, kind: "m-choreo" });
  },
  follow: () => {
    const sun = soft("#fff3dc");
    return scene(svg`${sun.defs}<path class="arc" d="M18 70a62 54 0 0 1 124 0" fill="none" stroke="#efe2cc" stroke-width="1.600" stroke-dasharray="1 6" stroke-linecap="round" opacity=".6"/><g class="sun"><circle cx="80" cy="16" r="26" fill=${sun.fill} opacity=".6"/><circle cx="80" cy="16" r="8" fill="#fff3dc"/></g>
      <path d="M80 48v30M70 78h20" stroke=${D} stroke-width="2.400"/><path class="shade" d="M69 32h22l7 17H62z" fill="#ffcf8d"/><g fill=${D}><rect x="106" y="62" width="34" height="12" rx="4"/><rect x="108" y="50" width="30" height="16" rx="5"/><rect x="102" y="57" width="7" height="21" rx="3.500"/><rect x="137" y="57" width="7" height="21" rx="3.500"/></g>`, { wall: "#6a4326", x: 80, y: 44, r: 74, kind: "m-follow" });
  },
  wake: () => scene(svg`<g fill=${D}><rect x="22" y="58" width="84" height="16" rx="5"/><rect x="18" y="40" width="6" height="40" rx="3"/><rect x="103" y="52" width="5" height="28" rx="2.500"/></g><rect x="27" y="50" width="25" height="11" rx="5" fill="#efe2cc"/><path d="M56 60q5-10 18-10h20q10 0 10 10v3H56z" fill="#b87b46"/>
    <path d="M132 50v28M122 78h20" stroke=${D} stroke-width="2.400"/><path d="M122 32h20l6 18h-32z" fill="#ffdba6"/>`, { wall: "#7a4a2a", x: 132, y: 44, r: 86, glow: "#ffc98c", kind: "m-wake" }),
  timer: () => scene(svg`<rect x="20" y="22" width="74" height="42" rx="4" fill="#120c08"/><rect x="23" y="25" width="68" height="36" rx="2" fill="#3c5f78" class="tv"/><path d="M50 64h14v6H50zM40 70h34v3H40z" fill="#120c08"/><path d="M12 73h92v5H12z" fill=${D}/>
    <circle cx="128" cy="44" r="19" fill="#efe2cc"/><circle cx="128" cy="44" r="15" fill="#fffaf0"/><path d="M128 44V29a15 15 0 0 1 13 22.500z" fill="#ffb765"/><path class="hand" d="M128 44V32" stroke=${D} stroke-width="2.200" stroke-linecap="round"/><circle cx="128" cy="44" r="2" fill=${D}/>`, { wall: "#4b2d18", floor: "#301b0c", x: 57, y: 42, r: 66, glow: "#6fa3c4", kind: "m-timer" }),
  climate: () => scene(svg`<rect x="22" y="14" width="46" height="46" rx="3" fill="#efe2cc"/><rect x="26" y="18" width="38" height="38" fill="#9fc4d8"/><path d="M44 18h2v38h-2zM26 36h38v2H26z" fill="#efe2cc"/><path d="M92 78l3-18h20l3 18z" fill="#a9623a"/><path d="M105 60q-16-14-12-34 14 8 14 24 2-15 15-17 1 18-13 27z" fill="#5d7a47"/>
    <g fill="#bfe0ee" class="drops"><path d="M136 26q7 9 7 14a7 7 0 0 1-14 0q0-5 7-14z"/><path d="M149 48q4.500 6 4.500 9a4.500 4.500 0 0 1-9 0q0-3 4.500-9z"/></g>`, { wall: "#8a5a34", x: 45, y: 36, r: 70, glow: "#ffe2ba" }),
  simulation: () => scene(svg`<circle cx="136" cy="18" r="7" fill="#e6e2d6"/><path d="M38 40l42-26 42 26z" fill="#3a211d"/><path d="M44 40h72v42H44z" fill="#4a4036"/><g class="win"><rect x="52" y="48" width="14" height="12"/><rect x="73" y="48" width="14" height="12"/><rect x="94" y="48" width="14" height="12"/><rect x="52" y="66" width="14" height="10"/><rect x="94" y="66" width="14" height="10"/></g><path d="M74 66h12v16H74z" fill="#241c16"/>
    <path d="M18 82V60h3v22zM19.500 40q10 4 9 14 3 10-9 13-12-3-9-13-1-10 9-14z" fill="#1a251c"/>`, { ...N, x: 80, y: 60, r: 62, kind: "m-win" }),
  guard: () => scene(svg`<path d="M26 44l38-24 38 24z" fill="#3a211d"/><path d="M32 44h64v38H32z" fill="#4a4036"/><path d="M57 58h14v24H57z" fill="#241c16"/><rect x="40" y="52" width="10" height="10" fill="#241c16"/><rect x="78" y="52" width="10" height="10" fill="#241c16"/>
    ${phone(112, 22, svg`<rect x="116" y="32" width="24" height="15" rx="3" fill="#ffb765"/><path d="M119 37h12M119 41.500h17" stroke="#6d3f1e" stroke-width="1.800" stroke-linecap="round"/><path d="M128 54l9 3v6q0 7-9 10-9-3-9-10v-6z" fill="#7a5a3c"/><path d="M124 63l3 3 6-6" fill="none" stroke="#fff3dc" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>`, 58)}
    <g class="wave" fill="none" stroke="#ffdcae" stroke-width="1.800" stroke-linecap="round"><path d="M58 53a8 8 0 0 1 12 0"/><path d="M54 48.500a14 14 0 0 1 20 0"/></g>`, { ...N, x: 64, y: 58, r: 50 }),
  choreo: () => { const lit = soft("#ffb765"); return scene(svg`${lit.defs}${[22, 51, 80, 109, 138].map((x, i) => svg`<g class="bulb" style="--i:${i}"><path d="M${x} 0v${[20, 30, 14, 34, 22][i]}" stroke=${D} stroke-width="1.500"/><circle class="halo" cx=${x} cy=${[26, 36, 20, 40, 28][i]} r="27" fill=${lit.fill}/><circle cx=${x} cy=${[26, 36, 20, 40, 28][i]} r="6" fill="#fff1d6"/></g>`)}
    <g fill=${D}><rect x="44" y="62" width="72" height="14" rx="5"/><rect x="40" y="50" width="8" height="28" rx="4"/><rect x="112" y="50" width="8" height="28" rx="4"/><rect x="48" y="49" width="64" height="16" rx="5"/></g>`, { wall: "#42240f", floor: "#2b1608", r: 1, kind: "m-choreo" }); },
  guests: () => scene(svg`<rect x="22" y="46" width="42" height="32" rx="5" fill="#a9623a"/><path d="M35 46v-6q0-3 3-3h10q3 0 3 3v6h-3v-6H38v6z" fill=${D}/><path d="M30 46h3v32h-3zM53 46h3v32h-3z" fill="#7d4526"/>
    ${phone(92, 16, svg`<g fill="#2a170a"><path d="M98 26h8v8h-8zM110 26h8v8h-8zM98 38h8v8h-8zM110 38h3v3h-3zM115 41h3v5h-3zM110 43h3v3h-3zM108 30h1v1h-1z"/></g><g fill="#f2e6d3"><path d="M100.500 28.500h3v3h-3zM112.500 28.500h3v3h-3zM100.500 40.500h3v3h-3z"/></g><rect x="97" y="52" width="22" height="7" rx="3.500" fill="#ffb765"/><rect x="97" y="62" width="22" height="7" rx="3.500" fill="#cbb693"/>`, 60)}
    <path d="M136 50v28M128 78h16" stroke=${D} stroke-width="2.200"/><path d="M129 36h14l5 14h-24z" fill="#ffcf8d"/>`, { x: 136, y: 46, r: 74 }),
  camera: () => scene(svg`<path d="M112 26h30v52h-30z" fill=${D}/><circle cx="117" cy="53" r="1.6" fill="#ffcf8d"/><path d="M22 18h5v14h-5z" fill=${D}/><g transform="rotate(16 40 30)"><rect x="25" y="21" width="34" height="18" rx="7" fill="#efe2cc"/><circle cx="52" cy="30" r="5.500" fill="#2a170a"/><circle cx="53.500" cy="28.500" r="1.500" fill="#ffdcae"/></g>
    <g class="wave" fill="none" stroke="#ffdcae" stroke-width="1.800" stroke-linecap="round"><path d="M66 36a12 12 0 0 1-3 13"/><path d="M73 34a21 21 0 0 1-6 23"/></g>${phone(74, 30, svg`<rect x="79" y="39" width="22" height="30" rx="3" fill="#6d3f1e"/><circle cx="90" cy="49" r="4" fill="#ffcf8d"/><path d="M82 69q0-13 8-13t8 13z" fill="#ffcf8d"/>`, 48)}`, { x: 44, y: 30, r: 78 }),
  sound: () => scene(svg`${phone(64, 18, svg`<circle cx="80" cy="46" r="8" fill="#ffb765"/><path d="M80 40.500q4 0 4 5v3l1.500 2h-11l1.500-2v-3q0-5 4-5z" fill="#6d3f1e"/>`)}
    <g class="wave" fill="none" stroke="#ffdcae" stroke-width="2.400" stroke-linecap="round"><path d="M106 34a18 18 0 0 1 0 24M54 34a18 18 0 0 0 0 24"/><path d="M116 26a30 30 0 0 1 0 40M44 26a30 30 0 0 0 0 40"/></g>`, { x: 80, y: 46, r: 70 }),
};

export const wayArt = {
  self: () => scene(svg`<g fill="#efe2cc"><rect x="30" y="16" width="70" height="17" rx="8.500"/><rect x="30" y="39" width="70" height="17" rx="8.500"/><rect x="30" y="62" width="70" height="17" rx="8.500" opacity=".55"/></g><g fill="#6d3f1e"><circle cx="40" cy="24.500" r="4.500"/><circle cx="40" cy="47.500" r="4.500"/><circle cx="40" cy="70.500" r="4.500" opacity=".5"/><path d="M50 22.500h32v4H50zM50 45.500h24v4H50zM50 68.500h28v4H50z" opacity=".55"/></g>
    <path d="M38 24.500l1.600 1.700 3-3.200M38 47.500l1.600 1.700 3-3.200" fill="none" stroke="#fff" stroke-width="1.300" stroke-linecap="round"/><path d="M116 88V52q0-4 4-4t4 4v13l14 3q5 1 4 7l-3 13z" fill="#d9a06b"/>`, { x: 118, y: 46, r: 80 }),
  ai: () => scene(svg`<path d="M24 20h62q8 0 8 8v14q0 8-8 8H42L30 60V50h-6q-8 0-8-8V28q0-8 8-8z" fill="#efe2cc"/><path d="M28 30h50v3.500H28zM28 38h34v3.500H28z" fill="#6d3f1e" opacity=".55"/><path d="M78 56h52q8 0 8 8v10q0 8-8 8H78q-8 0-8-8V64q0-8 8-8z" fill="#ffb765"/>
    <g fill="#6d3f1e"><path d="M88 60.500l2.200 6.300 6.300 2.200-6.300 2.200L88 77.500l-2.200-6.300-6.300-2.200 6.300-2.200z"/><path d="M103 65h26v3.500h-26zM103 71.500h16V75h-16z" opacity=".6"/></g>`, { x: 104, y: 60, r: 80 }),
};

/** Home Assistant with its sidebar. `on`: TARS is what it opens with. The entries glide to their new places, and the bar folds in. */
export const frontArt = (on: boolean, t: (key: "front.pic.overview" | "front.pic.activity" | "front.pic.history" | "front.pic.hello") => string) => {
  const lit = soft("#ffb765"), row = (key: string, text: string, mark: S) => svg`<g class="entry ${key}"><g fill="#6b6f75">${mark}</g><text x="64" y="50.500">${text}</text></g>`;
  const house = svg`<path d="M46 46.500l6-5.500 6 5.500v6.500h-4v-4h-4v4h-4z"/>`;
  return html`<svg class="art a-front ${on ? "on" : ""}" viewBox="0 0 320 184" preserveAspectRatio="xMidYMid slice" aria-hidden="true">${svg`${lit.defs}
    <defs><clipPath id="a-front-page"><rect x="34" y="20" width="252" height="146" rx="11"/></clipPath></defs>
    <rect width="320" height="184" fill="#3a2516"/><circle class="halo" cx="230" cy="80" r="150" fill=${lit.fill}/>
    <g clip-path="url(#a-front-page)"><rect x="34" y="20" width="252" height="146" fill="#f3f3f2"/>
      <g class="theirs"><rect x="132" y="34" width="52" height="7" rx="3.500" fill="#b9bdc2"/>${[0, 1, 2, 3, 4, 5].map((i) => svg`<rect x=${132 + (i % 3) * 48} y=${52 + Math.floor(i / 3) * 48} width="42" height="42" rx="6" fill="#fff" stroke="#dcdfe2"/><circle cx=${143 + (i % 3) * 48} cy=${64 + Math.floor(i / 3) * 48} r="5" fill="#d3d7db"/><rect x=${138 + (i % 3) * 48} y=${80 + Math.floor(i / 3) * 48} width="24" height="4" rx="2" fill="#d3d7db"/>`)}</g>
      <g class="ours"><rect x="60" y="20" width="226" height="146" fill="#1b1a18"/><circle class="halo" cx="236" cy="40" r="120" fill=${lit.fill} opacity=".75"/><text class="hello" x="78" y="64">${t("front.pic.hello")}</text>
        ${[["#a4683a", 134], ["#8d5a34", 86], ["#77706a", 156]].map(([color, width], i) => svg`<g class="tile" style="--i:${i}"><rect x="78" y=${82 + i * 24} width="190" height="19" rx="6" fill="#35322d"/><rect x="78" y=${82 + i * 24} width=${width} height="19" rx="6" fill=${color}/><circle cx="89" cy=${91.5 + i * 24} r="4.500" fill="#ffdcae"/></g>`)}</g>
      <g class="edge"><rect x="-30" y="20" width="148" height="146" fill="#fff"/><path d="M118 20v146" stroke="#e3e5e7"/></g><rect class="here" x="39" y="36" width="74" height="20" rx="6" fill="#e2eff8"/>
      ${row("overview", t("front.pic.overview"), house)}${row("activity", t("front.pic.activity"), svg`<path d="M46 42h12v2H46zM46 46h12v2H46zM46 50h12v2H46z"/>`)}${row("history", t("front.pic.history"), svg`<path d="M46 52v-5h3v5zM50.500 52V41h3v11zM55 52v-7h3v7z"/>`)}${row("tars", "TARS", svg`<path class="mark" d="M46 46.500l6-5.500 6 5.500v6.500h-12z"/>`)}</g>`}</svg>`;
};

/** TARS looks around: a light wanders over the rooms */
export const lookArt = () => scene(svg`<g fill="#2a170a"><path d="M20 18h52v28H20zM76 18h64v28H76zM20 50h70v28H20zM94 50h46v28H94z" opacity=".55"/></g><g fill="none" stroke="#efe2cc" stroke-width="2"><path d="M20 18h120v60H20zM74 18v28M20 48h120M92 48v30"/></g><g class="lens"><circle cx="44" cy="32" r="13" fill="#ffdfae" opacity=".5"/><circle cx="44" cy="32" r="13" fill="none" stroke="#fff3dc" stroke-width="3"/><path d="M53.500 41.500l10 10" stroke="#fff3dc" stroke-width="4" stroke-linecap="round"/></g>`, { x: 80, y: 48, r: 90, kind: "m-look" });

/** Somebody sleeps, and next door there is light. A door keeps it out, without one it falls on the bed, and at rest it is
 *  dark next door as well, with a night light for whoever passes by. */
export const nextDoorArt = (state: "door" | "open" | "rest") => {
  const lamp = soft("#ffb765"), low = soft("#ff8a3c"), id = `n${++count}`;
  return html`<svg class="art next ${state}" viewBox="0 0 320 104" preserveAspectRatio="xMidYMid slice" aria-hidden="true">${svg`${lamp.defs}${low.defs}<defs><linearGradient id=${id} x1="1" x2="0"><stop offset="0" stop-color="#ffb765" stop-opacity=".6"/><stop offset="1" stop-color="#ffb765" stop-opacity="0"/></linearGradient><filter id="${id}b" x="-20%" y="-30%" width="140%" height="160%"><feGaussianBlur stdDeviation="7"/></filter><clipPath id="${id}c"><path d="M0 0h170v104H0z"/></clipPath></defs>
    <rect width="320" height="104" fill="#26222b"/><rect y="88" width="320" height="16" fill="#17141a"/>
    <rect x="22" y="16" width="34" height="32" rx="2" fill="#3a4263"/><circle cx="44" cy="27" r="5" fill="#e6e2d6"/><path d="M38 16h2v32h-2z" fill="#26222b"/>
    <g fill="#120d0a"><rect x="42" y="72" width="98" height="13" rx="4"/><rect x="38" y="54" width="6" height="38" rx="3"/><rect x="137" y="66" width="5" height="26" rx="2.500"/></g><rect x="47" y="64" width="26" height="11" rx="5" fill="#cdbfae"/><circle cx="66" cy="62" r="6.500" fill="#a9785a"/><path d="M74 74q3-12 20-13h30q12 1 12 13z" fill="#8a5b3a"/>
    <g class="full"><rect x="186" width="134" height="104" fill="#5b3a20"/><rect x="186" y="88" width="134" height="16" fill="#3a2412"/><circle cx="256" cy="34" r="92" fill=${lamp.fill} opacity=".8"/></g>
    <path d="M256 0v20" stroke="#120d0a" stroke-width="1.600"/><path class="shade" d="M243 34a13 13 0 0 1 26 0z"/>
    <g fill="#120d0a"><rect x="222" y="66" width="68" height="5" rx="2"/><path d="M230 70h4v22h-4zM278 70h4v22h-4z"/></g><path d="M250 66v-9h14v9z" fill="#a9623a"/>
    <g class="small"><circle cx="304" cy="84" r="30" fill=${low.fill} opacity=".75"/><rect x="301" y="80" width="6" height="8" rx="2" fill="#ffcf9e"/></g>
    <g class="beam" clip-path="url(#${id}c)"><path d="M182 26L40 54v40h142z" fill="url(#${id})" filter="url(#${id}b)"/></g>
    <path d="M170 0h16v28h-16zM170 88h16v16h-16z" fill="#120d0a"/><g class="leaf"><rect x="170" y="28" width="16" height="60" fill="#6d4a2e"/><circle cx="174" cy="60" r="1.800" fill="#ffcf8d"/></g>`}</svg>`;
};

/** A strip that shows several colours at once */
export const stripArt = () => {
  const id = `s${++count}`;
  return html`<svg class="art strip" viewBox="0 0 320 96" preserveAspectRatio="xMidYMid slice" aria-hidden="true">${svg`<defs><linearGradient id=${id}><stop offset="0" stop-color="#ff7a59"/><stop offset=".25" stop-color="#ffb765"/><stop offset=".5" stop-color="#e98bd0"/><stop offset=".75" stop-color="#8f8bff"/><stop offset="1" stop-color="#57b6ff"/></linearGradient><filter id="${id}b" x="-20%" y="-200%" width="140%" height="500%"><feGaussianBlur stdDeviation="16"/></filter></defs>
    <rect width="320" height="96" fill="#2a2320"/><rect y="78" width="320" height="18" fill="#1a1512"/><rect x="40" y="26" width="240" height="30" fill="url(#${id})" filter="url(#${id}b)" opacity=".95"/><rect x="40" y="46" width="240" height="6" rx="3" fill="url(#${id})"/><g fill="#120d0a"><rect x="84" y="62" width="152" height="18" rx="6"/><rect x="78" y="52" width="13" height="30" rx="5"/><rect x="229" y="52" width="13" height="30" rx="5"/></g>`}</svg>`;
};
/** Lamps one after the other, or all together */
export const syncArt = (together: boolean) => { const lit = soft("#ffb765"); return html`<svg class="art sync ${together ? "all" : ""}" viewBox="0 0 160 70" aria-hidden="true">${svg`${lit.defs}<rect width="160" height="70" fill="#33200f"/>${[20, 44, 68, 92, 116, 140].map((x, i) => svg`<g class="bulb" style="--i:${i}"><path d="M${x} 0v24" stroke="#1b0f06" stroke-width="1.500"/><circle class="halo" cx=${x} cy="32" r="24" fill=${lit.fill}/><circle cx=${x} cy="32" r="6" fill="#fff1d6" class="core"/></g>`)}`}</svg>`; };

/** A home without Hue: any lamp over any table */
export const plainArt = () => scene(svg`<path d="M80 0v22" stroke=${D} stroke-width="1.800"/><path d="M62 38a18 16 0 0 1 36 0z" fill=${D}/><ellipse cx="80" cy="39" rx="13" ry="2.400" fill="#fff6e2"/><path d="M42 64h76v4H42zM50 68h4v14h-4zM106 68h4v14h-4z" fill=${D}/><path d="M72 64v-7h10v7zM82 59h3v3h-3z" fill="#efe2cc"/>`, { x: 80, y: 42, r: 78 });

/** The bridge with its round button, `state`: waiting, pressed */
export const bridgeArt = (done: boolean) => html`<svg class="art bridge ${done ? "done" : ""}" viewBox="0 0 320 150" preserveAspectRatio="xMidYMid slice" aria-hidden="true">${svg`<rect width="320" height="150" fill="#3a2415"/><rect y="124" width="320" height="26" fill="#25160b"/><path d="M160 0v26" stroke="#8d7a60" stroke-width="4"/>
  <rect x="112" y="24" width="96" height="100" rx="18" fill="#f4efe6"/><rect x="112" y="24" width="96" height="100" rx="18" fill="none" stroke="#fff"/><g fill="#7fc4ff"><circle cx="138" cy="40" r="2.500"/><circle cx="160" cy="40" r="2.500"/><circle cx="182" cy="40" r="2.500"/></g>
  <circle class="ring" cx="160" cy="80" r="30" fill="none" stroke="#ffb765" stroke-width="4"/><circle cx="160" cy="80" r="24" fill="#e4dccd"/><circle cx="160" cy="80" r="24" fill="none" stroke="#cfc4b0" stroke-width="2"/>${done ? svg`<path d="M149 81l8 8 15-17" fill="none" stroke="#3f8f63" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/>` : svg`<circle cx="160" cy="80" r="5" fill="#b9ad97"/>`}`}</svg>`;

export const artStyle = css`
  .next { transition: opacity .3s; } .next .full, .next .beam, .next .small, .next .leaf { transition: opacity .9s, transform .8s cubic-bezier(.2, .8, .2, 1); } .next .shade { fill: #ffdba6; transition: fill .9s; } .next .leaf { transform-origin: 170px 0; }
  .next.door .beam, .next.door .small { opacity: 0; } .next.open .small, .next.open .leaf, .next.rest .leaf { opacity: 0; transform: none; } .next.open .leaf, .next.rest .leaf { transform: scaleX(.1); } .next.rest .full, .next.rest .beam { opacity: 0; } .next.rest .shade { fill: #3b322b; }
  .art { width: 100%; height: 100%; }
  .a-front text { font: 500 9.500px "Geist Variable", sans-serif; fill: #3c4043; } .a-front .hello { font-size: 17px; font-weight: 420; letter-spacing: -.03em; fill: #f2efe9; }
  .a-front .entry { transition: transform .9s cubic-bezier(.3, 1.2, .4, 1), opacity .5s; } .a-front .overview { transform: none; } .a-front .activity { transform: translateY(24px); } .a-front .history { transform: translateY(48px); } .a-front .tars { transform: translateY(72px); }
  .a-front.on .overview { transform: translateX(-70px); opacity: 0; } .a-front.on .tars { transform: none; transition-delay: .18s; } .a-front.on .tars .mark { fill: #e0813a; } .a-front:not(.on) .overview text { fill: #1a5f8a; }
  .a-front .edge { transition: transform .9s cubic-bezier(.2, .8, .2, 1); } .a-front .here { transition: width .9s cubic-bezier(.2, .8, .2, 1); } .a-front .entry text { transition: opacity .35s; } .a-front.on :is(.edge, .here, .entry text) { transition-delay: .3s; } .a-front.on .edge { transform: translateX(-58px); } .a-front.on .here { width: 26px; } .a-front.on .entry text { opacity: 0; }
  .a-front .ours { opacity: 0; transition: opacity .8s; } .a-front.on .ours { opacity: 1; transition-delay: .25s; } .a-front .tile { opacity: 0; transform: translateX(16px); transition: opacity .5s, transform .7s cubic-bezier(.2, .8, .2, 1); } .a-front.on .tile { opacity: 1; transform: none; transition-delay: calc(.55s + var(--i) * .12s); }
  .a-front > .halo { opacity: .25; transition: opacity 1.4s; } .a-front.on > .halo { opacity: .8; }
  .m-motion .wave path, .wave path { animation: wave 2.4s ease-in-out infinite; } .wave path + path { animation-delay: .3s; }
  @keyframes wave { 0%, 100% { opacity: .15; } 45% { opacity: 1; } }
  .m-wake .glow { animation: dawn 6s ease-in-out infinite alternate; } @keyframes dawn { from { opacity: .15; } to { opacity: 1; } }
  .m-follow .sun { transform-origin: 80px 70px; animation: sun 9s cubic-bezier(.45, 0, .55, 1) infinite alternate; } @keyframes sun { from { transform: rotate(-52deg); } to { transform: rotate(58deg); } }
  .m-follow .shade { animation: shade 9s ease-in-out infinite alternate; } @keyframes shade { from { fill: #ffe9c9; } 45% { fill: #fff6e6; } to { fill: #ff9f4d; } } .m-follow .glow { animation: calm 9s ease-in-out infinite alternate; } @keyframes calm { from, 45% { opacity: 1; } to { opacity: .55; } }
  .hand { transform-origin: 128px 44px; animation: turn 9s linear infinite; } @keyframes turn { to { transform: rotate(360deg); } }
  .win rect { fill: #241c16; animation: window 8s steps(1) infinite; } .win rect:nth-child(1), .win rect:nth-child(5) { animation-delay: -5s; } .win rect:nth-child(3) { animation-delay: -2.500s; }
  @keyframes window { 0%, 100% { fill: #ffc27a; } 55% { fill: #241c16; } }
  .halo { opacity: .8; } .m-choreo .bulb, .sync .bulb { animation: bulb 3.6s ease-out infinite; animation-delay: calc(var(--i) * .16s); }
  .sync.all .bulb { animation-delay: 0s; } @keyframes bulb { 0% { opacity: .12; } 12%, 70% { opacity: 1; } 90%, 100% { opacity: .12; } }
  .m-look .lens { animation: look 4s ease-in-out infinite; } @keyframes look { 0%, 100% { transform: none; } 25% { transform: translate(60px, 2px); } 50% { transform: translate(70px, 32px); } 75% { transform: translate(6px, 32px); } }
  .ring { transform-origin: 160px 80px; animation: ring 1.6s ease-out infinite; } @keyframes ring { 0% { transform: scale(.85); opacity: 1; } 100% { transform: scale(1.350); opacity: 0; } } .bridge.done .ring { animation: none; stroke: #7fd6a4; }
`;
