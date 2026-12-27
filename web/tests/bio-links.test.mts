import test from "node:test";
import assert from "node:assert/strict";
import { hasMarkdownImage, linkArtifactsInMarkdown, linkBioIds, stripTrailingFileList } from "../src/lib/bio-links.ts";

test("linkBioIds turns NCT, PMC, ChEMBL, UniProt, PDB, and arXiv IDs into official clickable links", () => {
  const input =
    "Trial **NCT04862780** and NCT04820023; see PMC13528838, UniProt: P00533, PDB 1M17, CHEMBL25, and arXiv:2401.12345.";
  const out = linkBioIds(input);
  assert.match(out, /\[NCT04862780\]\(https:\/\/clinicaltrials\.gov\/study\/NCT04862780\)/);
  assert.match(out, /\[NCT04820023\]\(https:\/\/clinicaltrials\.gov\/study\/NCT04820023\)/);
  assert.match(out, /\[PMC13528838\]\(https:\/\/pmc\.ncbi\.nlm\.nih\.gov\/articles\/PMC13528838\/\)/);
  assert.match(out, /\[P00533\]\(https:\/\/www\.uniprot\.org\/uniprotkb\/P00533\/entry\)/);
  assert.match(out, /\[1M17\]\(https:\/\/www\.rcsb\.org\/structure\/1M17\)/);
  assert.match(out, /\[CHEMBL25\]\(https:\/\/www\.ebi\.ac\.uk\/chembl\/compound_report_card\/CHEMBL25\/\)/);
  assert.match(out, /\[arXiv:2401\.12345\]\(https:\/\/arxiv\.org\/abs\/2401\.12345\)/);
});

test("linkBioIds skips code blocks, inline code, and existing markdown links", () => {
  const input = "Keep `NCT04862780` and [NCT04820023](https://example.com) and ```\nNCT00000001\n``` untouched.";
  const out = linkBioIds(input);
  assert.equal(out, input);
});

test("linkArtifactsInMarkdown turns plain-text result filenames into clickable artifact:// links", () => {
  const out = linkArtifactsInMarkdown("结果文件：**colorectal_cancer_volcano.png** 与 summary.csv", [
    "colorectal_cancer_volcano.png",
    "summary.csv",
  ]);
  assert.match(out, /\[colorectal_cancer_volcano\.png\]\(artifact:\/\/colorectal_cancer_volcano\.png\)/);
  assert.match(out, /\[summary\.csv\]\(artifact:\/\/summary\.csv\)/);
});

test("linkArtifactsInMarkdown turns exact backticked deliverable filenames into clickable links while preserving code", () => {
  const input = "保存文件：`egfp_qpcr_design.txt` 与 `./work/egfp_qpcr_position_diagram.png`，忽略 `print(1)` 与 ```\negfp_qpcr_design.txt\n```。";
  const out = linkArtifactsInMarkdown(input, ["egfp_qpcr_design.txt", "egfp_qpcr_position_diagram.png"]);
  assert.match(out, /保存文件：\[egfp_qpcr_design\.txt\]\(artifact:\/\/egfp_qpcr_design\.txt\)/);
  assert.match(out, /\[egfp_qpcr_position_diagram\.png\]\(artifact:\/\/egfp_qpcr_position_diagram\.png\)/);
  assert.match(out, /忽略 `print\(1\)`/);
  assert.match(out, /```\negfp_qpcr_design\.txt\n```/);
});

test("linkBioIds links multi-PDB Chinese lists and bold-wrapped UniProt IDs", () => {
  const input = "参考 **UniProt P04637** 与 PDB 1TUP、2OCJ、7DHZ、7B4E 结构。";
  const out = linkBioIds(input);
  assert.match(out, /\[P04637\]\(https:\/\/www\.uniprot\.org\/uniprotkb\/P04637\/entry\)/);
  assert.match(out, /\[1TUP\]\(https:\/\/www\.rcsb\.org\/structure\/1TUP\)/);
  assert.match(out, /\[2OCJ\]\(https:\/\/www\.rcsb\.org\/structure\/2OCJ\)/);
  assert.match(out, /\[7DHZ\]\(https:\/\/www\.rcsb\.org\/structure\/7DHZ\)/);
  assert.match(out, /\[7B4E\]\(https:\/\/www\.rcsb\.org\/structure\/7B4E\)/);
});

test("hasMarkdownImage distinguishes real embedded markdown images from plain-text filename mentions", () => {
  assert.equal(hasMarkdownImage("结果文件：**colorectal_cancer_volcano.png**", "colorectal_cancer_volcano.png"), false);
  assert.equal(hasMarkdownImage("![火山图](colorectal_cancer_volcano.png)", "colorectal_cancer_volcano.png"), true);
});

test("stripTrailingFileList removes redundant trailing file lines when artifacts exist", () => {
  const md = "核心结论已完成。\n\n文件：`destiny_breast03_efficacy_comparison.png` (300 dpi)；\n`destiny_breast03_efficacy_summary.csv`。";
  assert.equal(
    stripTrailingFileList(md, ["destiny_breast03_efficacy_comparison.png", "destiny_breast03_efficacy_summary.csv"]),
    "核心结论已完成。",
  );
  // Single-line form
  const single = "分析完成。\n\n结果文件：report.docx，data.xlsx。";
  assert.equal(stripTrailingFileList(single, ["report.docx", "data.xlsx"]), "分析完成。");
  // Keeps prose when no artifact matches
  const keep = "参考说明：请自行保存 notes.txt。";
  assert.equal(stripTrailingFileList(keep, ["other.png"]), keep);
});
