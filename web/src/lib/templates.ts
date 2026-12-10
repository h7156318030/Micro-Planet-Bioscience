// Research templates for the library: a question to start from, with the parts to fill in in [brackets]. Each one is handed to a new
// task with setPrefill, so the text lands in the input and the user changes the brackets before sending.

export type TemplateGroup = "review" | "design" | "analysis" | "writing";

export type ResearchTemplate = {
  id: string;
  group: TemplateGroup;
  title: { en: string; zh: string };
  /** What the answer is, in one line. */
  yields: { en: string; zh: string };
  prompt: { en: string; zh: string };
};

export const TEMPLATE_GROUPS: TemplateGroup[] = ["review", "design", "analysis", "writing"];

export const TEMPLATES: ResearchTemplate[] = [
  {
    id: "evidence-table",
    group: "review",
    title: { en: "Evidence table from PubMed", zh: "PubMed 证据表" },
    yields: { en: "Ten primary studies in a table, with DOI or PMID", zh: "十篇原始研究的证据表，附 DOI 或 PMID" },
    prompt: {
      en: "Search PubMed for [topic]. Pick the 10 most relevant primary studies and build an evidence table: authors, year, model or sample, main finding, limitation, DOI or PMID. Only list papers you could check.",
      zh: "围绕[主题]检索 PubMed，选出 10 篇最相关的原始研究，制作证据表：作者、年份、模型或样本、主要结论、局限、DOI 或 PMID。只列出你能核对的文献。",
    },
  },
  {
    id: "pico",
    group: "review",
    title: { en: "PICO question and search", zh: "PICO 问题与检索式" },
    yields: { en: "A PICO question and a PubMed search string", zh: "PICO 形式的问题和 PubMed 检索式" },
    prompt: {
      en: "Turn [research question] into PICO form: population, intervention, comparator, outcome. Then write the PubMed search string for it and say which terms are most likely to miss papers.",
      zh: "把[研究问题]整理成 PICO 形式：人群、干预、对照、结局。然后写出对应的 PubMed 检索式，并说明哪些词最可能漏掉文献。",
    },
  },
  {
    id: "screen",
    group: "review",
    title: { en: "Screen papers against criteria", zh: "按标准筛选文献" },
    yields: { en: "Include or exclude for each paper, with the reason", zh: "每篇文献的纳入或排除及理由" },
    prompt: {
      en: "Screen the papers in [list or file] against these inclusion criteria: [criteria]. For each one give include or exclude, the reason, and the DOI.",
      zh: "按以下纳入标准筛选[文献列表或文件]：[标准]。每篇给出纳入或排除、理由和 DOI。",
    },
  },
  {
    id: "sample-size",
    group: "design",
    title: { en: "Sample size and analysis plan", zh: "样本量与统计分析计划" },
    yields: { en: "Sample size with its assumptions, and the analysis plan", zh: "样本量及其假设，以及统计分析计划" },
    prompt: {
      en: "Study design: [describe the design]. Estimate the sample size for effect size [d], alpha 0.05 and power 0.8, state every assumption, then write the statistical analysis plan, including how multiple comparisons are corrected.",
      zh: "研究设计：[描述设计]。按效应量[d]、α=0.05、检验效能 0.8 估算样本量，列出每个假设，然后写出统计分析计划，并说明多重比较如何校正。",
    },
  },
  {
    id: "reading-note",
    group: "analysis",
    title: { en: "One-page reading note", zh: "一页阅读笔记" },
    yields: { en: "A reading note: question, methods, results, open doubts", zh: "阅读笔记：问题、方法、结果、待解疑问" },
    prompt: {
      en: "Read [paper or file] and write a one-page reading note: the research question, the methods, the main results, the limits, and the questions I should still check. List any method I could reuse.",
      zh: "阅读[论文或文件]，写一页阅读笔记：研究问题、方法、主要结果、局限，以及我还需要核对的问题。列出可以复用的方法。",
    },
  },
  {
    id: "figure-caption",
    group: "analysis",
    title: { en: "Figure caption and check", zh: "图注与检查" },
    yields: { en: "A caption for each panel, and a readability check", zh: "每个面板的图注，以及可读性检查" },
    prompt: {
      en: "Write the caption for [figure file]. Explain each panel, the statistic shown, and the sample size. Then check that the axes, labels and colours can be read.",
      zh: "为[图件文件]写图注，说明每个面板、所示统计量和样本数。然后检查坐标轴、标签和颜色是否清晰可读。",
    },
  },
  {
    id: "design-summary-docx",
    group: "writing",
    title: { en: "One-page design summary (Word)", zh: "一页实验设计摘要（Word）" },
    yields: { en: "A Word file: question, sample, methods, analysis plan", zh: "Word 文件：研究问题、样本、方法、分析计划" },
    prompt: {
      en: "Write a one-page design summary as a Word file for [study topic], with the research question, sample, methods and statistical analysis plan. Save it in the working folder.",
      zh: "为[研究课题]写一份一页的实验设计摘要（Word 文件），包含研究问题、样本、方法和统计分析计划，保存到工作目录。",
    },
  },
];

/** The template's text in the language the interface is in. */
export function templateText(template: ResearchTemplate, lang: "en" | "zh"): string {
  return lang === "zh" ? template.prompt.zh : template.prompt.en;
}
