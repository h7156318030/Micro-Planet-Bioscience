import { test } from "node:test";
import assert from "node:assert/strict";
import { shownProjects, shownSessions, shownSkills, topCategories, type HomeProject, type HomeSession, type StartSkill } from "../src/lib/home-lists.ts";
import { canMoveRuns, projectChoice, resultsPlace } from "../src/lib/schedule-project.ts";

const projects: HomeProject[] = [
  { id: "quick", name: "Quick task", count: 3, updated: 1 },
  { id: "a", name: "CAR-T", count: 9, updated: 5 },
  { id: "b", name: "倍竺生物", count: 2, updated: 9 },
  { id: "c", name: "旧项目", count: 1, updated: 7, archived: true },
];
const nameOf = (p: HomeProject) => p.name;
const ids = (list: { id: string }[]) => list.map((x) => x.id);

test("projects are searched, split into in use and archived, and ordered with the default first", () => {
  assert.deepEqual(ids(shownProjects(projects, { query: "", view: "active", sort: "recent", nameOf })), ["quick", "b", "a"]);
  assert.deepEqual(ids(shownProjects(projects, { query: "", view: "active", sort: "sessions", nameOf })), ["quick", "a", "b"]);
  assert.deepEqual(ids(shownProjects(projects, { query: " car-t ", view: "active", sort: "name", nameOf })), ["a"]);
  assert.deepEqual(ids(shownProjects(projects, { query: "", view: "archived", sort: "recent", nameOf })), ["c"]);
});

const sessions: HomeSession[] = [
  { id: "1", title: "肿瘤药物", updated: 1, projectId: "a", status: "done" },
  { id: "2", title: "天气", updated: 4, projectId: "b", status: "error" },
  { id: "3", title: "旧项目里的", updated: 3, projectId: "c", status: "done" },
  { id: "4", title: "归档的会话", updated: 2, projectId: "a", status: "done", archived: true },
  { id: "5", title: "正在跑", updated: 5, projectId: "quick", status: "running" },
];
const look = (o: Partial<Parameters<typeof shownSessions>[1]>) => ids(shownSessions(sessions, { query: "", project: "all", state: "all", archivedProjects: new Set(["c"]), ...o }));

test("sessions are filtered by project and state; archived ones show only when asked for", () => {
  assert.deepEqual(look({}), ["5", "2", "1"]);
  assert.deepEqual(look({ state: "failed" }), ["2"]);
  assert.deepEqual(look({ state: "running" }), ["5"]);
  assert.deepEqual(look({ state: "archived" }), ["4"]);
  assert.deepEqual(look({ project: "c" }), ["3"]);
  assert.deepEqual(look({ project: "a" }), ["1"]);
});

test("a search matches titles, and the sessions a content search found", () => {
  assert.deepEqual(look({ query: "天气" }), ["2"]);
  assert.deepEqual(look({ query: "PD-1", found: new Set(["1", "4"]) }), ["1"]);
  assert.deepEqual(look({ query: "没有这个" }), []);
});

const skill = (id: string, over: Partial<StartSkill> = {}): StartSkill => ({ id, title: id, description: "", category: "Office", source: "builtin", enabled: true, ...over });
const skills = [skill("zeta"), skill("mine-one", { source: "mine", category: "research" }), skill("often"), skill("off", { enabled: false }), skill("draft", { status: "candidate" })];

test("skills in use are offered, the most used first, then the user's own", () => {
  assert.deepEqual(ids(shownSkills(skills, { query: "", category: "all", used: { often: 4 } })), ["often", "mine-one", "zeta"]);
  assert.deepEqual(ids(shownSkills(skills, { query: "", category: "mine", used: {} })), ["mine-one"]);
  assert.deepEqual(ids(shownSkills(skills, { query: "zet", category: "all", used: {} })), ["zeta"]);
  assert.deepEqual(topCategories(skills), ["Office", "research"]);
});

test("a schedule names a project only when one was chosen, and says where its runs go", () => {
  assert.deepEqual(projectChoice({}), { project_mode: "own", project_id: null });
  assert.deepEqual(projectChoice({ project_mode: "own", project_id: "p1" }), { project_mode: "own", project_id: null });
  assert.deepEqual(projectChoice({ project_mode: "existing", project_id: "p1" }), { project_mode: "existing", project_id: "p1" });
  const t = (s: string) => s;
  assert.equal(resultsPlace({ project_mode: "own", project_name: "" }, t), "A project of its own, made at the next run");
  assert.equal(resultsPlace({ project_mode: "existing", project_name: "X" }, t), "");
  assert.equal(canMoveRuns({ project_mode: "own", history: [{ time: 1, status: "started", conversation_id: "c" }], last_conversation_id: null }), true);
  assert.equal(canMoveRuns({ project_mode: "own", own_project: "p", history: [], last_conversation_id: "c" }), false);
  assert.equal(canMoveRuns({ project_mode: "shared", history: [], last_conversation_id: "c" }), true);
  assert.equal(canMoveRuns({ project_mode: "own", history: [], last_conversation_id: null }), false);
});
