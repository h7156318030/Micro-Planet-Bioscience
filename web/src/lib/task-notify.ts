// Which tasks just finished or failed, from two snapshots of the conversation list. Pure, so the rule can be tested without the page.

export type Seen = { id: string; title: string; status?: string | null };
export type Notice = { id: string; title: string; kind: "done" | "failed" };

const FINISHED = new Set(["done", "error"]);
const STOPPED = new Set(["done", "error", "cancelled"]);

/** The status of each conversation, keyed by id: the snapshot the next poll is compared with. */
export function snapshot(list: Seen[]): Map<string, string> {
  return new Map(list.map((c) => [c.id, c.status ?? ""]));
}

/**
 * A notice for each conversation that was still going at the previous snapshot and has now finished or failed. A conversation
 * first seen already finished gives no notice, so opening the app does not replay old results.
 */
export function finishedSince(previous: Map<string, string>, list: Seen[]): Notice[] {
  const out: Notice[] = [];
  for (const c of list) {
    const before = previous.get(c.id);
    const now = c.status ?? "";
    if (!before || STOPPED.has(before) || !FINISHED.has(now)) continue;
    out.push({ id: c.id, title: c.title, kind: now === "done" ? "done" : "failed" });
  }
  return out;
}
