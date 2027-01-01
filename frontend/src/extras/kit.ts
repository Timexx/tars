// What an extra is given to draw with. These names are a promise, see docs/extras.md: there can be more, never fewer.
import { css, html, nothing, svg, unsafeCSS, type TemplateResult } from "lit";
import { ref } from "lit/directives/ref.js";
import { repeat } from "lit/directives/repeat.js";
import { icon } from "../ui/icons";
import { base, looks } from "../ui/style";

/** `mdi:…` as Home Assistant draws it. Without Home Assistant, as in the preview, a neutral sign. */
export const mdi = (name: string, size = 22) => (customElements.get("ha-icon") ? html`<ha-icon .icon=${name} style="--mdc-icon-size:${size}px;width:${size}px;height:${size}px;display:inline-flex" aria-hidden="true"></ha-icon>` : icon(OWN[name] ?? "addon", size));
const OWN: Record<string, Parameters<typeof icon>[0]> = { "mdi:trash-can-outline": "trash", "mdi:bell-outline": "bell", "mdi:check": "check", "mdi:clock-outline": "clock", "mdi:flower-outline": "moment", "mdi:watering-can-outline": "air", "mdi:lightbulb-outline": "bulb" };

type Press = (e: Event) => unknown;
interface Card { icon?: string; title: unknown; sub?: unknown; on?: boolean; press?: Press; button?: { text: string; icon?: string; press: Press } }
interface Button { text: string; icon?: string; press?: Press; main?: boolean; off?: boolean; href?: string }
interface Choice<T> { title?: string; options: { value: T; name: string }[]; value: T; press(value: T): unknown }
interface Toggle { icon?: string; title: unknown; sub?: unknown; on: boolean; press: Press }

const words = (title: unknown, sub: unknown) => html`<span class="tars-t"><b>${title}</b>${sub ? html`<small>${sub}</small>` : nothing}</span>`;
const ui = {
  /** one card, like those of TARS. `press`: the whole card is a button. `button`: one of its own on the right */
  card({ icon: sign = "mdi:puzzle-outline", title, sub, on, press, button }: Card): TemplateResult {
    const inside = html`<span class="tars-disc ${on ? "tars-on" : ""}">${mdi(sign)}</span>${words(title, sub)}`;
    return html`<div class="tars-own ${on ? "tars-lit" : ""}">${press ? html`<button class="tars-in" @click=${press}>${inside}</button>` : html`<span class="tars-in">${inside}</span>`}${button ? html`<button class="tars-btn tars-small" @click=${button.press}>${button.icon ? mdi(button.icon, 17) : nothing}${button.text}</button>` : nothing}</div>`;
  },
  /** an empty card, for whatever is drawn in it. `press`: the whole card is a button */
  box: (content: unknown, { press, label }: { press?: Press; label?: string } = {}): TemplateResult => (press ? html`<button class="tars-box" aria-label=${label || nothing} @click=${press}>${content}</button>` : html`<div class="tars-box">${content}</div>`),
  /** `href`: leads to another page, beside TARS */
  button({ text, icon: sign, press, main, off, href }: Button): TemplateResult {
    const inside = html`${sign ? mdi(sign, 18) : nothing}${text}`, look = `tars-btn ${main ? "tars-pri" : ""}`;
    return href && !off ? html`<a class=${look} href=${href} target="_blank" rel="noopener noreferrer" @click=${press}>${inside}</a>` : html`<button class=${look} ?disabled=${!!off} @click=${press}>${inside}</button>`;
  },
  /** one of a few, side by side */
  choice: <T,>({ title, options, value, press }: Choice<T>): TemplateResult => html`<div class="tars-seg" role="radiogroup" aria-label=${title || nothing}>${options.map((o) => html`<button role="radio" aria-checked=${o.value === value} @click=${() => press(o.value)}>${o.name}</button>`)}</div>`,
  /** a word or two about how it is. `how`: "good", "look" or nothing */
  tag: (text: unknown, how = ""): TemplateResult => html`<span class="tars-pill ${how === "good" ? "tars-green" : how === "look" ? "tars-amber" : ""}">${text}</span>`,
  toggle: ({ icon: sign, title, sub, on, press }: Toggle): TemplateResult => html`<button class="tars-r" role="switch" aria-checked=${on} @click=${press}>${sign ? html`<span class="tars-disc ${on ? "tars-on" : ""}">${mdi(sign)}</span>` : nothing}${words(title, sub)}<i class="tars-sw"></i></button>`,
  /** a small heading with something below it */
  section: (title: string, content: unknown): TemplateResult => html`<section class="tars-part"><h2 class="tars-lab">${title}</h2>${content}</section>`,
};
export const kit = Object.freeze({ api: 1, html, svg, css, nothing, repeat, ref, icon: mdi, ui: Object.freeze(ui) });
const own = css`
  .own { display: flex; align-items: center; gap: 10px; min-height: 68px; height: 100%; border-radius: 22px; background: var(--card); box-shadow: var(--edge); padding: 10px 14px 10px 12px; transition: background-color .4s; } .lit { background: linear-gradient(110deg, rgba(255, 183, 101, .22), rgba(255, 170, 90, .08)); }
  .box { height: 100%; border-radius: 22px; background: var(--card); box-shadow: var(--edge); padding: 14px 16px; } button.box { display: block; width: 100%; transition: transform .5s var(--spring); } button.box:active { transform: scale(.985); transition-duration: .12s; } a.btn { text-decoration: none; color: inherit; } a.btn.pri { color: var(--ink); }
  .in { flex: 1; min-width: 0; display: flex; align-items: center; gap: 12px; align-self: stretch; text-align: left; border-radius: 14px; } .own .t { flex: 1; min-width: 0; line-height: 1.3; } .own b { display: block; font-weight: 500; overflow-wrap: anywhere; } .own small { display: block; margin-top: 2px; font-size: 13.5px; color: var(--dim); text-wrap: pretty; overflow-wrap: anywhere; } .own .btn { background: rgba(255, 255, 255, .1); white-space: nowrap; gap: 7px; width: auto; }
  .part { display: grid; gap: 12px; } button.in { transition: transform .5s var(--spring); } button.in:active { transform: scale(.985); transition-duration: .12s; }
`;
/** Names of TARS begin with "tars-" in here: an extra can call its own parts what it likes, and no update of TARS can ever
 *  change how they look. */
export const named = (rules: string) => rules.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\.([a-zA-Z][\w-]*)/g, ".tars-$1");
export const kitStyle = [base, unsafeCSS(named(looks.cssText + own.cssText))];
