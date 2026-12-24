// The entry of the remote, served to known phones only. `start` calls `mount`: so the neutral part never has to name
// the element. The element itself is in page.ts, the design preview uses it without this file.
import "./page";
import type { Lang } from "./words";

export function mount(fresh: boolean, lang: Lang) {
  const app = document.createElement("tars-guest");
  app.fresh = fresh;
  app.lang = lang;
  if ("mediaDevices" in navigator) app.scan = async () => (await import("./camera")).scan(lang);
  document.body.replaceChildren(app);
}
