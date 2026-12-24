// The neutral part: strangers can get it while a code is shown. It says nothing about what this is, so keep every word,
// name and class here that way (built.test.ts reads the finished file). No Lit, and as small as it can be.
import { fromHash } from "./code";
import { post, type Answer } from "./net";
import { langOf, neutral, type NeutralWord } from "./words";
import type { Welcome } from "./types";

const lang = langOf(navigator.language), t = neutral(lang);
const RETRY = 3000, KEEP = "c";
const root = document.querySelector("main")!;
document.documentElement.lang = lang;
document.title = t("title");

// Private windows may refuse to keep anything. Then the code only lives as long as this page.
const kept = (value?: string | null) => {
  try {
    if (value === undefined) return sessionStorage.getItem(KEEP);
    if (value === null) sessionStorage.removeItem(KEEP); else sessionStorage.setItem(KEEP, value);
  } catch { /* nothing to keep it in */ }
  return value ?? null;
};

const el = <K extends keyof HTMLElementTagNameMap>(tag: K, text = "", kind = "") => Object.assign(document.createElement(tag), { textContent: text, className: kind });
function show(title: string, sub = "", ...rest: HTMLElement[]) {
  const head = el("h1", title);
  head.tabIndex = -1;
  root.replaceChildren(head, ...(sub ? [el("p", sub)] : []), ...rest);
  head.focus({ preventScroll: true });
}
const button = (text: string, act: () => void, kind = "") => {
  const b = el("button", text, kind);
  b.type = "button";
  b.onclick = () => { navigator.vibrate?.(8); act(); };
  return b;
};

/** A title, and the way back in with the camera if there is one. */
function stop(title: NeutralWord, sub: NeutralWord) {
  const camera = "mediaDevices" in navigator
    ? [button(t("open"), async () => {
        const code = await (await import("./camera")).scan(lang);
        if (code) { kept(code); void welcome(code); }
      })]
    : [];
  show(t(title), t(sub), ...camera);
}

/** No connection: say so and try again by itself. */
function later(again: () => void) {
  show(t("offline"), t("offlineSub"), el("i", "", "wait"));
  setTimeout(again, RETRY);
}

/** `fresh`: it has just been connected, so the app begins with setting up. */
async function open(fresh: boolean) {
  kept(null);
  try {
    const app = await import("./app");
    app.mount(fresh, lang);
  } catch {
    // a browser remembers a failed import, so only loading the page anew helps
    show(t("offline"), t("offlineSub"));
    setTimeout(() => location.reload(), RETRY);
  }
}

const state = () => post("state", {});
/** Connected or known already: the app knows what to show. */
const known = (a: Answer) => a.status === 200 || (a.status === 403 && a.data.state === "resting");

async function begin(ticket?: string): Promise<void> {
  const now = await state();
  if (known(now)) return open(false);
  if (now.status === 0 || now.status >= 500) return later(() => void begin(ticket));
  if (!ticket) return stop("none", "scan");
  const moved = await post("move", { ticket });
  if (moved.status === 200) return open(true);
  if (moved.status === 429) return stop("tries", "triesSub");
  if (moved.status === 0 || moved.status >= 500) return later(() => void begin(ticket));
  stop("invalid", "invalidSub");
}

/** What a refusal means, for both steps of connecting. */
async function refused(a: Answer, again: () => void): Promise<void> {
  if (a.status === 429) return stop("tries", "triesSub");
  if (a.status === 0 || a.status >= 500) return later(again);
  kept(null);
  // an old code on a phone that is connected anyway
  if (known(await state())) return open(false);
  stop("invalid", "invalidSub");
}

async function welcome(code: string): Promise<void> {
  const got = await post("connect", { code, language: lang });
  if (got.status !== 200) return refused(got, () => void welcome(code));
  if (got.data.here) return open(false);
  const words = got.data as unknown as Welcome;
  const list = el("div", "", "list");
  const pick = async (person: string): Promise<void> => {
    for (const b of list.querySelectorAll("button")) b.disabled = true;
    const joined = await post("connect", { code, person });
    if (joined.status !== 200) return refused(joined, () => void pick(person));
    const now = await state();
    if (known(now)) return open(true);
    if (now.status === 0 || now.status >= 500) return later(() => void welcome(code));
    stop("cookies", "cookiesSub");
  };
  // white is for the one thing to do, several names are equal to each other
  const one = words.people.length === 1;
  list.append(...words.people.map((p) => button(one ? words.go : p.text, () => void pick(p.id), one ? "main" : "")));
  show(words.title, words.text, el("p", words.question, "ask"), list);
}

function start() {
  const { code, ticket } = fromHash(location.hash);
  // the code leaves the address at once. A ticket stays: the icon on the home screen is made from this address
  if (code) { kept(code); history.replaceState(null, "", "/guest"); }
  const waiting = code ?? kept();
  if (waiting) void welcome(waiting);
  else { root.replaceChildren(el("i", "", "wait")); void begin(ticket); }
}
// a second code scanned into the same window only changes what is behind the `#`
addEventListener("hashchange", () => { if (fromHash(location.hash).code) location.reload(); });
start();
