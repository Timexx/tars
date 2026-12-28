// Invented cameras for the played home, and the server's side of them: what `tars/camera` sends and what can be asked.
// Every picture is drawn here, there is no photo. ?cameras=empty|many|one|none|viewer shows the other ways it can look.
import type { Camera, Cameras, Export, Outlook, Report, Take } from "../src/core/camera";
import type { Home } from "../src/core/home";
import type { States } from "../src/core/live";
import type { Inventory, Lang } from "../src/core/model";

export type Wish = "" | "empty" | "many" | "one" | "none" | "viewer";

// ------------------------------------------------------------------ the pictures

type Scene = "hallway" | "terrace" | "room";
/** A surface, a light on it, or the whole background from top to bottom */
type Shape = [d: string, fill: string] | { glow: [x: number, y: number, r: number, color: string] } | { sky: [top: string, bottom: string] };
const box = (x: number, y: number, w: number, h: number) => `M${x} ${y}h${w}v${h}h${-w}Z`;
const dot = (x: number, y: number, r: number) => `M${x - r} ${y}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0Z`;
const SCENES: Record<Scene, Shape[]> = {
  hallway: [
    { sky: ["#3b352f", "#2a2521"] },
    [box(70, 22, 180, 104), "#574e45"],
    ["M0 0L70 22V126L0 164Z", "#46403a"], ["M320 0L250 22V126L320 164Z", "#423c36"],
    ["M0 180V164L70 126H250L320 164V180Z", "#4a3b2e"],
    ["M96 126L60 180H63L99 126ZM150 126L140 180H143L153 126ZM204 126L220 180H223L207 126ZM246 140L300 180H304L249 140Z", "#3a2e24"],
    [box(131, 40, 54, 86), "#2f2620"], [box(135, 44, 46, 82), "#735439"], [box(141, 52, 34, 26), "#664930"], [box(141, 86, 34, 32), "#664930"], [dot(173, 86, 2.6), "#d9b98a"],
    [box(84, 46, 28, 38), "#2c2723"], [box(87, 49, 22, 32), "#8d8474"],
    [box(197, 100, 46, 26), "#382c22"], [box(201, 105, 17, 2), "#8d7258"], [box(222, 105, 17, 2), "#8d7258"], ["M210 100c-7-6-5-17 2-19c7 2 9 13 2 19Z", "#6d8a82"],
    { glow: [222, 66, 62, "rgba(255,186,112,.36)"] }, ["M214 62l4-12h10l4 12Z", "#ffd9a8"], [box(222, 62, 2, 20), "#2c2723"],
  ],
  terrace: [
    { sky: ["#1a2240", "#3f3a58"] },
    [dot(262, 30, 9), "#e9e3cf"], [dot(258, 27, 8), "#20294a"],
    ["M0 128V96q16-16 34-3q14-22 42-6q20-20 44 0q18-12 34 2q22-22 50-2q16-14 38 0q22-18 44 2q18-10 34 4V128Z", "#1d2a24"],
    [box(0, 126, 320, 54), "#4b3b2f"], ["M0 138h320v2H0ZM0 154h320v2H0ZM0 171h320v2H0Z", "#392c23"],
    ["M206 112h64v5h-64ZM214 117h4v34h-4ZM258 117h4v34h-4Z", "#221d1a"], [box(232, 101, 9, 11), "#8c5f45"],
    ["M42 96h5v56h-5ZM42 122h40v6H42ZM77 128h5v24h-5Z", "#231e1b"],
    ["M0 34Q80 66 160 42T320 40V42Q240 46 160 44T0 36Z", "#141a2e"],
    { glow: [40, 50, 22, "rgba(255,190,110,.55)"] }, { glow: [100, 56, 22, "rgba(255,190,110,.55)"] }, { glow: [160, 44, 22, "rgba(255,190,110,.55)"] }, { glow: [220, 36, 22, "rgba(255,190,110,.55)"] }, { glow: [282, 40, 22, "rgba(255,190,110,.55)"] },
    [dot(40, 50, 2.6) + dot(100, 56, 2.6) + dot(160, 44, 2.6) + dot(220, 36, 2.6) + dot(282, 40, 2.6), "#ffdfae"],
  ],
  room: [
    { sky: ["#39343a", "#2b272b"] },
    [box(0, 128, 320, 52), "#43352c"],
    [box(28, 30, 76, 64), "#171b2c"], [box(65, 30, 3, 64), "#4d464c"], [box(28, 61, 76, 3), "#4d464c"], [dot(88, 45, 4), "#d9d6c6"],
    ["M150 92q0-12 12-12h96q12 0 12 12v10h-120Z", "#5d5566"], [box(142, 100, 136, 30), "#6a6175"], [box(150, 130, 6, 8), "#2a241f"], [box(264, 130, 6, 8), "#2a241f"],
    [box(292, 108, 18, 26), "#8c5f45"], ["M301 108c-18-10-16-30 0-42c16 12 18 32 0 42Z", "#3f6a4f"],
    { glow: [128, 66, 70, "rgba(255,186,112,.3)"] }, ["M118 70l5-14h11l5 14Z", "#ffd9a8"], [box(127, 70, 3, 60), "#24201d"],
  ],
};
/** Somebody walking through. `x` from 0 to 1. */
function person(x: number): Shape[] {
  const at = Math.round(40 + x * 240), step = Math.round(Math.sin(x * 34) * 7);
  return [
    [`M${at - 17} 158a17 4 0 1 0 34 0a17 4 0 1 0 -34 0Z`, "rgba(0,0,0,.35)"],
    [`${dot(at, 76, 10)}M${at - 14} 100q2-13 14-13t14 13l4 24l-6 2l-4-18v16l${step} 34h-8l${-step} -30l-2 0l${-step / 2} 30h-8l${step / 2} -34v-16l-4 18l-6-2Z`, "#15110f"],
  ];
}
const shapes = (scene: Scene, at?: number) => [...SCENES[scene], ...(at === undefined ? [] : person(at))];
function inner(list: Shape[]) {
  let defs = "", body = "", n = 0;
  for (const s of list) {
    if (Array.isArray(s)) body += `<path d="${s[0]}" fill="${s[1]}"/>`;
    else if ("sky" in s) { defs += `<linearGradient id="s" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${s.sky[0]}"/><stop offset="1" stop-color="${s.sky[1]}"/></linearGradient>`; body += `<path d="${box(0, 0, 320, 180)}" fill="url(#s)"/>`; }
    else { const [x, y, r, color] = s.glow; defs += `<radialGradient id="g${++n}"><stop offset="0" stop-color="${color}"/><stop offset="1" stop-color="${color}" stop-opacity="0"/></radialGradient>`; body += `<circle cx="${x}" cy="${y}" r="${r}" fill="url(#g${n})"/>`; }
  }
  return `<defs>${defs}</defs>${body}`;
}
/** The drawing as a picture. `walks`: an animated one, where there is no video. */
export function drawing(scene: Scene, at?: number, walks = false): string {
  const figure = walks ? `<g>${inner(person(0))}<animateTransform attributeName="transform" type="translate" values="0 0;240 0;0 0" dur="8s" repeatCount="indefinite"/></g>` : "";
  return `data:image/svg+xml,${encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 180" width="640" height="360" preserveAspectRatio="xMidYMid slice">${inner(shapes(scene, at))}${figure}</svg>`)}`;
}
/** The same on a canvas, for what moves. */
function paint(c: CanvasRenderingContext2D, scene: Scene, at?: number) {
  for (const s of shapes(scene, at)) {
    if (Array.isArray(s)) { c.fillStyle = s[1]; c.fill(new Path2D(s[0])); }
    else if ("sky" in s) { const g = c.createLinearGradient(0, 0, 0, 180); g.addColorStop(0, s.sky[0]); g.addColorStop(1, s.sky[1]); c.fillStyle = g; c.fillRect(0, 0, 320, 180); }
    else { const [x, y, r, color] = s.glow, g = c.createRadialGradient(x, y, 0, x, y, r); g.addColorStop(0, color); g.addColorStop(1, color.replace(/[\d.]+\)$/, "0)")); c.fillStyle = g; c.fillRect(x - r, y - r, 2 * r, 2 * r); }
  }
}
/** A canvas that is painted again and again, as a stream of pictures. */
function filming(scene: Scene, figure: () => number | undefined): { stream: MediaStream; stop: () => void } {
  const canvas = document.createElement("canvas");
  canvas.width = 640; canvas.height = 360;
  const c = canvas.getContext("2d")!;
  c.scale(2, 2);
  const draw = () => paint(c, scene, figure());
  draw();
  const timer = setInterval(draw, 100), stream = canvas.captureStream(10);
  return { stream, stop: () => { clearInterval(timer); stream.getTracks().forEach((x) => x.stop()); } };
}
const canFilm = () => typeof MediaRecorder !== "undefined" && typeof document !== "undefined" && "captureStream" in HTMLCanvasElement.prototype;
const videos = new Map<Scene, Promise<string>>();
/** A few seconds of somebody walking through, made here and now. */
function video(scene: Scene): Promise<string> {
  let made = videos.get(scene);
  if (!made) videos.set(scene, (made = new Promise((done) => {
    const from = Date.now(), film = filming(scene, () => ((Date.now() - from) / 4000) % 1), type = ["video/webm;codecs=vp8", "video/webm", "video/mp4"].find((x) => MediaRecorder.isTypeSupported(x));
    const recorder = new MediaRecorder(film.stream, type ? { mimeType: type } : undefined), parts: Blob[] = [];
    recorder.ondataavailable = (e) => parts.push(e.data);
    recorder.onstop = () => { film.stop(); done(URL.createObjectURL(new Blob(parts, { type: recorder.mimeType }))); };
    recorder.start();
    setTimeout(() => recorder.stop(), 4000);
  })));
  return made;
}

/** A command that is refused arrives like this from Home Assistant. */
function refuse(code: string): never { throw { code, message: code }; }

// ------------------------------------------------------------------ the cameras and what they saw

interface Lens extends Camera { scene: Scene }
const MINUTE = 60_000, HOUR = 3600_000, DAY = 86400_000;
/** An empty zip file, so that loading an export really loads something. */
const ZIP = new Uint8Array([80, 75, 5, 6, ...Array<number>(18).fill(0)]);

export interface Played {
  home: () => Home;
  states: () => States;
  write: (id: string, state: string, attributes: Record<string, unknown>) => void;
  /** something of the cameras changed without anything being asked */
  changed: () => void;
  /** the last report has been ticked off: the list of the guard is emptied and its message goes */
  quiet: () => void;
}

export class Eyes {
  /** what `tars/camera` sends */
  now: Cameras | null = null;
  private lenses: Lens[] = [];
  private reports: Report[] = [];
  private exports: Export[] = [];
  private months = 3;
  private version = 0;
  private key = "";
  private walking = new Map<string, number>();
  private made = new Map<Scene, string>();
  private timers = new Set<ReturnType<typeof setTimeout>>();
  private listeners = new Set<(c: Cameras | null) => void>();
  private sessions = new Map<string, { peer: RTCPeerConnection; end: () => void }>();
  private count = 0;

  constructor(private readonly wish: Wish, private readonly lang: Lang, inv: Inventory, private readonly played: Played) {
    if (wish === "none") return;
    const de = lang === "de", areas = inv.areas, area = (re: RegExp, or: number) => areas.find((a) => re.test(a.id)) ?? areas.at(or);
    const real = inv.devices.filter((d) => (d.kind as string) === "camera");
    const lens = (id: string, en: string, ger: string, scene: Scene, how: Camera["how"], room?: string, by?: string): Lens => ({ id, name: de ? ger : en, room, entity: `camera.${id}`, how, ...(by ? { by } : {}), scene });
    const own = [
      lens("cam_hallway", "Hallway", "Flur", "hallway", "recorder", area(/hallway|flur/, 0)?.id, "Frigate"),
      lens("cam_terrace", "Terrace", "Terrasse", "terrace", "photos", area(/terrace|balcony|garden/, -1)?.id),
    ];
    if (wish === "many") own.push(
      lens("cam_living", "Living room", "Wohnzimmer", "room", "video", area(/living/, 0)?.id),
      lens("cam_garage", "Garage and bicycle shed", "Garage und Fahrradschuppen", "terrace", "recorder", undefined, "Frigate"),
      lens("cam_study", "Study", "Arbeitszimmer", "room", "video", area(/study|office|guest/, 0)?.id),
    );
    this.lenses = real.length ? real.map((d) => lens(d.id, d.name, d.name, /terrace|garden|outside/.test(`${d.id} ${d.area}`) ? "terrace" : /hall|door/.test(`${d.id} ${d.area}`) ? "hallway" : "room", ((d as { camera?: { how?: Camera["how"] } }).camera?.how ?? "video"), d.area))
      : wish === "one" ? own.slice(0, 1) : own;
    if (wish !== "empty") this.history();
    if (canFilm()) for (const scene of new Set(this.lenses.filter((l) => l.how !== "photos").map((l) => l.scene))) void video(scene).then((url) => { this.made.set(scene, url); this.fill(scene); });
  }

  private de(en: string, german: string) { return this.lang === "de" ? german : en; }
  private roomName(id?: string) { return this.played.home().rooms.find((r) => r.id === id)?.name; }
  private take(lens: Lens, state: Take["state"], seed: number): Take {
    const at = 0.2 + ((seed * 37) % 60) / 100, there = state === "there" || state === "waiting";
    const photos = !there ? [] : lens.how === "photos" ? [0, 1, 2, 3, 4].map((i) => drawing(lens.scene, at - 0.16 + i * 0.09)) : [drawing(lens.scene, at, state === "there" && !canFilm())];
    const made = state === "there" && lens.how !== "photos" ? this.made.get(lens.scene) : undefined;
    return { camera: lens.id, name: lens.name, state, photos, ...(made ? { video: made } : {}), bytes: !there ? 0 : lens.how === "photos" ? 900_000 : 7_000_000 + (seed % 7) * 900_000 };
  }
  /** The videos are made while the page is already there. */
  private fill(scene: Scene) {
    const url = this.made.get(scene)!;
    for (const r of this.reports) for (const t of r.takes) if (t.state === "there" && this.lenses.find((l) => l.id === t.camera && l.scene === scene && l.how !== "photos")) t.video = url;
    this.touch();
  }
  private report(ago: number, lens: number | number[] | null, more: Partial<Report> & { state?: Take["state"]; ticked?: boolean } = {}): Report {
    const { state = "there", ticked, ...rest } = more, at = Date.now() - ago, seed = ++this.count;
    const lenses = (lens === null ? [] : [lens].flat()).map((i) => this.lenses[i % this.lenses.length]).filter((x, i, all) => all.indexOf(x) === i);
    const first = lenses[0];
    return {
      id: `report_${seed}`, what: "motion", place: this.roomName(first?.room) ?? first?.name ?? "", ...(first?.room ? { room: first.room } : {}),
      at: new Date(at).toISOString(), until: new Date(at + (1 + (seed % 3)) * MINUTE).toISOString(), why: seed % 4 === 0 ? "empty" : "watch",
      ...(ticked ? { done: { at: new Date(at + 20 * MINUTE).toISOString(), by: "Sam" } } : {}), takes: lenses.map((l) => this.take(l, state, seed)), ...rest,
    };
  }
  private history() {
    const door = this.de("Front door", "Haustür"), window = this.de("Kitchen window", "Küchenfenster");
    if (this.wish === "one") { this.reports = [this.report(7 * MINUTE, 0)]; return; }
    this.reports = [
      this.report(6 * MINUTE, 0),
      this.report(52 * MINUTE, 0, { what: "door", place: door, why: "watch" }),
      this.report(2 * HOUR + 4 * MINUTE, 1),
      this.report(3 * HOUR, 0, { state: "waiting", ticked: true }),
      this.report(21 * HOUR, 0, { ticked: true }),
      this.report(27 * HOUR, null, { what: "window", place: window, ticked: true }),
      this.report(2 * DAY + HOUR, 1, { state: "missing", ticked: true }),
      this.report(3 * DAY + 2 * HOUR, 0, { state: "deleted", ticked: true }),
      this.report(5 * DAY + 3 * HOUR, [0, 1], { ticked: true }),
      ...[9, 12, 16, 21, 26].map((n, i) => this.report(n * DAY + i * HOUR, i, { ticked: true })),
      ...[45, 101, 204].map((n, i) => this.report(n * DAY + i * HOUR, i, { ticked: true })),
    ];
    if (this.wish === "many") this.reports.push(...Array.from({ length: 90 }, (_, i) => this.report(4 * HOUR + i * 7.3 * HOUR, i, { ticked: i > 7 })));
    this.reports.sort((a, b) => Date.parse(b.at) - Date.parse(a.at));
  }

  private later(ms: number, act: () => void) { const timer = setTimeout(() => { this.timers.delete(timer); act(); }, ms); this.timers.add(timer); }
  private touch() { this.version++; this.played.changed(); }

  /** Somebody moves, or a door opens, while nobody is at home. */
  moves(device: string) {
    const home = this.played.home(), d = home.devices.find((x) => x.id === device);
    if (!d || !home.away) return;
    const lens = this.lenses.find((l) => l.room === d.room);
    if (!lens || this.resting(lens)) return;
    this.walking.set(lens.id, Date.now());
    this.later(1000, () => this.walk(lens));
    const newest = this.reports.find((r) => r.takes.some((t) => t.camera === lens.id));
    if (newest && Date.now() - Date.parse(newest.at) < MINUTE) return;
    const contact = d.kind === "contact";
    const report = this.report(0, this.lenses.indexOf(lens), { state: "waiting", why: home.guard ? "watch" : "empty", ...(contact ? { what: d.id.includes("window") ? "window" : "door", place: d.name } : {}) });
    this.reports.unshift(report);
    this.later(3000, () => { report.takes = report.takes.map(() => this.take(lens, "there", this.count)); this.touch(); });
    this.touch();
  }
  /** While somebody walks, the single pictures change once a second. */
  private walk(lens: Lens) {
    if (Date.now() - (this.walking.get(lens.id) ?? 0) > 8000) this.walking.delete(lens.id); else this.later(1000, () => this.walk(lens));
    this.played.changed();
  }
  private figure(lens: Lens) { const from = this.walking.get(lens.id); return from === undefined ? undefined : Math.min(1, (Date.now() - from) / 8000); }
  private resting(lens: Camera) { return !!this.played.home().guests?.some((g) => g.room === lens.room); }

  /** Writes the states of the cameras and, if anything has changed, what `tars/camera` sends. */
  refresh(): boolean {
    if (this.wish === "none") return false;
    const home = this.played.home(), states = this.played.states(), broken = home.messages.some((m) => m.id === "message_trouble");
    for (const l of this.lenses) {
      const off = broken && l.scene === "terrace";
      this.played.write(l.entity, off ? "unavailable" : "idle", { friendly_name: l.name, ...(off ? {} : { entity_picture: drawing(l.scene, this.figure(l)), access_token: "played" }) });
    }
    const films = home.guard?.state === "watching" ? "watch" : home.away && !home.guard ? "empty" : null;
    const cameras = this.lenses.map(({ scene: _, ...c }) => ({ ...c, ...(this.resting(c) ? { resting: true } : {}) }));
    const doors = this.played.home().devices.filter((d) => d.kind === "contact").slice(0, 2).map((d) => { const e = states[d.entities.main]; return { device: d.id, name: d.name, what: d.id.includes("window") ? "window" as const : "door" as const, open: e && e.state !== "unavailable" ? e.state === "on" : null, since: e?.last_changed ?? new Date().toISOString() }; });
    const key = JSON.stringify([this.version, films, cameras, doors, broken]);
    if (key === this.key) return false;
    this.key = key;
    const open = this.reports.filter((r) => !r.done), had = this.reports.flatMap((r) => r.takes).filter((t) => t.state === "there" && t.bytes);
    const bytes = had.reduce((n, t) => n + t.bytes, 0), many = this.wish === "many", total = 118e9, free = many ? 9e9 : 61e9;
    this.now = {
      cameras, films, open: open.slice(0, 30), openCount: open.length, total: this.reports.length, last: this.reports[0] ?? null, doors, problem: broken ? "offline" : null, sound: false,
      ...(this.wish === "viewer" ? {} : { keep: { months: this.months, space: { takes: had.length, bytes, free, total, low: free < 10e9 }, outlook: this.outlook(many ? 70 : this.reports.length ? 11 : 0, many ? 42e6 : 9e6, total, total - free - bytes), exports: [...this.exports] } }),
    };
    for (const listener of this.listeners) listener(this.now);
    return true;
  }
  private outlook(week: number, size: number, total: number, others: number) {
    const steps: Outlook[] = [0, 1, 3, 6, 12].map((months) => {
      const takes = Math.round(week * (months ? months * 4.35 : 104)), free = total - others - takes * size;
      const full = free < 5e9 ? new Date(Date.now() + ((total - others - 5e9) / (week * size)) * 7 * DAY).toISOString() : undefined;
      return { months, takes, free: Math.max(5e9, free), ...(full ? { full } : {}) };
    });
    return { week, size, rough: this.reports.length < 20, steps };
  }

  private find(m: Record<string, any>) {
    return this.reports.filter((r) => (m.before === undefined || Date.parse(r.at) < m.before * 1000) && (m.since === undefined || Date.parse(r.at) >= m.since * 1000) && (!m.open || !r.done));
  }
  private older(months: number) { return months ? this.reports.filter((r) => Date.parse(r.at) < Date.now() - months * 30 * DAY && r.takes.some((t) => t.state === "there")) : []; }
  private erase(reports: Report[]) { for (const r of reports) r.takes = r.takes.map((t) => ({ camera: t.camera, name: t.name, state: "deleted", photos: [], bytes: 0 })); }
  private admin() { if (this.wish === "viewer") throw new Error("Unknown command"); }

  /** `tars/camera/*` and `camera/*`. Times are seconds going in, ISO going out. */
  ask(m: Record<string, any>): unknown {
    if (this.wish === "none") throw new Error("Unknown command");
    const lens = () => { const l = this.lenses.find((x) => x.entity === m.entity_id); if (!l) throw new Error("Unknown camera"); return l; };
    switch (m.type) {
      case "tars/camera/list": { const all = this.find(m); return { reports: all.slice(0, m.count).map((r) => ({ ...r })), more: all.length > m.count }; }
      case "tars/camera/times": return { times: this.find({ since: m.since, before: m.until }).map((r) => r.at) };
      case "tars/camera/one": { const r = this.reports.find((x) => x.id === m.report); return r ? { ...r } : null; }
      case "tars/camera/done": {
        const changed = this.reports.filter((r) => (!m.ids || m.ids.includes(r.id)) && !!r.done !== m.on);
        for (const r of changed) { if (m.on) r.done = { at: new Date().toISOString(), by: "Sam" }; else delete r.done; }
        this.touch();
        if (m.on && this.reports.every((r) => r.done)) this.played.quiet();
        return { ids: changed.map((r) => r.id) };
      }
      case "tars/camera/again": {
        const r = this.reports.find((x) => x.id === m.report);
        if (!r) refuse("none");
        if (!r.takes.some((t) => t.state === "missing")) return { ok: false };
        const of = (t: Take) => this.lenses.find((l) => l.id === t.camera)!;
        r.takes = r.takes.map((t) => (t.state === "missing" ? this.take(of(t), "waiting", 3) : t));
        this.later(3000, () => { r.takes = r.takes.map((t) => (t.state === "waiting" ? this.take(of(t), "there", 3) : t)); this.touch(); });
        this.touch();
        return { ok: true };
      }
      case "tars/camera/delete": { this.admin(); const gone = this.reports.filter((r) => m.ids.includes(r.id)); this.erase(gone); this.touch(); return { count: gone.length }; }
      case "tars/camera/older": this.admin(); return { count: this.older(m.months).length };
      case "tars/camera/keep": this.admin(); this.months = m.months; this.erase(this.older(m.months)); this.touch(); return null;
      case "tars/camera/export": {
        this.admin();
        if (this.exports.some((x) => x.state === "running")) refuse("busy");
        if (!m.ids) {
          const of = this.lenses.find((l) => l.id === m.camera);
          if (!of || of.how !== "recorder") refuse("no_recorder");
          if (this.resting(of)) refuse("guest");
          if (m.until * 1000 > Date.now()) refuse("future");
          if (!(m.until > m.since && m.until - m.since <= 3600)) refuse("long");
        } else if (!this.reports.some((r) => m.ids.includes(r.id))) refuse("none");
        const chosen = m.ids ? this.reports.filter((r) => m.ids.includes(r.id)) : [], id = `export_${++this.count}`, at = new Date();
        const one: Export = { id, state: "running", name: `tars-cameras-${at.toISOString().slice(0, 10)}.zip`, bytes: 0, at: at.toISOString() };
        this.exports.unshift(one);
        this.later(3000, () => {
          const bytes = m.ids ? chosen.reduce((n, r) => n + r.takes.reduce((a, t) => a + t.bytes, 0), 0) + 120_000 : (m.until - m.since) * 260_000;
          this.exports = this.exports.map((x) => (x.id === id ? { ...x, state: "ready", bytes, url: URL.createObjectURL(new Blob([ZIP], { type: "application/zip" })) } : x));
          this.touch();
        });
        this.touch();
        return { export: one };
      }
      case "camera/capabilities": return { frontend_stream_types: lens().how !== "photos" && typeof RTCPeerConnection !== "undefined" && canFilm() ? ["web_rtc"] : [] };
      case "camera/webrtc/get_client_config": return { configuration: {} };
      case "camera/webrtc/candidate": void this.sessions.get(m.session_id)?.peer.addIceCandidate(m.candidate).catch(() => {}); return null;
      default: throw new Error("Unknown command");
    }
  }

  /** What is listened to: the cameras, and the other end of a live picture, played in the same page. */
  listen(callback: (event: any) => void, m: Record<string, any>): Promise<() => void> {
    if (m.type === "tars/camera") {
      this.listeners.add(callback);
      queueMicrotask(() => callback(this.now));
      return Promise.resolve(() => void this.listeners.delete(callback));
    }
    const lens = this.lenses.find((x) => x.entity === m.entity_id);
    if (m.type !== "camera/webrtc/offer" || !lens) return Promise.reject(new Error("Unknown command"));
    const id = `session_${++this.count}`, peer = new RTCPeerConnection(), film = filming(lens.scene, () => this.figure(lens));
    const end = () => { this.sessions.delete(id); film.stop(); peer.close(); };
    this.sessions.set(id, { peer, end });
    peer.onicecandidate = (e) => { if (e.candidate) callback({ type: "candidate", candidate: e.candidate.toJSON() }); };
    queueMicrotask(async () => {
      try {
        callback({ type: "session", session_id: id });
        await peer.setRemoteDescription({ type: "offer", sdp: m.offer });
        for (const track of film.stream.getVideoTracks()) peer.addTrack(track, film.stream);
        const answer = await peer.createAnswer();
        await peer.setLocalDescription(answer);
        callback({ type: "answer", answer: answer.sdp });
      } catch { callback({ type: "error", code: "failed", message: "" }); }
    });
    return Promise.resolve(end);
  }

  stop() {
    this.timers.forEach(clearTimeout); this.timers.clear();
    for (const s of [...this.sessions.values()]) s.end();
  }
}
