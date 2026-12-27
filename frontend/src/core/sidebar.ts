// The bar of Home Assistant on the left. Where TARS is the start page it is folded in to its icons, so that the home has the
// room. Home Assistant remembers the bar on each device, so this happens once on each device, whoever comes: whoever unfolds
// it again keeps it that way. When TARS is no longer the start page, for everybody or for the person for whom it was folded
// in, the bar is as wide as it was.
export interface Bar {
  /** docked: wide, auto: only icons, always_hidden: gone */
  dockedSidebar?: string;
  /** what everybody and what this person opens Home Assistant with. Missing until Home Assistant has told. */
  systemData?: { default_panel?: string | null } | null;
  userData?: { default_panel?: string | null } | null;
  /** who is looking */
  user?: { id?: string; is_admin?: boolean };
}
type Keeps = Pick<Storage, "getItem" | "setItem" | "removeItem">;
/** What a device keeps: how the bar was (empty: nothing to bring back), for whom it was folded, and whether TARS was everybody's start page. */
interface Kept { was: string; who?: string; all: boolean }
const KEY = "tars.sidebar", WIDE = "docked", ICONS = "auto";
// a plain word is what a device kept before: it says how the bar was, not for whom
const read = (kept: string): Kept => kept.startsWith("{") ? JSON.parse(kept) : { was: kept, all: true };

/** How the bar should be from now on, or nothing when it stays as it is. */
export const foldBar = (bar: Bar, narrow: boolean, keeps: Keeps = localStorage): string | undefined => {
  // on a phone there is no bar, only a menu that slides in
  if (narrow || !bar.dockedSidebar || !bar.systemData || !bar.userData) return undefined;
  const everybody = bar.systemData.default_panel === "tars", ours = (bar.userData.default_panel || bar.systemData.default_panel) === "tars", who = bar.user?.id;
  try {
    const text = keeps.getItem(KEY), kept = text === null ? null : read(text), keep = (k: Kept) => keeps.setItem(KEY, JSON.stringify(k));
    if (ours) {
      if (!kept) { keep({ was: bar.dockedSidebar, who, all: everybody }); return bar.dockedSidebar === WIDE ? ICONS : undefined; }
      if ((!kept.who && who) || (!kept.all && everybody)) keep({ ...kept, who: kept.who ?? who, all: kept.all || everybody });
      return undefined;
    }
    // somebody for whom TARS was not the start page here changes nothing, unless it is over for everybody
    if (!kept || !((who && kept.who === who) || (kept.all && !everybody))) return undefined;
    // still everybody's start page: this device has had its turn, the next one who has TARS finds the bar as it is
    if (everybody) keep({ was: "", all: true }); else keeps.removeItem(KEY);
    return kept.was === WIDE && bar.dockedSidebar === ICONS ? WIDE : undefined;
  } catch { return undefined; } // a browser that keeps nothing would fold it in again and again
};

/** Asked with every change Home Assistant hands over, seldom does something. */
export const tendBar = (el: HTMLElement, bar: Bar | undefined, narrow: boolean) => {
  const dock = bar && foldBar(bar, narrow);
  // not in the middle of drawing: Home Assistant answers with a new `hass` at once
  if (dock) queueMicrotask(() => el.dispatchEvent(new CustomEvent("hass-dock-sidebar", { detail: { dock }, bubbles: true, composed: true })));
};
