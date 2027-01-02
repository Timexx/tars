// An AI for the preview: it always suggests the same, for the invented home that is open.
import { dropRoom, nameOf, type Lang, type Settings } from "../src/core/model";
import { PARTS, leads, same, type Part, type Proposal, type SceneChange } from "../src/core/review";
import type { Store } from "../src/core/store";
import type { AiActions } from "../src/setup/ai";

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
let count = 0;

/** Guests have a room here already, open to the next one. Only their access is still off. */
export function spare(s: Settings) {
  const room = s.rooms.find((r) => /study|arbeits|gäste|guest/i.test(`${r.id} ${r.name}`)), next = s.rooms.find((r) => /living|wohn/i.test(`${r.id} ${r.name}`));
  if (room) Object.assign(s.options.guests, { rooms: [room.id], open: next ? { [room.id]: [next.id] } : {} });
}

/** What Home Assistant does with a proposal: it works out the whole, finds the parts it needs, and every other choice of them. */
export function laid(now: Settings, change: Record<Part, (s: Settings, taken: Part[]) => void>, scenes: SceneChange[] = []): Pick<Proposal, "settings" | "scenes" | "parts" | "seal" | "fewer"> {
  const lead = (parts: Part[]) => { const s = structuredClone(now); for (const p of PARTS) if (parts.includes(p)) change[p](s, parts); return s; };
  const whole = lead([...PARTS]); let parts: Part[] = [...PARTS];
  for (const p of PARTS) { const less = parts.filter((x) => x !== p); if (same(lead(less), whole) && !(p === "page" && scenes.length)) parts = less; }
  const choices = Array.from({ length: 2 ** parts.length - 1 }, (_, i) => parts.filter((_, k) => ((i + 1) >> k) & 1)).sort((a, b) => b.length - a.length);
  const [all, ...fewer] = choices.map((x) => { const settings = lead(x), mine = x.includes("page") ? scenes : []; return { parts: x, settings, scenes: mine, seal: JSON.stringify([settings, mine]) }; });
  return all ? { ...all, fewer } : { settings: now, parts, seal: JSON.stringify(now), fewer: [] };
}

export function proposed(store: Store, way: Proposal["way"], lang: Lang): Proposal {
  const de = lang === "de", now = store.s, lamps = store.inv.devices.filter((d) => d.kind === "light" && now.devices[d.id]?.room), from = now.devices[lamps[0]?.id]?.room;
  const taken = lamps.filter((d) => now.devices[d.id].room === from).slice(0, 2).map((d) => d.id), loose = store.inv.devices.find((d) => !now.devices[d.id]?.room);
  const gone = now.rooms.length > 4 ? now.rooms.find((r) => /upper_hall|landing|flur_oben/.test(r.id)) : undefined, nook = "reading_nook";
  const name = taken.map((id) => nameOf(now, store.inv.devices.find((d) => d.id === id)!));
  return { id: `p${++count}`, way, at: new Date().toISOString(),
    ...laid(now, {
      rooms: (s) => {
        if (taken.length) { s.rooms.push({ id: nook, name: de ? "Leseecke" : "Reading nook", icon: "mdi:sofa", floor: s.floors.at(-1)?.id, groups: [] }); for (const d of [...taken, ...(loose ? [loose.id] : [])]) s.devices[d] = { ...s.devices[d], room: nook }; for (const r of s.rooms) for (const g of r.groups) g.devices = g.devices.filter((d) => !taken.includes(d)); }
        if (gone) dropRoom(s, gone.id);
        const study = s.rooms.find((r) => /study|arbeits/i.test(`${r.id} ${r.name}`)); if (study) study.name = de ? "Lesezimmer" : "Library";
        if (loose) s.devices[loose.id] = { ...s.devices[loose.id], name: de ? "Leselicht" : "Reading light" };
      },
      day: (s) => {
        s.house.plan.work.waking += 30; s.house.plan.work.evening -= 45; if (!s.house.freeOwn) s.house.plan.free = { ...s.house.plan.work };
        s.house.modes.holiday = !s.house.modes.holiday; s.messages.quiet.from = 1290;
      },
      features: (s, parts) => {
        s.features.evening = true; s.features.guard = !s.features.guard; s.options.motion.minutes += 2; s.options.follow.lamps = lamps.slice(0, 3).map((d) => d.id);
        if (taken.length && parts.includes("rooms")) s.options.climate.rooms.push(nook);
        // whoever lets guests in wants the mode for guests as well: this changes along with it
        if (s.options.guests.rooms.length) { s.features.guests = true; s.house.modes.guests = true; }
        const kitchen = s.rooms.find((r) => /kitchen|kueche|küche/i.test(`${r.id} ${r.name}`))?.id;
        if (kitchen) s.options.motion.each = { ...s.options.motion.each, [kitchen]: { after: 60, lux: 80 } };
        s.options.evening.offAt = { work: 1380, free: 1470 };
        if (store.ai.whole) { const cam = store.inv.devices.find((d) => d.kind === "camera"); if (cam) { s.features.camera = true; s.options.camera.cameras = [{ id: cam.id, rooms: [] }]; } }
      },
      moments: (s) => {
        const here = from && s.rooms.some((r) => r.id === from) ? lamps.filter((d) => now.devices[d.id].room === from) : [], half = Math.ceil(here.length / 2);
        if (here.length < 2) return;
        const look = Object.fromEntries(here.map((d, i) => [d.id, i < half ? { bri: 18, kelvin: 2200 } : { off: true as const }]));
        s.features.choreo = true;
        s.options.choreo.moments.push({ id: "film_night", name: de ? "Filmabend" : "Film night", icon: "film", room: from!, plays: "button", tracks: [{ id: "g1", name: de ? "Unten" : "Below", lamps: here.slice(0, half).map((d) => d.id) }, { id: "g2", name: de ? "Oben" : "Above", lamps: here.slice(half).map((d) => d.id) }],
          on: [{ id: "s1", track: "g2", at: 0, len: 3000, to: "off" }, { id: "s2", track: "g1", at: 1500, len: 5000, to: "look" }], looks: { all: look } });
        const bath = s.rooms.find((r) => /bath|bad/i.test(`${r.id} ${r.name}`)), wet = lamps.filter((d) => now.devices[d.id].room === bath?.id);
        if (bath && wet.length) s.roomModes.push({ id: "long_bath", name: de ? "Langes Bad" : "Long bath", icon: "bath", room: bath.id, light: Object.fromEntries(wet.map((d) => [d.id, { bri: 20, kelvin: 2000 }])), candle: [], motion: "ignore", empty: 15 });
      },
      page: (s) => { s.look = { ...s.look, picture: s.look.picture === "sea" ? "forest" : "sea" }; },
    }, from ? [{ room: from, name: now.rooms.find((r) => r.id === from)?.name ?? "", new: [de ? "Vorlesen" : "Story time"], gone: [], light: [], names: [], top: de ? ["Vorlesen", "Gemütlich", "Hell"] : ["Story time", "Cosy", "Bright"], more: de ? ["Konzentriert"] : ["Focus"] }] : []),
    say: de ? `Ihr lest abends gern: ${name.join(" und ")} werden eure Leseecke. Morgens beginnt das Licht später, weil euer Wecker jetzt um kurz vor sieben klingelt.` : `You like to read in the evening: ${name.join(" and ")} become your reading nook. In the morning the light begins later, as your alarm now goes off shortly before seven.` };
}

/** A small one that is about nobody: it can be accepted on the home page right away. */
export function calm(store: Store, lang: Lang): Proposal {
  const de = lang === "de", none = () => {};
  return { id: `p${++count}`, way: "mcp", at: new Date().toISOString(), ...laid(store.s, {
    rooms: none, day: (s) => { s.messages.quiet.from = 1260; }, page: none,
    features: (s) => { const kitchen = s.rooms.find((r) => /kitchen|küche/i.test(`${r.id} ${r.name}`))?.id; if (kitchen) s.options.motion.each = { ...s.options.motion.each, [kitchen]: { after: 60 } }; },
    moments: (s) => { const m = s.options.choreo.moments[0]; if (m) m.name = de ? "Nach Hause kommen" : "Coming home"; },
  }), say: de ? "In der Küche geht das Licht schneller aus, und abends stören euch Meldungen ab 21 Uhr nicht mehr." : "The kitchen light goes off sooner, and from nine in the evening messages no longer disturb you." };
}

export function playAi(store: () => Store): AiActions {
  const comes = (way: Proposal["way"]) => store().hears(proposed(store(), way, store().s.language));
  return {
    address: "http://homeassistant.local:8123/api/mcp/tars",
    text: async (copy) => { await wait(200); const de = store().s.language === "de"; return `${de ? "Hilf mir, TARS für mein Zuhause einzurichten." : "Help me set up TARS for my home."}\n${copy ? store().inv.devices.map((d) => `${d.id} · ${d.name}`).join("\n") : ""}`; },
    open: async () => { await wait(900); store().hears(store().proposal, { ...store().ai, entrance: "open", ours: true }); window.setTimeout(() => { if (store().ai.entrance === "open") comes("mcp"); }, 6000); return true; },
    allow: async (whole) => { await wait(200); store().hears(store().proposal, { ...store().ai, whole }); return true; },
    close: async () => { await wait(300); store().hears(store().proposal, { ...store().ai, entrance: "closed", ours: false }); return true; },
    // "tars" anywhere in it is good enough here, "problem" shows what a wrong one looks like
    paste: async (text) => { await wait(400); const readable = /tars/i.test(text), ok = readable && !/problem/i.test(text); if (ok) comes("copy"); return { ok, readable, problems: ok ? [] : ['rooms[2].devices[0]: there is no device "abc", use the ids of the devices'] }; },
    accept: async (_id, parts, seal, label) => {
      await wait(500); const p = store().proposal, result = p && leads(p, parts); if (result?.seal !== seal) return "changed";
      store().hears(null); store().accepted(structuredClone(result.settings), label); return "ok";
    },
    decline: async () => { store().hears(null); return true; },
  };
}
