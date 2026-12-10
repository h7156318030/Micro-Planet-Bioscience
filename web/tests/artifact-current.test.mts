// Of a conversation's versions only the current ones are results (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { keepCurrent, sameSubject, stemOf, type CurrentFile } from "../src/lib/artifact-current.ts";

const f = (name: string, mtime = 0): CurrentFile => ({ name, mtime, role: "final" });
const left = (groups: { artifacts: CurrentFile[] }[]) => groups.flatMap((g) => g.artifacts).filter((a) => a.role === "final").map((a) => a.name);

test("version words do not make a different file", () => {
  assert.equal(stemOf("汇报_v2.pptx"), stemOf("汇报_修订版.pptx"));
  assert.equal(sameSubject("主题二_内部培训.pptx", "主题二_演讲版.pptx"), true);
  assert.equal(sameSubject("周报.pptx", "基因治疗综述.pptx"), false);
});

test("within a task, previews and check notes go and the latest version stays", () => {
  const g = { artifacts: [f("汇报_v1.pptx", 1), f("汇报_v2.pptx", 2), f("逐页总览.jpg"), f("三轮复核记录.md"), f("plan.md")], code: "" };
  keepCurrent([g]);
  assert.deepEqual(left([g]), ["汇报_v2.pptx", "plan.md"]);
});

test("a later task replaces what it was built from, with its PDF; notes are replaced by newer notes only", () => {
  const first = { artifacts: [f("主题二_内部培训.pptx"), f("主题二_内部培训.pdf"), f("主题二_讲稿.md")], code: "" };
  const second = { artifacts: [f("主题二_演讲版.pptx")], code: "Presentation('主题二_内部培训.pptx')" };
  keepCurrent([first, second]);
  assert.deepEqual(left([first, second]), ["主题二_讲稿.md", "主题二_演讲版.pptx"]);
  const third = { artifacts: [f("主题二_终稿.pptx"), f("终稿_逐页讲稿.md")], code: "", seen: "files: 主题二_演讲版.pptx" };
  keepCurrent([first, second, third]);
  assert.deepEqual(left([first, second, third]), ["主题二_终稿.pptx", "终稿_逐页讲稿.md"]);
});

test("unrelated deliverables of one conversation all stay, even when a later task saw the folder", () => {
  const first = { artifacts: [f("周报.pptx"), f("样本统计.xlsx")], code: "" };
  const second = { artifacts: [f("基因治疗综述.pptx")], code: "", seen: "周报.pptx 样本统计.xlsx" };
  keepCurrent([first, second]);
  assert.deepEqual(left([first, second]), ["周报.pptx", "样本统计.xlsx", "基因治疗综述.pptx"]);
});

test("a task that only made a check list keeps it", () => {
  const g = { artifacts: [f("版式核查.md")], code: "" };
  keepCurrent([g]);
  assert.deepEqual(left([g]), ["版式核查.md"]);
});
