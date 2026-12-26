/**
 * A conversation that works on one thing over several tasks leaves one version after another. Its results are the current versions; what a later task replaced is history
 * (still listed under working files). Pure, so web/tests can run it.
 *
 * Within one task: a preview (an overview picture, a rendered contact sheet) or a process record (a check list, a review note) is working material when the task also hands
 * over something else; of several versions of one file the latest stays.
 * Across tasks: a later result replaces an earlier one of the same kind when the names differ only in version words (v2, 修订版, 演讲版 ...) or when the later task's commands
 * opened the earlier file (it was built from it), or saw it and their names are about the same thing. Newer speaker notes replace older ones. Earlier previews and records go
 * once a later task hands over a main file.
 */
export type CurrentFile = { name: string; mtime?: number; role?: "final" | "intermediate" };
export type CurrentGroup<T extends CurrentFile> = {
  artifacts: T[];
  /** the commands and code the task ran, and what they printed: how it is known which earlier files it built on */
  code: string;
  seen?: string;
  /** the task said itself which files are its result: they are not second-guessed within the task */
  handed?: boolean;
};

const NOTES = /讲稿|讲者备注|speaker[-_ ]?notes/i;
const PREVIEW = /视觉对照|逐页对照.*\.(?:png|jpe?g)$|总览|拼图|预览|渲染|截图|screenshot|preview|render|contact[-_ ]?sheet|thumbnail/i;
const RECORD = /核查|复核|审查|检查|记录|验收标准|摘录|check|review|audit/i;
const TEXT = /\.(md|markdown|txt|json|log)$/i;
const VERSION = /v\d+|初稿|终稿|定稿|最终版?|修订版?|修改版?|复核版?|独立审查|重做|重构版?|深度培训版?|内部培训版?|培训版|演讲版|final|draft|revised|copy|\d{6,8}|\(\d+\)|版/gi;
const PLAN = /^plan\.md$/i;

export function kindOf(name: string): string {
  const ext = name.slice(name.lastIndexOf(".") + 1).toLowerCase();
  if (/^pptx?$/.test(ext)) return "deck";
  if (/^(docx?|md|markdown|txt)$/.test(ext)) return "document";
  if (/^(xlsx?|csv|tsv)$/.test(ext)) return "table";
  if (/^(png|jpe?g|gif|svg|webp)$/.test(ext)) return "picture";
  if (/^(mp4|webm|mov)$/.test(ext)) return "video";
  return ext;
}

/** The name without its extension and its version words: two versions of one file give the same stem. */
export function stemOf(name: string): string {
  return name.replace(/\.[^.]+$/, "").replace(VERSION, "").replace(/[\s_\-—–.（）()]+/g, "").toLowerCase();
}

/** Whether two names are about the same thing: they share a run of at least three characters once version words are gone ("主题二…内部培训" and "主题二…演讲版"). */
export function sameSubject(a: string, b: string): boolean {
  const x = stemOf(a);
  const y = stemOf(b);
  for (let i = 0; i + 3 <= x.length; i++) if (y.includes(x.slice(i, i + 3))) return true;
  return false;
}

const isNotes = (name: string) => NOTES.test(name);
const isPreview = (name: string) => PREVIEW.test(name);
const isRecord = (name: string) => TEXT.test(name) && RECORD.test(name) && !isNotes(name);
const isMain = (name: string) => !isPreview(name) && !isRecord(name) && !isNotes(name) && !PLAN.test(name);

// The kinds of file a request names. "配图" (pictures inside a document) is not a request for picture files.
const ASKED: [string, RegExp][] = [
  ["deck", /pptx?|幻灯|演示文稿|slides?\b|\bdeck\b/i],
  ["document", /word\s*文档|docx|\bword\b|文档|综述|markdown|报告书|写(?:一[份篇个]|个)?[^，。,.]{0,12}(?:报告|总结|稿)/i],
  ["table", /excel|xlsx|csv|表格|数据表/i],
  ["pdf", /pdf/i],
  ["picture", /图片|画图|作图|绘图|绘制|出图|海报|画[^，。,\n]{0,8}图|柱状图|折线图|散点图|热图|火山图|matplotlib|\bpng\b|\bsvg\b|\bplot\b|\bchart\b|\bposter\b/i],
  ["zip", /打包|压缩包|zip/i],
  ["video", /视频|\bvideo\b/i],
];

/** The kinds of file the requests of a conversation ask for. */
export function askedKinds(requests: string[]): Set<string> {
  const text = requests.join("\n");
  return new Set(ASKED.filter(([, re]) => re.test(text)).map(([kind]) => kind));
}

/** Where the requests name file kinds, results of other kinds are working material. An archive is a result only when asked for. Nothing is emptied: when no result is of an asked
 *  kind, the others stay (the requests did not say what the result would be). The plan always stays. */
export function keepAsked<T extends CurrentFile>(files: T[], asked: Set<string>): void {
  const results = files.filter((f) => f.role === "final" && !PLAN.test(f.name));
  for (const f of results) if (kindOf(f.name) === "zip" && !asked.has("zip")) f.role = "intermediate";
  if (!asked.size || !results.some((f) => f.role === "final" && asked.has(kindOf(f.name)))) return;
  for (const f of results) if (!asked.has(kindOf(f.name))) f.role = "intermediate";
}

/** Marks, in place, what is history as intermediate. `groups` are in the order the tasks ran. */
export function keepCurrent<T extends CurrentFile>(groups: CurrentGroup<T>[]): void {
  const current: T[] = [];
  const retire = (f: T) => {
    f.role = "intermediate";
    const at = current.indexOf(f);
    if (at >= 0) current.splice(at, 1);
  };
  for (const g of groups) {
    const mine = () => g.artifacts.filter((a) => a.role === "final" && !PLAN.test(a.name));
    if (!g.handed && mine().some((a) => isMain(a.name))) for (const a of mine()) if (isPreview(a.name) || isRecord(a.name)) a.role = "intermediate";
    const latest = new Map<string, T>();
    for (const a of g.handed ? [] : mine()) {
      const key = `${kindOf(a.name)}:${stemOf(a.name)}:${isNotes(a.name)}`;
      const other = latest.get(key);
      if (!other) latest.set(key, a);
      else if ((a.mtime ?? 0) >= (other.mtime ?? 0)) {
        other.role = "intermediate";
        latest.set(key, a);
      } else a.role = "intermediate";
    }
    const made = mine();
    if (!made.length) continue;
    const delivers = made.some((a) => isMain(a.name));
    for (const old of [...current]) {
      const replaced =
        (delivers && (isPreview(old.name) || isRecord(old.name))) ||
        made.some(
          (a) =>
            isNotes(a.name) === isNotes(old.name) &&
            kindOf(a.name) === kindOf(old.name) &&
            (isNotes(old.name) ||
              stemOf(a.name) === stemOf(old.name) ||
              (isMain(a.name) && isMain(old.name) && (g.code.includes(old.name) || ((g.seen ?? "").includes(old.name) && sameSubject(a.name, old.name))))),
        );
      if (!replaced) continue;
      retire(old);
      // the PDF exported from a replaced deck or document goes with it
      const base = old.name.replace(/\.[^.]+$/, "").toLowerCase();
      for (const pdf of [...current]) if (pdf.name.toLowerCase() === `${base}.pdf`) retire(pdf);
    }
    current.push(...made);
  }
}
