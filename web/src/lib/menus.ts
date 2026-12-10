/** The top menu bar's model (AIPOCH's 文件 / 编辑 / 查看 / 帮助): menus made of items and separators. Pure, so web/tests can check it. */

export type MenuItem = {
  id: string;
  /** An English source string; the bar translates it. */
  label: string;
  /** Text that is already in the person's language (a project name inside a sentence). Shown instead of `label` when set. */
  text?: string;
  /** A keyboard hint shown on the right, for example "Ctrl B". */
  hint?: string;
  /** Shown with a check mark (a switch that is on). */
  checked?: boolean;
  disabled?: boolean;
  /** Left out of the menu (for example, a session action when no session is open). */
  hidden?: boolean;
  /** A link item opens this address; otherwise `run` is called. */
  href?: string;
  run?: () => void;
};
export type MenuEntry = MenuItem | "sep";
export type Menu = { id: string; label: string; items: MenuEntry[] };

/** The entries that can be shown: hidden items are dropped, and a separator never leads, trails or doubles up. */
export function visibleEntries(items: MenuEntry[]): MenuEntry[] {
  const kept = items.filter((e) => e === "sep" || !e.hidden);
  const out: MenuEntry[] = [];
  for (const e of kept) {
    if (e === "sep" && (out.length === 0 || out[out.length - 1] === "sep")) continue;
    out.push(e);
  }
  while (out.length && out[out.length - 1] === "sep") out.pop();
  return out;
}

/** The menus that still have something to show, each with its visible entries. A menu with nothing left is dropped. */
export function visibleMenus(menus: Menu[]): Menu[] {
  return menus
    .map((m) => ({ ...m, items: visibleEntries(m.items) }))
    .filter((m) => m.items.some((e) => e !== "sep"));
}

/** The next enabled item in a direction, wrapping around; -1 when every item is disabled. Used by the arrow keys. */
export function stepItem(items: MenuEntry[], from: number, dir: 1 | -1): number {
  const n = items.length;
  for (let k = 1; k <= n; k++) {
    const i = (((from + dir * k) % n) + n) % n;
    const e = items[i];
    if (e !== "sep" && !e.disabled) return i;
  }
  return -1;
}
