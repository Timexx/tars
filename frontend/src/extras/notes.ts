// What went wrong in extras, and what they wrote down themselves, for whoever repairs them. It stays on this device and is
// gone with the next loading of the page. Only the settings show it, and only administrators get there.

export interface Note {
  at: number;
  kind: "error" | "log";
  text: string;
  /** what it was doing: a place, "dialog", "start", "load", or the action that was refused */
  doing: string;
  file?: string;
  line?: number;
  /** the way there, only through files of the extra */
  way: string[];
  /** so often in a row */
  times: number;
}
const MOST = 20;
/** The address of a file of an extra. It holds the key of this sign-in, so it never gets any further than this. */
const ADDRESS = /(?:https?:\/\/[^\s/]+)?\/api\/tars\/extras\/[^/\s]+\/([^/\s]+)\/[^/\s]+\/([^\s:?)"']+)(?:\?\d+)?/g;
const clean = (text: string) => text.replace(ADDRESS, "$2");
const within = (text: string) => new RegExp(ADDRESS.source).exec(text), ofExtra = (text: string) => within(text)?.[1];

interface Step { name: string; file: string; line: number; column: number }
/** The steps through files of extras. What TARS itself does in between says nothing to somebody who repairs one. */
export function steps(stack = ""): Step[] {
  return stack.split("\n").flatMap((row) => {
    const at = /([\w.-]+\.m?js)(?:\?[^\s:)]*)?:(\d+):(\d+)/.exec(row);
    if (!at || (!ofExtra(row) && /(tars|lit)\.js$|^chunk-/.test(at[1]))) return [];
    const file = within(row)?.[2] ?? at[1], name = /^\s*(?:at\s+(?:async\s+)?)?([\w$.<>]+)\s*[(@]/.exec(row)?.[1] ?? "";
    return [{ name: name.replace(/^Object\./, ""), file, line: +at[2], column: +at[3] }];
  });
}
const say = (error: unknown) => {
  const e = error as { name?: unknown; message?: unknown } | undefined, text = e && typeof e === "object" && "message" in e ? String(e.message || e.name) : typeof error === "string" ? error : show(error);
  return clean(error instanceof Error && error.name !== "Error" ? `${error.name}: ${text}` : text).slice(0, 500);
};
function show(what: unknown): string { if (typeof what === "string") return what; if (what instanceof Error) return say(what); try { return JSON.stringify(what) ?? String(what); } catch { return String(what); } }

/** Tells `change` with every note. */
class Notes extends EventTarget {
  private readonly all = new Map<string, Note[]>();
  of(extra: string): readonly Note[] { return this.all.get(extra) ?? []; }
  /** The newest comes first. The same one again only counts. */
  private add(extra: string, note: Omit<Note, "times" | "at">) {
    const list = this.all.get(extra) ?? [], last = list[0], same = last && (["kind", "text", "doing", "file", "line"] as const).every((k) => last[k] === note[k]);
    this.all.set(extra, same ? [{ ...last, at: Date.now(), times: last.times + 1 }, ...list.slice(1)] : [{ ...note, at: Date.now(), times: 1 }, ...list].slice(0, MOST));
    this.dispatchEvent(new Event("change"));
  }
  error(extra: string, error: unknown, doing = "", at?: { file: string; line: number }) {
    const way = steps((error as Error | undefined)?.stack);
    this.add(extra, { kind: "error", text: say(error), doing, file: at?.file ?? way[0]?.file, line: at?.line ?? way[0]?.line, way: way.map((s) => `${s.name ? `${s.name} ` : ""}${s.file}:${s.line}:${s.column}`) });
  }
  log(extra: string, what: unknown[]) { this.add(extra, { kind: "log", text: clean(what.map(show).join(" ")).slice(0, 500), doing: "", way: [] }); }
  forget() { this.all.clear(); }

  /** What happens when nobody looks: a press, a timer, a promise. The address says whose it is. */
  overhear(error: unknown, file = "", line = 0) {
    const stack = String((error as Error | undefined)?.stack ?? ""), extra = ofExtra(stack) ?? ofExtra(file);
    if (extra) this.error(extra, error, "", ofExtra(stack) ? undefined : { file: clean(file), line });
  }
}
export const notes = new Notes();

let seeking: ((e: ErrorEvent) => void) | undefined;
if (typeof window !== "undefined") {
  window.addEventListener("error", (e) => (seeking && ofExtra(e.filename) ? seeking(e) : notes.overhear(e.error ?? e.message, e.filename, e.lineno)));
  window.addEventListener("unhandledrejection", (e) => notes.overhear(e.reason));
}
/** A file that can't even be read has no steps. Asked for as a script, the browser says where it stopped. */
export function seek(address: string): Promise<{ file: string; line: number } | undefined> {
  if (typeof document === "undefined") return Promise.resolve(undefined);
  return new Promise((found) => {
    const script = document.createElement("script"), end = (at?: { file: string; line: number }) => { seeking = undefined; clearTimeout(late); script.remove(); found(at); }, late = setTimeout(end, 1500);
    seeking = (e) => end({ file: clean(e.filename), line: e.lineno });
    script.type = "module"; script.src = address; script.onerror = () => end(); document.head.append(script);
  });
}

/** In one line: "main.js, line 42: x is undefined". */
export const inShort = (n: Note) => `${n.file ? `${n.file}${n.line ? `, line ${n.line}` : ""}: ` : ""}${n.text}`;
/** All of it as text, to hand on. */
export const asText = (extra: string, detail: string, list: readonly Note[]) => [`TARS extra "${extra}"`, ...(detail ? [detail] : []), ...list.map((n) => [`${new Date(n.at).toISOString()} ${n.kind}${n.doing ? ` (${n.doing})` : ""}${n.times > 1 ? ` ${n.times}x` : ""}: ${inShort(n)}`, ...n.way.map((w) => `    at ${w}`)].join("\n"))].join("\n");
