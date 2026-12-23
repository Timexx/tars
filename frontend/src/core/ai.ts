// The way through an AI without any connection: a text to copy over, and the answer to paste back.
import { suggest, type Inventory, type Settings } from "./model";

/** What people give to their AI. With `copy` it also gets the devices and learns how to answer. */
export function aiText(inv: Inventory, s: Settings, copy: boolean, address = ""): string {
  const de = s.language === "de";
  const how = copy
    ? `\n${de ? "Antworte zum Schluss nur mit diesem Block" : "At the end, answer with this block only"}:\ntars: 1\n${de ? "Raum" : "Room"} = id, id\nend\n\n${de ? "Meine Geräte" : "My devices"}:\n${inv.devices.map((d) => `${d.id} · ${d.name} · ${d.kind}`).join("\n")}`
    : `\n${de ? "Adresse" : "Address"}: ${address}`;
  return (de ? "Hilf mir, TARS für mein Zuhause einzurichten.\nFrag mich der Reihe nach, immer nur eine Sache: Räume, Geräte, Tagesablauf, Meldungen, Funktionen.\nMach Vorschläge aus dem, was du siehst. Schalte nichts und frag nie nach Passwörtern."
    : "Help me set up TARS for my home.\nAsk me one thing at a time: rooms, devices, daily routine, messages, features.\nMake suggestions from what you see. Switch nothing and never ask for passwords.") + how;
}
/** Reads the answer. Only rooms can come this way, never a yes to replacing something. Undefined if it is incomplete. */
export function readAnswer(inv: Inventory, now: Settings, text: string): Settings | undefined {
  const lines = text.trim().split("\n").map((l) => l.trim()).filter(Boolean);
  if (!/^tars:\s*1$/.test(lines[0] ?? "") || lines.at(-1) !== "end" || lines.length > 102) return undefined;
  const s = structuredClone(now), known = suggest(inv, s.language).rooms;
  s.rooms = []; for (const d of Object.values(s.devices)) delete d.room;
  for (const line of lines.slice(1, -1)) {
    const cut = line.indexOf("="), name = line.slice(0, cut).trim().slice(0, 80);
    if (cut < 0 || !name) return undefined;
    const same = known.find((r) => r.name === name && !s.rooms.some((x) => x.id === r.id)), id = same?.id ?? `r${s.rooms.length}`;
    s.rooms.push({ ...(same ?? { icon: "mdi:home-outline", ...(s.floors.length ? { floor: s.floors.at(-1)!.id } : {}) }), id, name, groups: same?.groups ?? [] });
    for (const x of line.slice(cut + 1).split(",").map((y) => y.trim())) if (Object.hasOwn(s.devices, x)) s.devices[x].room = id;
  }
  return s;
}
