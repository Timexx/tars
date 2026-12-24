// An AI for the preview: it always suggests the same, for the invented home that is open.
import { nameOf, type Lang, type Settings } from "../src/core/model";
import { PARTS, review, shows, type Proposal } from "../src/core/review";
import type { Store } from "../src/core/store";
import type { AiActions } from "../src/setup/ai";

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
let count = 0;

export function proposed(store: Store, way: Proposal["way"], lang: Lang): Proposal {
  const de = lang === "de", s: Settings = structuredClone(store.s), lamps = store.inv.devices.filter((d) => d.kind === "light" && s.devices[d.id]?.room), from = s.devices[lamps[0]?.id]?.room;
  const taken = lamps.filter((d) => s.devices[d.id].room === from).slice(0, 2).map((d) => d.id), loose = store.inv.devices.find((d) => !s.devices[d.id]?.room), gone = s.rooms.length > 4 ? s.rooms.findIndex((r) => /upper_hall|landing|flur_oben/.test(r.id)) : -1;
  if (taken.length) { s.rooms.push({ id: "reading_nook", name: de ? "Leseecke" : "Reading nook", icon: "mdi:sofa", floor: s.floors.at(-1)?.id, groups: [] }); for (const d of [...taken, ...(loose ? [loose.id] : [])]) s.devices[d] = { ...s.devices[d], room: "reading_nook" }; for (const r of s.rooms) for (const g of r.groups) g.devices = g.devices.filter((d) => !taken.includes(d)); }
  if (gone >= 0) { const [r] = s.rooms.splice(gone, 1); for (const p of Object.values(s.devices)) if (p.room === r.id) delete p.room; for (const l of [s.options.motion.rooms, s.options.motion.dark, s.options.climate.rooms]) if (l.includes(r.id)) l.splice(l.indexOf(r.id), 1); }
  const study = s.rooms.find((r) => /study|arbeits/i.test(`${r.id} ${r.name}`)); if (study) study.name = de ? "Lesezimmer" : "Library";
  s.features.evening = true;
  if (loose) s.devices[loose.id].name = de ? "Leselicht" : "Reading light";
  s.house.plan.work.waking += 30; s.house.plan.work.evening -= 45; if (!s.house.freeOwn) s.house.plan.free = { ...s.house.plan.work };
  s.house.modes.holiday = !s.house.modes.holiday; s.messages.quiet.from = 1290;
  s.features.guard = !s.features.guard; s.options.motion.minutes += 2; s.options.follow.lamps = lamps.slice(0, 3).map((d) => d.id);
  const r = review(store.inv, store.s, s), name = taken.map((id) => nameOf(s, store.inv.devices.find((d) => d.id === id)!));
  return { id: `p${++count}`, way, at: new Date().toISOString(), settings: s, parts: PARTS.filter((p) => shows(r, p)),
    say: de ? `Ihr lest abends gern: ${name.join(" und ")} werden eure Leseecke. Morgens beginnt das Licht später, weil euer Wecker jetzt um kurz vor sieben klingelt.` : `You like to read in the evening: ${name.join(" and ")} become your reading nook. In the morning the light begins later, as your alarm now goes off shortly before seven.` };
}

export function playAi(store: () => Store): AiActions {
  const comes = (way: Proposal["way"]) => store().hears(proposed(store(), way, store().s.language));
  return {
    address: "http://homeassistant.local:8123/api/mcp/tars",
    text: async (copy) => { await wait(200); const de = store().s.language === "de"; return `${de ? "Hilf mir, TARS für mein Zuhause einzurichten." : "Help me set up TARS for my home."}\n${copy ? store().inv.devices.map((d) => `${d.id} · ${d.name}`).join("\n") : ""}`; },
    open: async () => { await wait(900); store().hears(store().proposal, { entrance: "open", ours: true }); window.setTimeout(() => { if (store().ai.entrance === "open") comes("mcp"); }, 6000); return true; },
    close: async () => { await wait(300); store().hears(store().proposal, { entrance: "closed", ours: false }); return true; },
    // "tars" anywhere in it is good enough here, "problem" shows what a wrong one looks like
    paste: async (text) => { await wait(400); const readable = /tars/i.test(text), ok = readable && !/problem/i.test(text); if (ok) comes("copy"); return { ok, readable, problems: ok ? [] : ['rooms[2].devices[0]: there is no device "abc", use the ids of the devices'] }; },
    accept: async (_id, parts, label) => {
      await wait(500); const s = structuredClone(store().s), p = store().proposal?.settings; if (!p) return "changed";
      if (parts.includes("rooms")) Object.assign(s, { rooms: p.rooms, devices: p.devices }); if (parts.includes("day")) Object.assign(s, { house: p.house, messages: p.messages }); if (parts.includes("features")) Object.assign(s, { features: p.features, options: p.options });
      store().hears(null); store().accepted(s, label); return "ok";
    },
    decline: async () => { store().hears(null); return true; },
  };
}
