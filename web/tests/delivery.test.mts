// The results of a task are the files it was asked for: what it hands over, else the kinds the requests name (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { askedKinds } from "../src/lib/artifact-current.ts";
import { artifactGroups, eventFiles } from "../src/lib/artifact-groups.ts";

const dir = "C:/Workspace/results/abc";
const art = (name: string) => ({ name, path: `${dir}/${name}`, kind: "text" });
const obs = (...names: string[]) => ({ seq: 1, ts: 1, type: "observation", text: "", files: [], artifacts: names.map(art) });
const results = (turns: unknown[]) => artifactGroups(turns as never).flatMap((g) => g.artifacts).filter((a) => a.role === "final").map((a) => a.name).sort();

test("what a task hands over is the result, whatever else it wrote or named", () => {
  const turn = {
    id: "t", prompt: "做一个汇报 PPT", created: 1,
    events: [obs("汇报.pptx", "验收材料.zip", "总览.jpg", "记录.md"), { seq: 2, ts: 2, type: "deliver", files: [], artifacts: [art("汇报.pptx")] },
      { seq: 3, ts: 3, type: "answer", text: "见 汇报.pptx、验收材料.zip、记录.md" }],
  };
  assert.deepEqual(results([turn]), ["汇报.pptx"]);
});

test("the list and its counts name the same files as the groups: the plan and a handed-over file come with their own events", () => {
  const events = [
    { seq: 1, ts: 1, type: "plan", steps: [], artifacts: [art("plan.md")] },
    obs("数据.csv", "屏幕.png"),
    { seq: 3, ts: 3, type: "deliver", files: [], artifacts: [art("结果.xlsx")] },
  ];
  assert.deepEqual(eventFiles(events as never, (a) => !a.name.startsWith("屏幕")).map((a) => a.name), ["plan.md", "数据.csv", "结果.xlsx"]);
  assert.deepEqual(results([{ id: "t", prompt: "做一个表", created: 1, events }]), ["plan.md", "结果.xlsx"]);
});

test("an empty hand-over means no result file", () => {
  const turn = { id: "t", prompt: "什么是 PCR", created: 1, events: [obs("notes.md"), { seq: 2, ts: 2, type: "deliver", files: [], artifacts: [] }] };
  assert.deepEqual(results([turn]), []);
});

test("without a hand-over, only the kinds the requests ask for stay; an archive only when asked", () => {
  const turn = { id: "t", prompt: "把这个汇报做成 PPT", created: 1, events: [obs("汇报.pptx", "验收材料.zip", "记录.md", "图.png")] };
  assert.deepEqual(results([turn]), ["汇报.pptx"]);
  assert.deepEqual(results([{ ...turn, prompt: "做 PPT 并打包成 zip" }]), ["汇报.pptx", "验收材料.zip"]);
  assert.deepEqual(results([{ ...turn, prompt: "分析一下这些数据" }]), ["图.png", "汇报.pptx", "记录.md"].filter((n) => n !== "记录.md").sort());
});

test("pictures inside a document are not a request for picture files", () => {
  assert.deepEqual([...askedKinds(["PPT 需要详细的法规及配图"])], ["deck"]);
  assert.deepEqual([...askedKinds(["帮我画图并导出 Excel 表格"])].sort(), ["picture", "table"]);
});
