// Reading a code with the camera, over the whole screen. Neutral like `start`: strangers can get it while a code is shown.
// Pictures are looked at here and nowhere else, and whatever a code says is never opened.
import jsQR from "jsqr";
import { codeOf } from "./code";
import { neutral, type Lang } from "./words";

/** Looking a few times a second is enough, and the phone stays cool. */
const EVERY = 160, SMALL = 640;

const CSS = `
.q{position:fixed;inset:0;z-index:50;background:#000;color:#fff;font:16px/1.45 "Geist Variable",system-ui,sans-serif;touch-action:none}
.q video{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}
.q .f{position:absolute;left:50%;top:45%;width:min(70vw,46vh,340px);aspect-ratio:1;transform:translate(-50%,-50%);border-radius:30px;box-shadow:0 0 0 200vmax rgba(0,0,0,.55),inset 0 0 0 3px rgba(255,255,255,.92)}
.q p{position:absolute;left:24px;right:24px;margin:0;color:#fff;text-align:center;text-wrap:balance;text-shadow:0 1px 8px rgba(0,0,0,.8)}
.q .h{top:calc(28px + env(safe-area-inset-top));font-size:20px}
.q .s{bottom:calc(112px + env(safe-area-inset-bottom));color:#ffd9b5}
.q .d{top:40%}
/* the page around it has its own look for buttons, so everything is said here */
.q button{position:absolute;left:0;right:0;bottom:calc(28px + env(safe-area-inset-bottom));width:fit-content;margin:0 auto;min-height:54px;min-width:180px;border:0;border-radius:27px;padding:0 28px;background:#f2efe9;color:#141311;font:inherit;font-weight:500;cursor:pointer}
.q button:focus-visible{outline:2px solid #fff;outline-offset:3px}`;

/** The code that was read, or null if they gave up. */
export function scan(lang: Lang): Promise<string | null> {
  const t = neutral(lang), before = document.activeElement as HTMLElement | null;
  const box = document.createElement("div");
  box.className = "q";
  box.setAttribute("role", "dialog");
  box.setAttribute("aria-modal", "true");
  box.setAttribute("aria-label", t("hold"));
  box.innerHTML = `<style>${CSS}</style><video muted playsinline></video><i class="f"></i><p class="h"></p><p class="s" role="status"></p><button type="button"></button>`;
  const [video, head, said, cancel] = ["video", ".h", ".s", "button"].map((s) => box.querySelector(s)) as [HTMLVideoElement, HTMLElement, HTMLElement, HTMLButtonElement];
  head.textContent = t("hold");
  cancel.textContent = t("cancel");

  return new Promise((resolve) => {
    let stream: MediaStream | undefined, timer = 0, closed = false;
    const canvas = document.createElement("canvas"), draw = canvas.getContext("2d", { willReadFrequently: true })!;

    const off = () => { clearTimeout(timer); stream?.getTracks().forEach((track) => track.stop()); stream = undefined; };
    const close = (code: string | null) => {
      if (closed) return;
      closed = true;
      off();
      removeEventListener("pagehide", gone);
      document.removeEventListener("visibilitychange", seen);
      box.remove();
      before?.focus?.({ preventScroll: true });
      resolve(code);
    };
    const gone = () => close(null);

    const look = () => {
      const w = video.videoWidth, h = video.videoHeight;
      if (w && h) {
        const k = Math.min(1, SMALL / Math.max(w, h));
        canvas.width = Math.round(w * k);
        canvas.height = Math.round(h * k);
        draw.drawImage(video, 0, 0, canvas.width, canvas.height);
        const found = jsQR(draw.getImageData(0, 0, canvas.width, canvas.height).data, canvas.width, canvas.height, { inversionAttempts: "dontInvert" });
        if (found?.data) {
          const code = codeOf(found.data, location.origin);
          if (code) { navigator.vibrate?.(8); return close(code); }
          said.textContent = t("other");
        }
      }
      timer = window.setTimeout(look, EVERY);
    };

    const on = async () => {
      try {
        const got = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" }, audio: false });
        // closed or hidden while the phone was asking
        if (closed || document.hidden) return got.getTracks().forEach((track) => track.stop());
        off();
        stream = got;
        video.srcObject = got;
        await video.play().catch(() => {});
        look();
      } catch {
        if (closed) return;
        box.querySelector(".f")?.remove();
        video.remove();
        head.textContent = t("denied");
        const more = document.createElement("p");
        more.className = "d";
        more.textContent = t("deniedSub");
        head.after(more);
      }
    };
    // the camera never runs while nobody can see the page
    const seen = () => { if (document.hidden) off(); else if (!stream && video.isConnected) void on(); };

    cancel.addEventListener("click", () => close(null));
    box.addEventListener("keydown", (e) => { if (e.key === "Escape") close(null); if (e.key === "Tab") { e.preventDefault(); cancel.focus(); } });
    addEventListener("pagehide", gone);
    document.addEventListener("visibilitychange", seen);
    document.body.append(box);
    cancel.focus({ preventScroll: true });
    void on();
  });
}
