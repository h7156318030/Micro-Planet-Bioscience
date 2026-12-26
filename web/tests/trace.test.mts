// The number check on answers (lib/trace.ts): which numbers an answer states, and which of them the tool output does not contain.
import { test } from "node:test";
import assert from "node:assert/strict";
import { numbersIn, observationTexts, untraceable } from "../src/lib/trace.ts";

test("years, small counts, code and links are not claims", () => {
  const found = numbersIn("In 2024 three runs gave 92.5% of cells, see `x=45.6` and https://a.org/12.34 with 88.1 units.");
  assert.deepEqual(found.sort(), ["88.1", "92.5%"].sort());
});

test("thousands separators and units are normalised", () => {
  assert.deepEqual(numbersIn("We counted 1,234 cells and a 45 mg dose.").sort(), ["1,234", "45 mg"].sort());
});

test("a number the tool output contains is traced, whatever its separators", () => {
  const r = untraceable("Dose 45 mg and 1,234 cells, 99.9945% removal.", ["dose: 45 mg", "cells 1234", "removal 99.9945 %"]);
  assert.equal(r.checked, 3);
  assert.deepEqual(r.missing, []);
});

test("a number that appears nowhere in the sources is reported", () => {
  const r = untraceable("The yield was 37.5% from 1234 cells.", ["yield 12.0%", "cells 1234"]);
  assert.deepEqual(r.missing, ["37.5%"]);
});

test("with no sources at all, every checked number is reported", () => {
  const r = untraceable("Concentration 250 nM.", []);
  assert.deepEqual(r.missing, ["250 nM"]);
});

test("a PMID the tool output does not contain is reported as written, and its digits are not counted as a number", () => {
  const answer = "The trial is described in PMID: 43014307 and the dose was 45 mg.";
  const r = untraceable(answer, ["dose: 45 mg", "search hit pmid 99887766"]);
  assert.equal(r.checked, 2);
  assert.deepEqual(r.missing, ["PMID: 43014307"]);
});

test("a PMID that appears in the tool output is traced, but a longer number that contains it is not", () => {
  assert.deepEqual(untraceable("See PMID 43014307.", ["\"pmid\": 43014307"]).missing, []);
  assert.deepEqual(untraceable("See PMID 4301430.", ["\"pmid\": 43014307"]).missing, ["PMID 4301430"]);
});

test("a DOI is matched case-insensitively and a sentence full stop after it is not part of it", () => {
  const r = untraceable("The paper (doi 10.1038/S41586-020-2649-2.) reports the effect.", ["DOI: 10.1038/s41586-020-2649-2"]);
  assert.equal(r.checked, 1);
  assert.deepEqual(r.missing, []);
  assert.deepEqual(untraceable("See 10.1000/xyz123 for details.", []).missing, ["10.1000/xyz123"]);
});

test("citations are found in the answer and their numbers are not checked as figures", () => {
  assert.deepEqual(numbersIn("PMID 43014307 and doi 10.1038/s41586-020-2649-2 reported 12 mg."), ["12 mg"]);
});

test("section and step numbers are labels, not claims", () => {
  const answer = [
    "进度：3 步中已完成 1 步。",
    "3.2 补全实验设计",
    "- 4.3 整理临床信息",
    "**5.3** 结论",
    "见步骤 4.5 和 section 3.2，图 2.1 也一样；相关条目 3.2, 3.3, 4.2, 4.3。",
    "The effect was 92.5% in 1,204 cells.",
  ].join("\n");
  assert.deepEqual(numbersIn(answer), ["92.5%", "1,204"]);
});

test("a real decimal in prose is still checked", () => {
  assert.deepEqual(numbersIn("The ratio was 3.2 to 1 and p = 0.041."), ["3.2", "0.041"]);
});

test("a date is not a figure: the day of a search was reported as 26 not found", () => {
  assert.deepEqual(numbersIn("查询日期：2026-11-26。检索时间 2026年11月26日 14:05，更新于 Nov 26, 2026 和 11月3日。"), []);
  assert.deepEqual(numbersIn("2026-11-26 的结果显示 45 mg。"), ["45 mg"]);
});

test("figures from a search result and from the question are traced; a task whose search text was not kept reports no figure", () => {
  const kept = observationTexts([{ type: "tool", text: "scores 10 points higher", results: [{ title: "t", url: "u", snippet: "s" }] }], "比较 37 个样本");
  assert.deepEqual(untraceable("高 10 分，共 37 个样本。", kept).missing, []);
  const unkept = observationTexts([{ type: "tool", text: "", results: [{ title: "t", url: "u", snippet: "s" }] }], "q");
  assert.deepEqual(untraceable("高 10 分，PMID 43014307。", unkept).missing, ["PMID 43014307"]);
  assert.deepEqual(observationTexts([{ type: "code" }], "37"), []);
});

test("scientific notation mantissas are not falsely flagged as bare missing numbers", () => {
  assert.deepEqual(numbersIn("FDR 为 1.4×10⁻⁴、2.6 x 10^-4、3.3e-4，显著基因共 12 个。"), ["12"]);
});
