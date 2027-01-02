// A proposal of an AI in a few words, for the home page. Made from the same comparison as the whole page about it, so that
// nothing is left out: every block that changes something has a line, and every kind of change in it is named.
import type { Key, Say } from "./texts";
import { PARTS, shows, type Part, type Review } from "./review";

export interface Line { part: Part; text: string }
const uniq = (list: string[]) => [...new Set(list.filter(Boolean))];

export function brief(r: Review, room: (id: string) => string | undefined, t: Say): Line[] {
  const gone = (name: string) => t("offer.gone", name), many = (n: number, one: Key, more: Key) => (n ? [n === 1 ? t(one) : t(more, n)] : []);
  const fine = (key: string) => (key.startsWith("house.curve") ? t("review.day.light") : key.startsWith("house.up") ? t("offer.up") : key.startsWith("messages.") ? t("offer.messages") : t(`fine.${key}` as Key));
  const words: Record<Part, () => string[]> = {
    rooms: () => {
      const { changed, gone: away, order, guests, ...rest } = r.rooms, moved = new Set(changed.flatMap((c) => c.came.map((d) => d.id)));
      const others = new Set([...rest.names, ...rest.homeless].map((x) => x.id).concat(rest.lamps, rest.sockets, rest.hidden, rest.shown, rest.places).filter((id) => !moved.has(id)));
      return [...changed.map((c) => c.room.name), ...away.map((x) => gone(x.name)), ...many(others.size, "offer.device", "offer.devices"), ...(order ? [t("offer.order")] : []), ...(guests.length ? [t("offer.reach")] : [])];
    },
    day: () => [...(r.day.plans.length ? [t("offer.times")] : []), ...(r.day.days ? [t("house.freedays")] : []), ...(r.day.quiet ? [t("review.quiet")] : []), ...r.day.modes.map((m) => t(`mode.${m.mode}`)), ...r.day.finer.map((d) => fine(d.key))],
    features: () => r.features.map((f) => (f.on === undefined ? t(`feature.${f.feature}`) : t(f.on ? "offer.on" : "offer.off", t(`feature.${f.feature}`)))),
    moments: () => [...r.moments.moments, ...r.moments.modes].map((c) => (c.is ? c.is.name : gone(c.was!.name))),
    page: () => [...r.page.finer.map((d) => fine(d.key)), ...r.page.scenes.map((s) => t("offer.scenes", room(s.room) ?? s.name))],
  };
  return PARTS.filter((part) => shows(r, part)).map((part) => ({ part, text: uniq(words[part]()).join(", ") }));
}
/** Whether it is about people, guests or cameras, or about something this page can't show. Then nobody says yes before having read it. */
export const careful = (r: Review) => r.unseen.length > 0 || r.rooms.guests.length > 0 || r.features.some((f) => f.feature === "camera" || f.feature === "guests") || r.day.finer.some((d) => d.key.startsWith("messages."));
