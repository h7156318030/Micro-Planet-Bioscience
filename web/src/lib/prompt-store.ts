import { useSyncExternalStore } from "react";

/** The question box's text, kept outside the page (performance, 2026-11-13). Typing re-renders only the composer that subscribes to
 *  it; before, every keystroke re-rendered the whole page, its history list and its conversation (about 50 ms a key in a long
 *  conversation). The page writes with `set`, which takes a value or an updater, like a React state setter. There is one question
 *  box, so one store is enough. */
let value = "";
const listeners = new Set<() => void>();

export const promptStore = {
  get: (): string => value,
  set: (next: string | ((prev: string) => string)): void => {
    const v = typeof next === "function" ? next(value) : next;
    if (v === value) return;
    value = v;
    listeners.forEach((l) => l());
  },
  subscribe: (listener: () => void): (() => void) => {
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
  },
};

/** The current text of the question box; the component re-renders when it changes, nothing else does. */
export function usePrompt(): string {
  return useSyncExternalStore(promptStore.subscribe, promptStore.get, () => "");
}
