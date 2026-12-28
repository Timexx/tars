// <tars-live>: the live picture of one camera. It needs nothing but the connection: WebRTC, else HLS where the browser plays
// it by itself, else single pictures. Always muted. Only one runs in the whole page, only while it can be seen: the one in
// the dialog, else the first. All others show a still picture every ten seconds. docs/cameras.md
import { LitElement, css, html, nothing } from "lit";
import type { Camera } from "../core/camera";
import { hm } from "../core/clock";
import type { Ent } from "../core/live";
import type { Lang } from "../core/model";
import type { Say } from "../core/texts";
import { icon, type IconName } from "./icons";
import { style } from "./style";

/** Asks Home Assistant something, and listens to what it sends afterwards. */
export type Ask = <T>(message: { type: string; [key: string]: unknown }) => Promise<T>;
export type Listen = <T>(callback: (event: T) => void, message: { type: string; [key: string]: unknown }) => Promise<() => unknown>;

export type Way = "webrtc" | "hls" | "still";
/** What is tried, the best first. `types`: what Home Assistant says of the camera, `can`: what this browser can do. */
export const waysFor = (types: string[], can: { webrtc: boolean; hls: boolean }): Way[] => [
  ...(can.webrtc && types.includes("web_rtc") ? ["webrtc" as const] : []),
  ...(can.hls && types.includes("hls") ? ["hls" as const] : []),
  "still",
];
/** So long a way may take until something is to be seen. Home Assistant holds HLS back until the first piece of a
 *  stream is there: seven seconds and more, if it has just been begun. */
export const PATIENCE = { webrtc: 6000, hls: 15_000, still: 6000 };
/** Longer after every time it did not work. */
export const pause = (n: number) => Math.min(30_000, 1000 * 2 ** n);
/** The same address with something new behind it, so that the browser asks again. */
export const stamped = (url: string, at: number) => (/^(data|blob):/.test(url) ? url : `${url}${url.includes("?") ? "&" : "?"}_=${at}`);
/** A still picture this often where nothing else runs, and this often where the live picture is made of them. */
const RESTING = 10_000, MOVING = 1000;

const all = new Set<TarsLive>();
let covers = 0, planned = false;
function choose() {
  if (planned) return;
  planned = true;
  queueMicrotask(() => {
    planned = false;
    const front = [...all].find((l) => l.front), winner = front ? (front.can() ? front : undefined) : covers ? undefined : [...all].find((l) => l.can());
    for (const l of all) l.grant(l === winner);
  });
}
/** A dialog lies over the page: what is behind it rests, whatever it shows itself. Returns how to take that back. */
export function cover(): () => void {
  let done = false;
  covers++; choose();
  return () => { if (!done) { done = true; covers--; choose(); } };
}

type Signal =
  | { type: "session"; session_id: string }
  | { type: "answer"; answer: string }
  | { type: "candidate"; candidate: RTCIceCandidateInit }
  | { type: "error" };

export class TarsLive extends LitElement {
  static properties = { camera: { attribute: false }, ent: { attribute: false }, front: { type: Boolean, reflect: true }, t: { attribute: false }, lang: {}, _phase: { state: true }, _picture: { state: true } };
  camera?: Camera;
  /** the state of its entity */
  ent?: Ent;
  ask?: Ask;
  listen?: Listen;
  /** it is the one in the dialog */
  front = false;
  t!: Say;
  lang: Lang = "en";
  private _phase: "loading" | "live" | "still" | "gone" = "loading";
  private _picture = "";
  private inSight = false;
  private granted = false;
  /** what runs right now: the entity and in which way */
  private mode = "";
  /** whoever belongs to an older number stops */
  private round = 0;
  /** everything that has to be let go when it stops */
  private held = new Set<() => void>();
  private watcher?: IntersectionObserver;

  connectedCallback() {
    super.connectedCallback();
    all.add(this);
    document.addEventListener("visibilitychange", this.looked);
    this.watcher = new IntersectionObserver((e) => { this.inSight = e[e.length - 1].isIntersecting; this.looked(); });
    this.watcher.observe(this);
    choose();
  }
  disconnectedCallback() {
    super.disconnectedCallback();
    all.delete(this);
    document.removeEventListener("visibilitychange", this.looked);
    this.watcher?.disconnect();
    this.inSight = this.granted = false;
    this.mode = "";
    this.halt();
    choose();
  }
  private looked = () => { choose(); };
  private reachable() { return !!this.ent && this.ent.state !== "unavailable"; }
  /** whether it could show something right now */
  can() { return this.inSight && !document.hidden && !!this.camera && !this.camera.resting && this.reachable(); }
  grant(on: boolean) {
    this.granted = on;
    const want = this.can() ? `${this.camera!.entity}|${on ? "live" : "still"}` : "", before = this.mode;
    if (want === before) return;
    this.mode = want;
    this.halt();
    // another camera: the picture of the last one says nothing
    if (before && want && before.split("|")[0] !== want.split("|")[0]) { this._picture = ""; this._phase = "loading"; }
    if (!want) return;
    if (this.granted) void this.live(this.round); else void this.stills(this.round, RESTING);
  }
  private halt() {
    this.round++;
    for (const end of this.held) end();
    this.held.clear();
    if (this._phase === "live") this._phase = this._picture ? "still" : "loading";
  }
  /** true: the time has passed and it still wants to go on */
  private wait(ms: number, round: number) {
    return new Promise<boolean>((done) => {
      const end = () => { clearTimeout(timer); this.held.delete(end); done(false); };
      const timer = setTimeout(() => { this.held.delete(end); done(round === this.round); }, ms);
      this.held.add(end);
    });
  }

  // ------------------------------------------------------------------ single pictures

  /** Loads a picture beside the page and shows it once it is there, so that nothing flickers. */
  private load(url: string, round: number) {
    return new Promise<boolean>((done) => {
      const picture = new Image();
      const end = (ok = false) => { clearTimeout(late); this.held.delete(stop); picture.onload = picture.onerror = null; if (ok && round === this.round) this._picture = url; done(ok); };
      const stop = () => end(), late = setTimeout(stop, PATIENCE.still);
      this.held.add(stop);
      picture.onload = () => end(true); picture.onerror = stop;
      picture.src = url;
    });
  }
  private now() {
    const url = this.ent?.attributes.entity_picture as string | undefined;
    return url ? stamped(url, Date.now()) : "";
  }
  /** `over`: it is only for the time until something better is there */
  private async stills(round: number, every: number, over?: () => boolean) {
    let failed = 0;
    while (round === this.round) {
      const url = this.now(), ok = !!url && (await this.load(url, round));
      if (round !== this.round || over?.()) return;
      if (ok) { failed = 0; this._phase = "still"; }
      else if (++failed >= 3 || !url) { if (over) return; this._phase = "gone"; }
      if (!(await this.wait(failed ? pause(failed) : every, round)) || over?.()) return;
    }
  }

  // ------------------------------------------------------------------ moving pictures

  private async live(round: number) {
    // a picture at once, so that there is no black field while the stream is being set up
    const first = this.now();
    if (first && !this._picture) void this.load(first, round);
    let ways: Way[] = ["still"];
    try {
      const has = await this.ask!<{ frontend_stream_types?: string[] }>({ type: "camera/capabilities", entity_id: this.camera!.entity });
      ways = waysFor(has.frontend_stream_types ?? [], { webrtc: typeof RTCPeerConnection !== "undefined" && !!this.listen, hls: !!document.createElement("video").canPlayType("application/vnd.apple.mpegurl") });
    } catch { /* single pictures it is */ }
    let at = 0, again = 0, tried = 0;
    while (round === this.round) {
      const way = ways[at];
      if (way === "still") return this.stills(round, MOVING);
      let ready = false;
      // HLS takes a while: single pictures until then
      if (way === "hls") void this.stills(round, MOVING, () => ready);
      const ran = await this.play(way, round, () => (ready = true));
      ready = true;
      if (round !== this.round) return;
      // it never showed anything: the next way, HLS once more before that, because some browsers stumble over the first piece
      // of a stream. It stopped while running: once more, after a while
      if (!ran) { if (way !== "hls" || tried++) at++; }
      else { this._phase = this._picture ? "still" : "loading"; if (!(await this.wait(pause(again++), round))) return; }
    }
  }
  /** One try. Ends when nothing comes, or when what ran stops, and says whether it ever ran. */
  private play(way: "webrtc" | "hls", round: number, begun: () => void) {
    return new Promise<boolean>((done) => {
      const video = document.createElement("video"), mine: (() => void)[] = [];
      video.muted = video.defaultMuted = video.autoplay = video.playsInline = true;
      for (const name of ["muted", "playsinline", "aria-hidden"]) video.setAttribute(name, name === "aria-hidden" ? "true" : "");
      let shown = false, over = false, last = -1, stuck = 0;
      const end = () => {
        if (over) return;
        over = true;
        this.held.delete(end); clearTimeout(late); clearInterval(watch);
        for (const free of mine) free();
        video.pause(); video.srcObject = null; video.removeAttribute("src"); video.load(); video.remove();
        done(shown);
      };
      /** for something that has to be let go, also if it arrives after the end */
      const keep = (free: () => void) => { if (over) free(); else mine.push(free); };
      const late = setTimeout(() => { if (!shown) end(); }, PATIENCE[way]);
      const watch = setInterval(() => { if (!shown) return; stuck = video.currentTime === last ? stuck + 1 : 0; last = video.currentTime; if (stuck >= 3) end(); }, 2000);
      this.held.add(end);
      video.addEventListener("playing", () => { if (over || round !== this.round) return; shown = true; begun(); video.classList.add("on"); this._phase = "live"; });
      video.addEventListener("error", end); video.addEventListener("ended", end);
      this.renderRoot.querySelector(".video")!.append(video);
      void (way === "webrtc" ? this.webrtc(video, keep, () => over, end) : this.hls(video, () => over)).catch(end);
    });
  }
  private async hls(video: HTMLVideoElement, over: () => boolean) {
    const { url } = await this.ask!<{ url: string }>({ type: "camera/stream", entity_id: this.camera!.entity, format: "hls" });
    if (over()) return;
    video.src = url;
    await video.play().catch(() => {});
  }
  private async webrtc(video: HTMLVideoElement, keep: (free: () => void) => void, over: () => boolean, end: () => void) {
    const entity_id = this.camera!.entity, ask = this.ask!;
    const config = await ask<{ configuration?: RTCConfiguration; dataChannel?: string }>({ type: "camera/webrtc/get_client_config", entity_id });
    if (over()) return;
    const peer = new RTCPeerConnection(config.configuration), stream = new MediaStream(), ours: RTCIceCandidateInit[] = [], theirs: RTCIceCandidateInit[] = [];
    let session = "", described = false;
    keep(() => { peer.ontrack = peer.onicecandidate = peer.onconnectionstatechange = null; peer.close(); });
    if (config.dataChannel) peer.createDataChannel(config.dataChannel);
    // sound first, then picture: some cameras want it that way. It stays muted
    peer.addTransceiver("audio", { direction: "recvonly" });
    peer.addTransceiver("video", { direction: "recvonly" });
    const send = (candidate: RTCIceCandidateInit) => void ask({ type: "camera/webrtc/candidate", entity_id, session_id: session, candidate }).catch(() => {});
    const add = (c: RTCIceCandidateInit) => peer.addIceCandidate({ ...c, ...(c.sdpMid == null && c.sdpMLineIndex == null ? { sdpMLineIndex: 0 } : {}) }).catch(() => {});
    peer.ontrack = (e) => { stream.addTrack(e.track); if (video.srcObject !== stream) video.srcObject = stream; void video.play().catch(() => {}); };
    peer.onicecandidate = (e) => { if (!e.candidate) return; const c = e.candidate.toJSON(); if (session) send(c); else ours.push(c); };
    peer.onconnectionstatechange = () => { if (peer.connectionState === "failed" || peer.connectionState === "closed") end(); };
    const offer = await peer.createOffer();
    await peer.setLocalDescription(offer);
    if (over()) return;
    const unsubscribe = await this.listen!<Signal>(async (m) => {
      if (over()) return;
      try {
        if (m.type === "session") { session = m.session_id; ours.splice(0).forEach(send); }
        else if (m.type === "answer") { await peer.setRemoteDescription({ type: "answer", sdp: m.answer }); described = true; for (const c of theirs.splice(0)) await add(c); }
        else if (m.type === "candidate") { if (described) await add(m.candidate); else theirs.push(m.candidate); }
        else if (m.type === "error") end();
      } catch { end(); }
    }, { type: "camera/webrtc/offer", entity_id, offer: offer.sdp! });
    keep(() => void Promise.resolve(unsubscribe()).catch(() => {}));
  }

  // ------------------------------------------------------------------ what is to be seen

  updated(changed: Map<string, unknown>) {
    if (changed.has("camera") || changed.has("ent")) choose();
    if (this.camera && this.t) { this.setAttribute("role", "img"); this.setAttribute("aria-label", this.t("cam.live.of", this.camera.name)); }
  }
  private state(name: IconName, title: string, sub = "", waits = false) {
    return html`<div class="state ${waits ? "waits" : ""}">${icon(name, 26)}<b>${title}</b>${sub ? html`<small>${sub}</small>` : nothing}</div>`;
  }
  render() {
    const c = this.camera, t = this.t;
    if (!c || !t) return nothing;
    const resting = !!c.resting, off = !resting && (!this.reachable() || this._phase === "gone"), running = !resting && !off && (this._phase === "live" || this._phase === "still");
    const since = this.ent?.state === "unavailable" ? hm(this.ent.last_changed, this.lang) : "";
    return html`${this._picture && !resting && !off ? html`<img src=${this._picture} alt="">` : nothing}<div class="video" ?hidden=${resting || off}></div>
      ${resting ? this.state("guests", t("cam.resting")) : off ? this.state("camera", since ? t("cam.gone.since", since) : t("cam.gone"), t("cam.gone.sub"))
        : !this._picture && this._phase !== "live" ? this.state("camera", t("cam.loading"), "", true) : nothing}
      ${this.front && running ? html`<span class="badge">${t("cam.live")}</span>` : nothing}`;
  }
  static styles = [style, css`
    :host { display: block; position: relative; aspect-ratio: 16 / 9; overflow: hidden; border-radius: inherit; background: #0f0e0d; }
    img, video { position: absolute; inset: 0; display: block; width: 100%; height: 100%; object-fit: cover; } :host([front]) img, :host([front]) video { object-fit: contain; }
    video { opacity: 0; transition: opacity .4s var(--out); } video.on { opacity: 1; }
    .state { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 6px; padding: 14px; text-align: center; color: var(--dim); animation: appear .4s var(--out); }
    .state b { font-weight: 500; font-size: 14.5px; line-height: 1.3; color: var(--text); text-wrap: balance; } .state small { font-size: 12.5px; line-height: 1.4; text-wrap: balance; }
    .waits b { font-weight: 400; color: var(--dim); } .waits svg { animation: breathe 1.4s ease-in-out infinite alternate; }
    @keyframes appear { from { opacity: 0; } } @keyframes breathe { from { opacity: .35; } }
    .badge { position: absolute; right: 10px; top: 10px; display: flex; align-items: center; gap: 6px; height: 24px; padding: 0 10px; border-radius: 12px; background: rgba(0, 0, 0, .58); color: #fff; font-size: 12px; pointer-events: none; animation: appear .4s var(--out); }
    .badge::before { content: ""; width: 7px; height: 7px; border-radius: 50%; background: #ff5b4d; }
  `];
}
if (!customElements.get("tars-live")) customElements.define("tars-live", TarsLive);
declare global { interface HTMLElementTagNameMap { "tars-live": TarsLive } }
