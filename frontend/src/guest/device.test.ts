import { describe, expect, it } from "vitest";
import { deviceOf, wayOf } from "./device";

const AGENT = {
  safari26: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Mobile/15E148 Safari/604.1",
  safari18: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Mobile/15E148 Safari/604.1",
  iosChrome: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/140.0.7339.101 Mobile/15E148 Safari/604.1",
  iosFirefox: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) FxiOS/142.0 Mobile/15E148 Safari/605.1.15",
  iosInApp: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148",
  iPad: "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Safari/605.1.15",
  samsung: "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) SamsungBrowser/28.0 Chrome/130.0.0.0 Mobile Safari/537.36", // privacy: allow ip-address (a browser version)
  android: "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Mobile Safari/537.36", // privacy: allow ip-address (a browser version)
  androidFirefox: "Mozilla/5.0 (Android 15; Mobile; rv:142.0) Gecko/142.0 Firefox/142.0",
  androidTablet: "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36", // privacy: allow ip-address (a browser version)
  windows: "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36", // privacy: allow ip-address (a browser version)
};

describe("which phone", () => {
  it.each([
    ["safari26", "ios", "safari", 26, "ios26"],
    ["safari18", "ios", "safari", 18, "ios"],
    ["iosChrome", "ios", "chrome", 140, "iosChrome"],
    ["iosFirefox", "ios", "other", 0, "iosOther"],
    ["iosInApp", "ios", "other", 0, "iosOther"],
    ["samsung", "android", "samsung", 28, "samsung"],
    ["android", "android", "chrome", 140, "android"],
    ["androidFirefox", "android", "other", 0, "android"],
    ["windows", "other", "chrome", 140, null],
  ] as const)("%s", (name, os, browser, version, way) => {
    const device = deviceOf(AGENT[name], name === "windows" ? 0 : 5);
    expect(device).toMatchObject({ os, browser, version });
    expect(wayOf(device)).toBe(way);
  });
  it("tells an iPad from a Mac by its touch screen", () => {
    expect(deviceOf(AGENT.iPad, 5)).toMatchObject({ os: "ios", tablet: true, version: 26 });
    expect(deviceOf(AGENT.iPad, 0)).toMatchObject({ os: "other", tablet: false });
  });
  it("knows a tablet with Android", () => { expect(deviceOf(AGENT.androidTablet, 5).tablet).toBe(true); });
});
