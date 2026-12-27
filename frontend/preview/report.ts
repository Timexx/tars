// The report of the invented home, in the shape Home Assistant makes it (custom_components/tars/report.py).
import type { Store } from "../src/core/store";

export function played({ inv, s }: Store): string {
  const many: Record<string, number> = {}, room = (id?: string) => { const at = s.rooms.findIndex((r) => r.id === id); return at < 0 ? null : `room ${at + 1}`; };
  const line = (d: (typeof inv.devices)[number]) => JSON.stringify({ id: `${d.kind} ${(many[d.kind] = (many[d.kind] ?? 0) + 1)}`, room: room(s.devices[d.id]?.room), from: d.hue ? "hue" : "zha", answers: true });
  return `{\n "report": 1,\n "running": true,\n "devices": [\n${inv.devices.map((d) => `  ${line(d)}`).join(",\n")}\n ],\n "features": ${JSON.stringify(Object.fromEntries(Object.entries(s.features).map(([f, on]) => [f, { on }])))},\n "mistakes": []\n}`;
}
