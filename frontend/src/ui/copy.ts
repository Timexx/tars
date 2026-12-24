/** Puts a text on the clipboard. Many homes are opened without https, where browsers only know the old way. */
export async function copyText(text: string, root: ShadowRoot | HTMLElement): Promise<boolean> {
  try { await navigator.clipboard.writeText(text); return true; } catch { /* the old way */ }
  const back = root.querySelector<HTMLElement>(":focus"), field = document.createElement("textarea");
  field.value = text; field.readOnly = true; field.style.cssText = "position:fixed;top:0;left:0;width:1px;height:1px;opacity:0;font-size:16px";
  root.append(field); field.focus({ preventScroll: true }); field.setSelectionRange(0, text.length);
  let done = false;
  try { done = document.execCommand("copy"); } catch { done = false; }
  field.remove(); back?.focus({ preventScroll: true });
  return done;
}
