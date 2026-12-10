/**
 * A small signal between the screens that show the model list. Settings adds, removes, hides or switches models; the model menu next to
 * the send button (and any other copy of it on screen) listens and fetches the list again, so the menu never shows a stale choice.
 * The signal reaches the other tabs and windows of the app too (BroadcastChannel), so a chat window left open is updated as well.
 * Nothing is stored: the list always comes from the server.
 */

const EVENT = "biomni:models-changed";
const CHANNEL = "biomni-models";

function channel(): BroadcastChannel | null {
  if (typeof window === "undefined" || typeof BroadcastChannel === "undefined") return null;
  return new BroadcastChannel(CHANNEL);
}

// One channel per page; a message posted by this page is not delivered back to it, so the local event is the one this page hears.
const bus: BroadcastChannel | null = channel();

/** Tell every model menu on screen (and in other tabs) that the models, the active one or the reasoning effort has changed. */
export function modelsChanged(): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new Event(EVENT));
  bus?.postMessage("changed");
}

/** Call `fn` on every change. Returns the function that stops listening (for useEffect cleanup). */
export function onModelsChanged(fn: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  const onLocal = () => fn();
  const onOther = () => fn();
  window.addEventListener(EVENT, onLocal);
  bus?.addEventListener("message", onOther);
  return () => {
    window.removeEventListener(EVENT, onLocal);
    bus?.removeEventListener("message", onOther);
  };
}
