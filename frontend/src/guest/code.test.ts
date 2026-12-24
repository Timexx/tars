import { describe, expect, it } from "vitest";
import { codeOf, fromHash } from "./code";

const secret = "Ab1_-".padEnd(43, "x"), here = "https://home.example.org";

describe("codes", () => {
  it("stand behind the #", () => {
    expect(fromHash(`#c=${secret}`)).toEqual({ code: secret });
    expect(fromHash(`#t=${secret}`)).toEqual({ ticket: secret });
  });
  it("have 43 characters of a known kind", () => {
    for (const hash of ["", "#", "#c=", `#c=${secret}x`, `#c=${secret.slice(1)}`, `#c=${secret.slice(2)}+/`, `#x=${secret}`, `#c=${secret}&t=1`]) expect(fromHash(hash)).toEqual({});
  });
  it("are only taken from a code of this page", () => {
    expect(codeOf(`${here}/guest#c=${secret}`, here)).toBe(secret);
    for (const other of [
      `https://elsewhere.example.org/guest#c=${secret}`, `http://home.example.org/guest#c=${secret}`, `${here}:8443/guest#c=${secret}`, `${here}/other#c=${secret}`, `${here}/guest/x#c=${secret}`,
      `${here}/guest?a=1#c=${secret}`, `${here}/guest#t=${secret}`, `${here}/guest`, `https://someone@home.example.org/guest#c=${secret}`, "javascript:alert(1)", "WIFI:T:WPA;S:x;P:y;;", secret,
    ]) expect(codeOf(other, here), other).toBeNull();
  });
});
