// The only way to the server. Neutral: it goes into `start` as well.

export interface Answer {
  /** 0: no connection */
  status: number;
  data: Record<string, unknown>;
}
export type Server = (what: "state" | "connect" | "move" | "do", body: object) => Promise<Answer>;

export const post: Server = async (what, body) => {
  try {
    const got = await fetch(`/guest/api/${what}`, {
      method: "POST", credentials: "same-origin", cache: "no-store", body: JSON.stringify(body),
      // the header only our own page can send without asking first, see door.py
      headers: { "Content-Type": "application/json", "X-Guest-Page": "1" },
      signal: AbortSignal.timeout?.(12_000),
    });
    return { status: got.status, data: await got.json().catch(() => ({})) };
  } catch {
    return { status: 0, data: {} };
  }
};
