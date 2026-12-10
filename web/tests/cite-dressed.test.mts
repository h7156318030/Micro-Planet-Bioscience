// Identifiers the model dressed up in bold or code, and bold that Chinese punctuation breaks (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { PMID_RE, normalizeIds } from "../src/lib/cite-tokens.ts";
import { repairCjkBold, type MdNode } from "../src/lib/remark-cjk-bold.ts";

const ids = (s: string) => [...normalizeIds(s).matchAll(PMID_RE)].map((m) => m[1]);

test("a bold number after the label is a PMID mention (the answer that had no links and no reference list)", () => {
  assert.equal(normalizeIds("检测 ROS 和 ATP（PMID **41602161**）。"), "检测 ROS 和 ATP（PMID 41602161）。");
  assert.equal(normalizeIds("（PMID **38164158**）。"), "（PMID 38164158）。");
});

test("other ways of dressing a mention up", () => {
  for (const s of ["**PMID**: 41602161", "**PMID:** 41602161", "**PMID**: **41602161**", "PMID：41602161", "PMID: `41602161`", "PMID *41602161*", "PMID号：41602161", "PMID ID: 41602161"]) {
    assert.equal(normalizeIds(s), "PMID 41602161", s);
  }
});

test("a mention that is already readable is left as it is", () => {
  for (const s of ["PMID 41602161", "PMID: 41602161", "**PMID 41602161**", "**结论见 PMID 41602161**", "`PMID: 41602161`"]) assert.equal(normalizeIds(s), s);
});

test("a bold span that is longer than the mention stays closed", () => {
  assert.equal(normalizeIds("**结论（PMID** 41602161）"), "**结论（PMID 41602161**）");
  assert.equal(normalizeIds("PMID **41602161 说明**"), "**PMID 41602161 说明**");
});

test("several numbers after one label are several papers; a year or a sample size is not", () => {
  assert.deepEqual(ids("PMID 41602161、38164158"), ["41602161", "38164158"]);
  assert.deepEqual(ids("PMIDs: **41602161**, **38164158** and 41573733"), ["41602161", "38164158", "41573733"]);
  assert.deepEqual(ids("PMID 41602161, 2024 年发表"), ["41602161"]);
  assert.deepEqual(ids("PMID 41602161，1234567 例"), ["41602161"]);
});

test("a dressed-up DOI is written plainly, and a code block is not touched", () => {
  assert.equal(normalizeIds("**DOI**: 10.1182/blood.2026012345"), "DOI 10.1182/blood.2026012345");
  assert.equal(normalizeIds("DOI `10.1182/blood.2026012345`"), "DOI 10.1182/blood.2026012345");
  const code = "```\nPMID **41602161**\n```";
  assert.equal(normalizeIds(code), code);
});

const text = (value: string): MdNode => ({ type: "text", value });
const show = (n: MdNode): string => (n.type === "text" ? n.value! : n.type === "strong" ? `<b>${(n.children ?? []).map(show).join("")}</b>` : (n.children ?? []).map(show).join("") || (n.value ?? ""));
const repaired = (...children: MdNode[]) => {
  const p: MdNode = { type: "paragraph", children };
  repairCjkBold(p);
  return show(p);
};

test("stars left as text next to Chinese punctuation become bold", () => {
  assert.equal(repaired(text("**SH-SY5Y：常用初筛模型。**它是人源细胞。")), "<b>SH-SY5Y：常用初筛模型。</b>它是人源细胞。");
  assert.equal(repaired(text("它**（注）**说明")), "它<b>（注）</b>说明");
  assert.equal(repaired(text("**甲。**乙 **丙。**丁")), "<b>甲。</b>乙 <b>丙。</b>丁");
});

test("bold with a link inside it is repaired across the pieces", () => {
  assert.equal(repaired(text("**见 "), { type: "link", children: [text("[1]")] }, text("。**它")), "<b>见 [1]。</b>它");
});

test("stars that are not bold stay", () => {
  assert.equal(repaired(text("2**10 and 3**5")), "2**10 and 3**5");
  assert.equal(repaired(text("单独的 ** 号")), "单独的 ** 号");
  assert.equal(repaired({ type: "inlineCode", value: "**x。**y" }), "**x。**y");
});
