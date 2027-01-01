// One card. It is only there when it is needed: a part that returns nothing takes no room.
const WORDS = {
  en: { out: "Put the bins out", soon: "They are picked up tomorrow", done: "Is outside", thanks: "The bins are outside", told: "TARS has noted that" },
  de: { out: "Tonne rausstellen", soon: "Morgen wird sie geholt", done: "Steht draußen", thanks: "Die Tonne steht draußen", told: "TARS hat es sich gemerkt" },
};
const day = (date) => date.toLocaleDateString("sv"); // 2026-06-11

export default ({ nothing, ui }) => ({
  overview(x) {
    const w = WORDS[x.language], entity = x.settings.pickup;
    const when = new Date(x.states[entity]?.attributes?.start_time ?? x.state(entity)), tomorrow = new Date(x.now.getTime() + 86_400_000);
    if (Number.isNaN(when.getTime()) || day(when) !== day(tomorrow)) return nothing;

    // what was said on one screen is known on every other one
    if (x.memory.get("out") === day(when)) return ui.card({ icon: "mdi:check", title: w.thanks });
    return ui.card({
      icon: "mdi:trash-can-outline", on: true, title: w.out, sub: w.soon,
      button: {
        text: w.done,
        press: async () => { await x.memory.set("out", day(when)); x.told(w.told, () => x.memory.set("out", null)); },
      },
    });
  },
});
