/**
 * Sentences the agent server writes in English and that the page shows as they are (step results, notices, sub-agent cards). In Chinese
 * mode the known sentences are shown in Chinese; anything not listed here is shown unchanged. The rules match the server's own wording
 * (biomni_ui/native_agent.py, biomni_ui/server.py); when the server wording changes, change the rule here too.
 */
import { currentLang } from "@/lib/i18n";

type Rule = { re: RegExp; zh: (m: RegExpMatchArray) => string };

const RULES: Rule[] = [
  {
    re: /^Started sub-agent (sub-\d+) for “([\s\S]*?)”\. It runs in parallel with you, and its result arrives as a message when it finishes\. Its part is: ([\s\S]*?)\. Do not repeat its searches or page reads yourself: work on the parts outside it, use its result as it arrives, and call wait_subagents only when your next step needs that result now\.$/,
    zh: (m) => `已启动子代理 ${m[1]}，负责“${m[2]}”。它与你并行运行，完成后结果会以消息送达。负责范围：${m[3]}。它负责的部分请不要自己重复搜索或读取网页，其余部分由你继续完成；只有下一步需要结果时才调用 wait_subagents。`,
  },
  {
    re: /^Started sub-agent (sub-\d+) for “([\s\S]*?)”\. It runs in parallel with you, and its result arrives as a message when it finishes\. Keep working on the steps that do not need it; call wait_subagents only when you need its result now\.$/,
    zh: (m) => `已启动子代理 ${m[1]}，负责“${m[2]}”。它与你并行运行，完成后结果会以消息送达。请继续做不依赖它的步骤；只有需要结果时才调用 wait_subagents。`,
  },
  {
    re: /^\[sub-agent finished in (\d+) steps\]$/,
    zh: (m) => `[子代理完成，共 ${m[1]} 步]`,
  },
  {
    re: /^Sub-agent results \(they finished while you worked\)\.[\s\S]*$/,
    zh: () => "子代理结果（它们在你工作时完成）。每个子代理已经打开了它引用的来源：请直接采用其结果，并说明缺失之处。除非某个事实缺失或互相矛盾，不要重复打开这些页面。",
  },
  {
    re: /^Could not read the web page: ([\s\S]*)$/,
    zh: (m) => `无法读取网页：${m[1]}`,
  },
  {
    re: /^The agent was asked to continue\.$/,
    zh: () => "已请智能体继续。",
  },
  {
    re: /^The judge thinks the material may already be enough; the agent will check it against your request once more\.([\s\S]*)$/,
    zh: (m) => `判断认为材料可能已经足够；智能体会再对照你的问题核对一次。${m[1]}`,
  },
  {
    re: /^The choice question was handed to the user and is waiting for an answer; the other calls in this round were not run\.$/,
    zh: () => "选择题已交给用户，正在等待回答；本轮其他调用未执行。",
  },
  {
    re: /^Plan first: this task has several parts, so the agent is asked to write its plan before it starts to work\.$/,
    zh: () => "先列计划：这个任务有好几个部分，智能体要先写出计划再开始动手。",
  },
  {
    re: /^Routed by the classification service: (\w+)\.$/,
    zh: (m) => `分类服务决定任务流程：${({ direct: "直接回答", standard: "标准", deep: "深度" } as Record<string, string>)[m[1]] ?? m[1]}。`,
  },
  {
    re: /^The model was slow on this step\. The task goes on with a shorter context[\s\S]*$/,
    zh: () => "模型在这一步很慢。任务用更短的上下文继续（更早的推理被略去，文件和结果都保留）。",
  },
  {
    re: /^The model is still slow\. It will now answer from what has been found so far, with no more tools, and say what is missing\.$/,
    zh: () => "模型仍然很慢。现在用已找到的内容作答，不再使用工具，并说明缺什么。",
  },
  {
    re: /^(\d+) rounds of tool work so far: the agent is reminded to answer unless a part of the request is still unmet\.$/,
    zh: (m) => `已做了 ${m[1]} 轮工具工作：提醒智能体，除非请求里还有一项没做完，否则就该作答。`,
  },
  {
    re: /^The time budget for this step \((\d+) min\) is used up\. The agent now answers from what it has found, and says what is missing\.$/,
    zh: (m) => `这一步的时间预算（${m[1]} 分钟）用完了。智能体现在用已找到的内容作答，并说明缺什么。`,
  },
  {
    re: /^No sub-agent has finished that you asked for, or none is running\.$/,
    zh: () => "你要求的子代理还没有完成，或没有在运行。",
  },
];

/** The sentence in the page's language. English mode, and sentences not listed, come back unchanged. */
export function serverText(text: string): string {
  if (currentLang() !== "zh" || !text) return text;
  const one = text.trim();
  for (const rule of RULES) {
    const m = one.match(rule.re);
    if (m) return rule.zh(m);
  }
  return text;
}

/** Status words the server sends for tasks and schedules, in the page's language. */
const STATUS_ZH: Record<string, string> = {
  started: "已开始",
  starting: "启动中",
  running: "运行中",
  done: "已完成",
  failed: "失败",
  interrupted: "已中断",
  cancelled: "已取消",
  queued: "排队中",
};

export function statusText(status: string): string {
  if (currentLang() !== "zh") return status;
  return STATUS_ZH[status] ?? status;
}

/**
 * The result-check card the runner writes (biomni_ui/runner.py, `_check_text`): a short markdown text in English. In Chinese mode its
 * sentences are shown in Chinese; any other text is returned unchanged.
 */
const CHECK_PHRASES: [string, string][] = [
  ["the answer meets the task.", "回答符合任务要求。"],
  ["the answer does not yet meet the task.", "回答尚未满足任务要求。"],
  ["the reviewer's reply could not be read, so the answer is shown as it is.", "复核模型的回复无法读取，按原样显示回答。"],
  ["Not met yet:", "尚未满足："],
  ["Next:", "下一步："],
];

export function checkText(text: string): string {
  if (currentLang() !== "zh" || !text) return text;
  const head = text.match(/^\*\*Result check \(round (\d+)\):\*\* /);
  if (!head) return text;
  let out = `**结果复核（第 ${head[1]} 轮）：** ` + text.slice(head[0].length);
  for (const [en, zh] of CHECK_PHRASES) out = out.split(en).join(zh);
  return out;
}
