// Reading codes and addresses. Pure, and neutral: it goes into `start` and `camera`.

/** 32 bytes of chance, as the server writes them. */
const SECRET = /^[A-Za-z0-9_-]{43}$/;

/** What stands behind the `#`: a code (`#c=`) or the ticket for the home screen of an iPhone (`#t=`). */
export function fromHash(hash: string): { code?: string; ticket?: string } {
  const found = /^#([ct])=(.*)$/.exec(hash);
  if (!found || !SECRET.test(found[2])) return {};
  return found[1] === "c" ? { code: found[2] } : { ticket: found[2] };
}

/** The code in the text of a scanned picture, only if it is one of this page. Nothing is ever opened. */
export function codeOf(text: string, origin: string): string | null {
  let url: URL;
  try { url = new URL(text); } catch { return null; }
  if (url.origin !== origin || url.pathname !== "/guest" || url.search || url.username) return null;
  return fromHash(url.hash).code ?? null;
}
