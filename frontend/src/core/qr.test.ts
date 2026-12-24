import jsQR from "jsqr";
import { describe, expect, it } from "vitest";
import { qr, qrPath } from "./qr";

/** Takes a picture of it, with the light border, and reads it. */
function read(text: string): string | undefined {
  const rows = qr(text), scale = 4, border = 4, size = (rows.length + border * 2) * scale, picture = new Uint8ClampedArray(size * size * 4).fill(255);
  rows.forEach((row, y) => row.forEach((on, x) => { if (on) for (let dy = 0; dy < scale; dy++) for (let dx = 0; dx < scale; dx++) { const at = (((y + border) * scale + dy) * size + (x + border) * scale + dx) * 4; picture[at] = picture[at + 1] = picture[at + 2] = 0; } }));
  return jsQR(picture, size, size)?.data;
}

describe("QR codes", () => {
  it("can be read by somebody else", () => {
    for (const text of ["a", "https://home.example.org/guest#c=Zm9vYmFyYmF6Zm9vYmFyYmF6Zm9vYmFyYmF6Zm9vYmFyYmE", "WIFI:T:WPA;S:Demo Guest;P:not\\;a\\:real\\\\one;;", "Gästezimmer für Übernachtung"]) expect(read(text)).toBe(text);
  });
  it("in every size there is", () => {
    // the longest text of each version, and the first that needs the next one
    for (const n of [14, 15, 26, 27, 42, 43, 62, 63, 84, 85, 106, 107, 122, 123, 152, 153, 180, 181, 213, 214, 251, 252, 287, 288, 331, 332, 362, 363, 412, 413, 450, 451, 504, 505, 560, 561, 624, 625, 666]) {
      const text = Array.from({ length: n }, (_, i) => String.fromCharCode(33 + ((i * 47 + n) % 90))).join("");
      expect(read(text), String(n)).toBe(text);
    }
  });
  it("says no to what does not fit", () => { expect(() => qr("x".repeat(667))).toThrow(); });
  it("becomes one path", () => { expect(qrPath([[true, true, false, true], [false, false, false, false]])).toBe("M0 0h2v1h-2zM3 0h1v1h-1z"); });
});
