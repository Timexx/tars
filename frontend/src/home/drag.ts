// The gesture behind every tile that is its own slider: sideways changes, up and down still scrolls, a short touch is a tap.
export interface Dragging { move(share: number, x: number): void; end(share: number, x: number): void }

/** `share` is how far the finger moved, `x` where it is, both as a part of the width (-1..1 and 0..1). */
export function drag(e: PointerEvent, on: Dragging, from = 8) {
  if (e.button || !e.isPrimary) return;
  const el = e.currentTarget as HTMLElement, box = el.getBoundingClientRect(), x0 = e.clientX, y0 = e.clientY;
  let mine = false, last = e.clientX;
  const at = (x: number): [number, number] => [(x - x0) / box.width, Math.min(1, Math.max(0, (x - box.left) / box.width))];
  const move = (m: PointerEvent) => {
    if (m.pointerId !== e.pointerId) return;
    if (!mine) {
      if (Math.abs(m.clientY - y0) > 10 && Math.abs(m.clientY - y0) > Math.abs(m.clientX - x0)) return stop();
      if (Math.abs(m.clientX - x0) < from) return;
      mine = true; el.setPointerCapture(e.pointerId); el.classList.add("drags");
    }
    last = m.clientX; on.move(...at(last));
  };
  const stop = () => { removeEventListener("pointermove", move); removeEventListener("pointerup", up); removeEventListener("pointercancel", up); el.classList.remove("drags"); };
  const up = (u: PointerEvent) => {
    if (u.pointerId !== e.pointerId) return;
    stop();
    if (!mine) return;
    // the click that follows belongs to the gesture, it is no tap
    const swallow = (c: Event) => { c.stopPropagation(); c.preventDefault(); };
    el.addEventListener("click", swallow, { capture: true, once: true }); setTimeout(() => el.removeEventListener("click", swallow, { capture: true }), 60);
    on.end(...at(last));
  };
  addEventListener("pointermove", move); addEventListener("pointerup", up); addEventListener("pointercancel", up);
}
/** Arrow keys for the same thing. The answer is the step in percent, or nothing. */
export function stepOf(e: KeyboardEvent): number | undefined {
  const by = { ArrowLeft: -5, ArrowDown: -5, ArrowRight: 5, ArrowUp: 5, PageDown: -20, PageUp: 20, Home: -100, End: 100 }[e.key];
  if (by) e.preventDefault();
  return by;
}
