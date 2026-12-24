// Small things both elements of the guest pages use: a tap in the hand, holding a button down, the card for the Wi-Fi.
import { css, html, nothing } from "lit";
import { icon } from "../ui/icons";
import { haptic } from "../ui/motion";
import type { words } from "./words";

/** A small tap: the browser of a phone that can, and the app of Home Assistant when hosts help. */
export function buzz(from: EventTarget) {
  navigator.vibrate?.(8);
  haptic(from, "light");
}

/** A button that goes on while it is held. A plain tap, the keyboard and screen readers come as a click. */
export class Held {
  private wait = 0;
  private repeat = 0;
  private went = false;
  /** bind with @pointerdown, and `end` with @pointerup, @pointercancel and @pointerleave */
  down(e: PointerEvent, act: () => void) {
    if (e.button) return;
    this.end();
    this.went = false;
    this.wait = window.setTimeout(() => {
      this.repeat = window.setInterval(() => { this.went = true; act(); }, 160);
    }, 320);
  }
  end = () => { clearTimeout(this.wait); clearInterval(this.repeat); };
  click(act: () => void) {
    // the click at the end of holding is not one more step
    if (this.went) this.went = false; else act();
  }
}

export async function copy(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

/** Name and password, to be read, selected or copied. */
export function wifiCard(t: ReturnType<typeof words>, wifi: { name: string; password: string }, copied: boolean, done: () => void) {
  return html`<div class="card wifi">
    <dl><div><dt>${t("wifi.name")}</dt><dd>${wifi.name}</dd></div>${wifi.password ? html`<div><dt>${t("wifi.password")}</dt><dd class="secret">${wifi.password}</dd></div>` : nothing}</dl>
    ${wifi.password ? html`<button class="btn" @click=${async (e: Event) => { buzz(e.currentTarget!); if (await copy(wifi.password)) done(); }}>${icon(copied ? "check" : "copy", 20)}<span aria-live="polite">${t(copied ? "wifi.copied" : "wifi.copy")}</span></button>` : nothing}
  </div>`;
}
export const wifiStyles = css`
  .wifi { display: grid; gap: 14px; } .wifi dl { margin: 0; display: grid; gap: 10px; } .wifi dt { font-size: 14px; color: var(--dim); } .wifi dd { margin: 0; font-size: 20px; overflow-wrap: anywhere; user-select: all; -webkit-user-select: all; }
  .wifi .secret { font-family: ui-monospace, "SF Mono", Menlo, monospace; font-size: 18px; }
`;
