// The bar of Home Assistant on the left. Where TARS is the start page it is folded in to its icons, so that the home has the
// room. Home Assistant remembers the bar on each device, so this happens once on each device: whoever unfolds it again keeps
// it that way. When TARS is no longer the start page, the bar is as wide as it was.
export interface Bar {
  /** docked: wide, auto: only icons, always_hidden: gone */
  dockedSidebar?: string;
  /** what everybody and what this person opens Home Assistant with. Missing until Home Assistant has told. */
  systemData?: { default_panel?: string | null } | null;
  userData?: { default_panel?: string | null } | null;
}
type Keeps = Pick<Storage, "getItem" | "setItem" | "removeItem">;
const KEY = "tars.sidebar", WIDE = "docked", ICONS = "auto";

/** How the bar should be from now on, or nothing when it stays as it is. */
export const foldBar = (bar: Bar, narrow: boolean, keeps: Keeps = localStorage): string | undefined => {
  // on a phone there is no bar, only a menu that slides in
  if (narrow || !bar.dockedSidebar || !bar.systemData || !bar.userData) return undefined;
  const ours = (bar.userData.default_panel || bar.systemData.default_panel) === "tars";
  try {
    const folded = keeps.getItem(KEY) !== null;
    if (ours === folded) return undefined;
    if (ours) { keeps.setItem(KEY, bar.dockedSidebar); return bar.dockedSidebar === WIDE ? ICONS : undefined; }
    const before = keeps.getItem(KEY);
    keeps.removeItem(KEY);
    return before === WIDE && bar.dockedSidebar === ICONS ? WIDE : undefined;
  } catch { return undefined; } // a browser that keeps nothing would fold it in again and again
};

/** Asked with every change Home Assistant hands over, does something twice in a lifetime. */
export const tendBar = (el: HTMLElement, bar: Bar | undefined, narrow: boolean) => {
  const dock = bar && foldBar(bar, narrow);
  // not in the middle of drawing: Home Assistant answers with a new `hass` at once
  if (dock) queueMicrotask(() => el.dispatchEvent(new CustomEvent("hass-dock-sidebar", { detail: { dock }, bubbles: true, composed: true })));
};
