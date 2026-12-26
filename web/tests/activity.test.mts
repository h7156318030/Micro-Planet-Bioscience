// The line above the composer, and which files of a task are its results (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { activitySummary, runningAgents, since } from "../src/lib/activity.ts";
import { artifactGroups } from "../src/lib/artifact-groups.ts";

test("sub-agents show while they work and leave when they end", () => {
  const events = [
    { type: "subagent", id: "a", status: "running", title: "查法规", ts: 10 },
    { type: "subagent", id: "b", status: "running", task: "read the papers", ts: 11 },
    { type: "subagent", id: "a", status: "done" },
  ];
  assert.deepEqual(runningAgents(events), [{ id: "b", title: "read the papers", started: 11 }]);
  assert.equal(since(10, 55), "45 s");
  assert.equal(since(10, 200), "3 min");
});

test("a finished job is no notice; a running one and a fresh failure are", () => {
  const jobs = [{ id: "1", status: "done", ended: 99 }, { id: "2", status: "running" }, { id: "3", status: "failed", ended: 90 }, { id: "4", status: "failed", ended: -5000 }];
  const s = activitySummary(jobs, [], 100);
  assert.deepEqual([s.running.map((j) => j.id), s.failed.map((j) => j.id)], [["2"], ["3"]]);
  assert.deepEqual(activitySummary(jobs, ["3"], 100).failed, []);
});

const art = (path: string) => ({ name: path.split("/").pop()!, path, kind: "text" });

test("when the answer names the deliverables, only they are results and plan.md stays in working files", () => {
  const dir = "C:/Workspace/results/abc";
  const turn = {
    id: "t",
    prompt: "做 PPT",
    created: 1,
    events: [
      { seq: 0, ts: 1, type: "plan", steps: [], artifacts: [art(`${dir}/plan.md`)] },
      {
        seq: 1, ts: 1, type: "observation", text: "", files: [],
        artifacts: [art(`${dir}/汇报.pptx`), art(`${dir}/旧版.pptx`), art(`${dir}/逐页对照.png`), art(`${dir}/work/render.pdf`), art(`${dir}/assets/fig1.png`),
          art("C:/Workspace/assets/aav/fig1.png"), art("C:/Workspace/library/FDA.pdf")],
      },
      { seq: 2, ts: 2, type: "answer", text: "交付文件：汇报.pptx" },
    ] as never[],
  };
  const roles = Object.fromEntries(artifactGroups([turn])[0].artifacts.map((a) => [a.path.replace(dir + "/", ""), a.role]));
  assert.deepEqual(Object.entries(roles).filter(([, r]) => r === "final").map(([p]) => p).sort(), ["汇报.pptx"]);
});

test("when the answer names none, documents and pictures of the task are results, downloaded sources are not", () => {
  const dir = "C:/Workspace/results/abc";
  const turn = {
    id: "t", prompt: "画图", created: 1,
    events: [{ seq: 1, ts: 1, type: "observation", text: "", files: [], artifacts: [art(`${dir}/volcano.png`), art(`${dir}/sources/paper.pdf`), art("C:/Workspace/library/a.pdf")] }] as never[],
  };
  assert.deepEqual(artifactGroups([turn])[0].artifacts.filter((a) => a.role === "final").map((a) => a.name), ["volcano.png"]);
});
