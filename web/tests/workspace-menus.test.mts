// The workspace's menus (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { visibleMenus } from "../src/lib/menus.ts";
import { buildMenus, type MenuDeps } from "../src/lib/workspace-menus.ts";

const noop = () => {};
const deps = (over: Partial<MenuDeps> = {}): MenuDeps => ({
  t: (k) => k,
  hasSession: false,
  running: false,
  hasTurns: false,
  sessionId: null,
  sidebarShown: true,
  sidePanelShown: true,
  panels: {},
  projects: [{ id: "quick", name: "Quick task" }, { id: "p1", name: "CAR-T" }],
  currentProjectId: "quick",
  auditHref: null,
  actions: { newTask: noop, newProject: noop, search: noop, rename: noop, moveTo: noop, replay: noop, share: noop, researchVideo: noop, notesAndCompute: noop, toggleSidebar: noop, toggleSidePanel: noop, swapColumns: noop, resetColumns: noop, setPanel: noop, shortcuts: noop, openSettings: noop },
  ...over,
});
const ids = (d: MenuDeps) => visibleMenus(buildMenus(d)).map((m) => m.id);
const itemIds = (d: MenuDeps, menu: string) =>
  (visibleMenus(buildMenus(d)).find((m) => m.id === menu)?.items ?? []).map((e) => (e === "sep" ? "-" : e.id));

test("without a session there is no Session menu", () => {
  assert.deepEqual(ids(deps()), ["file", "view", "help"]);
});

test("with a session the Session menu lists the actions that used to crowd the header", () => {
  const d = deps({ hasSession: true, hasTurns: true, sessionId: "s1", auditHref: "/audit/s1" });
  assert.deepEqual(ids(d), ["file", "session", "view", "help"]);
  assert.deepEqual(itemIds(d, "session"), ["rename", "move-p1", "-", "notebook", "replay", "video", "share", "audit", "-", "notes"]);
});

test("a running session cannot be replayed, shared or exported", () => {
  const d = deps({ hasSession: true, hasTurns: true, sessionId: "s1", auditHref: "/a", running: true });
  const session = visibleMenus(buildMenus(d)).find((m) => m.id === "session")!;
  const off = session.items.filter((e) => e !== "sep" && e.disabled).map((e) => (e as { id: string }).id);
  assert.deepEqual(off, ["replay", "video", "share", "audit"]);
});

test("Move to lists the other projects by name, never the current one", () => {
  const d = deps({ hasSession: true, sessionId: "s1", currentProjectId: "p1" });
  const move = (visibleMenus(buildMenus(d)).find((m) => m.id === "session")!.items as { id: string; text?: string }[]).filter((e) => e.id?.startsWith("move-"));
  assert.deepEqual(move.map((e) => e.text), ["Move to: Quick task"]);
});

test("the View menu shows each side panel tab as a switch; one that is off has no check", () => {
  const view = visibleMenus(buildMenus(deps({ panels: { browser: false } }))).find((m) => m.id === "view")!;
  const browser = view.items.find((e) => e !== "sep" && e.id === "panel-browser");
  const files = view.items.find((e) => e !== "sep" && e.id === "panel-results");
  assert.equal(browser !== "sep" && browser?.checked, false);
  assert.equal(files !== "sep" && files?.checked, true);
});
