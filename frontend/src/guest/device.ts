// Which phone this is, only to say how its browser puts a page on the home screen. Pure, see device.test.ts.

export interface Device {
  os: "ios" | "android" | "other";
  browser: "safari" | "chrome" | "samsung" | "other";
  /** the major version of the browser. iOS freezes its own in the name, Safari says it here */
  version: number;
  tablet: boolean;
}

export function deviceOf(agent: string, touchPoints = 0): Device {
  // an iPad says it is a Mac, only its touch screen gives it away
  const iPad = /iPad/.test(agent) || (/Macintosh/.test(agent) && touchPoints > 1);
  const ios = iPad || /iPhone|iPod/.test(agent), android = !ios && /Android/.test(agent);
  const found = (name: RegExp) => Number(name.exec(agent)?.[1] ?? 0);
  const device = (browser: Device["browser"], version: number): Device => ({ os: ios ? "ios" : android ? "android" : "other", browser, version, tablet: iPad || (android && !/Mobile/.test(agent)) });
  if (/SamsungBrowser/.test(agent)) return device("samsung", found(/SamsungBrowser\/(\d+)/));
  if (/CriOS/.test(agent)) return device("chrome", found(/CriOS\/(\d+)/));
  // the others say "Safari" or "Chrome" as well
  if (/FxiOS|EdgiOS|OPiOS|OPT\/|GSA\/|DuckDuckGo|Instagram|FBAN|FBAV|Line\/|EdgA|Edg\/|OPR\/|Firefox|; wv\)/.test(agent)) return device("other", 0);
  if (/Chrome\//.test(agent)) return device("chrome", found(/Chrome\/(\d+)/));
  // a view inside another app on iOS has no "Version/": it can't add anything, and gets the general advice
  if (/Version\/[\d.]+.*Safari/.test(agent)) return device("safari", found(/Version\/(\d+)/));
  return device("other", 0);
}

/** Which instructions fit. null: a computer, there is no home screen to speak of. */
export type Way = "ios26" | "ios" | "iosChrome" | "iosOther" | "samsung" | "android";
export function wayOf({ os, browser, version }: Device): Way | null {
  if (os === "ios") return browser === "safari" ? (version >= 26 ? "ios26" : "ios") : browser === "chrome" ? "iosChrome" : "iosOther";
  if (os === "android") return browser === "samsung" ? "samsung" : "android";
  return null;
}
