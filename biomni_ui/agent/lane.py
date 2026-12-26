"""Which lane a task takes: a direct answer, the standard loop, or the deep route with a plan (the researcher's "simple questions search for ages").

Until now every question got the full loop: all tools, a search habit, a sufficiency judge. A question like "explain CAR-T in one sentence" then
ran several searches before answering. The lane is decided from the wording alone (no model call, so nothing is added before the answer starts):

- direct: a short explanation or definition of something that does not change with the news. One model call, no tools. The answer says it came
  from the model's own knowledge (the page shows the "Quick answer" line), and the researcher can ask for a lookup in the next message.
- standard: everything in between. The loop as before.
- deep: analysis, data, files, a report, several deliverables, or a long multi-part request. The agent must write its plan before it starts to
  work (a checklist in plan.md), and its answer is checked against that plan before the task ends (plan_contract.py).

Switch off with BIOMNI_UI_LANES=0 (every task takes the standard loop, as before).
"""

from __future__ import annotations

import os
import re

from biomni_ui.agent import effort

DIRECT_MAX_CHARS = 120
# The time budget of a task, in seconds, by lane: when it is used up the agent answers from what it has found (native_agent, deadline_soft).
# A task that really needs longer is continued with "continue": the conversation brief carries what was done. BIOMNI_UI_TASK_SECONDS overrides (0: no budget).
# Only a simple lookup has a time budget. A medium or complex task ends when its plan is done, not when time or rounds run out (see FINISH_BY_PLAN).
TASK_SECONDS = {"standard": 420}


def pacing() -> bool:
    """The rules that paced a task: a plan before the first step, a reminder to answer after SOFT_ROUNDS rounds, a second model that says the material is enough, and a time
    budget for a lookup. They were made to keep a small model short and they cut capable ones off, so they are off; BIOMNI_UI_PACING=1 switches them on again."""
    return os.environ.get("BIOMNI_UI_PACING", "0") == "1"


def task_seconds(lane: str) -> float | None:
    """The time budget for a lane, or None for no budget (always none with the pacing rules off, unless BIOMNI_UI_TASK_SECONDS sets one)."""
    raw = os.environ.get("BIOMNI_UI_TASK_SECONDS")
    if raw is not None:
        try:
            value = float(raw)
        except ValueError:
            value = TASK_SECONDS.get(lane, 0)
        return value or None
    return TASK_SECONDS.get(lane) if pacing() else None


SOFT_ROUNDS = 8  # a standard task is reminded once, after this many rounds of tool work, to answer unless a part of the request is still unmet
DEEP_MIN_CHARS = 220  # a long request lists several things to do
DEEP_MIN_PARTS = 3  # numbered or listed parts in one request

# Wording that says the answer depends on today: it is looked up, never answered from memory.
_FRESH = re.compile(
    r"今天|昨天|明天|最新|最近|近期|目前|现在|当前|本周|本月|今年|去年|刚刚|实时|新闻|动态|股价|价格|行情|天气|排名|"
    r"20[2-9]\d|today|yesterday|tomorrow|latest|recent|currently|current|right now|news|price|weather|ranking|this (?:week|month|year)",
    re.IGNORECASE,
)
# Regulations and guidance: what a rule requires is read from the rule (the user's own regulations library, then the agency's site), never recalled.
REGULATORY_WORDS = r"法规|监管|指导原则|药典|审评|FDA|NMPA|CDE|EMA|\bICH\b|\bGMP\b|guidance|guideline|regulat|pharmacopo"
REGULATORY = re.compile(REGULATORY_WORDS, re.IGNORECASE)


def is_regulatory(question: str) -> bool:
    return bool(REGULATORY.search(question or ""))


# A question about what something is or does.
_EXPLAIN = re.compile(
    r"什么是|是什么|指什么|解释|说明|简述|简要|一句话|定义|原理|含义|为什么|为何|怎么理解|作用|有什么用|区别|怎么工作|如何工作|怎样工作|"
    r"what is|what are|what does|explain|define|definition|meaning of|why (?:is|are|do|does)|how does|how do .{1,40} work|in one sentence|briefly|difference between",
    re.IGNORECASE,
)
# Short work that needs no lookup and no tool: a translation, a rewrite, the arithmetic of a dilution.
_DIRECT_TASK = re.compile(r"翻译|润色|改写|校对|稀释|换算|translate|proofread|rewrite|polish|dilut", re.IGNORECASE)
# Things that need a lookup or work whatever the wording: a name to identify, a record number, a link, a file, a deliverable.
_LOOKUP = re.compile(
    r"https?://|PMID|PMC\d|DOI|10\.\d{4,}/|NCT\d{6,}|rs\d{4,}|ENSG\d|公司|是谁|哪家|哪位|论文|文献|临床试验|试验|数据库|"
    r"\bcompany\b|who is|which (?:company|paper|trial)|paper|trial|database|"
    # regulations and guidance: what a rule requires is read from the rule, never recalled
    + REGULATORY_WORDS + r"|"
    # the public databases and the question forms that ask for their records
    r"GTEx|UniProt|ClinVar|gnomAD|dbSNP|Ensembl|KEGG|\bPDB\b|AlphaFold|ChEMBL|Open ?Targets|STRING|\bGEO\b|TCGA|cBioPortal|Reactome|InterPro|"
    r"which (?:drugs|genes|proteins|variants|compounds|trials|papers)|what (?:drugs|genes|proteins|variants|trials) |"
    r"查|检索|搜索|列出|search for|look up|list (?:all|the)",
    re.IGNORECASE,
)
_PARTS = re.compile(r"(?:^|\n)\s*(?:\d+[.、)）]|[-*•·]\s|[（(]\d+[）)]|第[一二三四五六七八九十]+[步点项])")
_MAKE = re.compile(r"写|做|制作|生成|撰写|整理|出一份|起草|准备|create|write|make|generate|prepare|draft|build", re.IGNORECASE)
_DELIVERABLE = re.compile(r"报告|汇报|幻灯|PPT|ppt|word|docx|excel|xlsx|表格|图表|论文|综述|方案|计划书|report|slides|deck|spreadsheet|manuscript|proposal|review", re.IGNORECASE)


def enabled() -> bool:
    return os.environ.get("BIOMNI_UI_LANES", "1") != "0"


def parts_in(question: str) -> int:
    """How many numbered or listed parts the request has."""
    return len(_PARTS.findall(question or ""))


def hard_deep(question: str, has_files: bool = False) -> bool:
    """True when the wording alone makes a task deep (files, several listed parts, a deliverable to make): no classifier may lower that."""
    q = (question or "").strip()
    return bool(q) and (has_files or parts_in(q) >= DEEP_MIN_PARTS or bool(_DELIVERABLE.search(q) and _MAKE.search(q)))


# A request to do something in an app or on a site, with its content already given (a Word piece with the outline and the pictures named, a draft to save in the official account, a form to
# fill): it is long because it is specific, not because it has many parts to find out. It used to be sent down the complex path (a detailed plan, two plan checks, the send-back rounds): measured
# on this computer, tasks of that kind took 7 to 10 steps of work and 4 to 9 more of planning and re-checking. A request that also names research (papers, literature, search, a database,
# references) keeps the complex path.
_APP_TASK = re.compile(r"word|excel|powerpoint|\bppt|docx?\b|xlsx?\b|文档|批注|修订|公众号|草稿箱|推文|表单|填表|浏览器|网站|网页|简历|投递", re.IGNORECASE)
_RESEARCH = re.compile(r"查找|查一下|检索|搜索|调研|文献|论文|综述|pubmed|doi|数据库|参考文献|核实|核查|literature|search|survey|database|references?\b|citation", re.IGNORECASE)
SELF_CONTAINED_MAX_CHARS = 420


def self_contained_app_task(question: str, has_files: bool = False) -> bool:
    """A specific request for work in an app or on a site that needs no research: not complex however long it is."""
    q = (question or "").strip()
    return bool(q) and not has_files and len(q) <= SELF_CONTAINED_MAX_CHARS and parts_in(q) < DEEP_MIN_PARTS and bool(_APP_TASK.search(q)) and not _RESEARCH.search(q)


def pick(question: str, has_files: bool = False) -> str:
    """"direct", "standard" or "deep" from the wording alone."""
    q = (question or "").strip()
    if not q:
        return "standard"
    if self_contained_app_task(q, has_files):
        return "standard"  # is_medium() still gives it a short checklist
    base = effort.heuristic(q, has_files)
    if has_files or base == "deep" or len(q) >= DEEP_MIN_CHARS or parts_in(q) >= DEEP_MIN_PARTS or (_DELIVERABLE.search(q) and _MAKE.search(q)):
        return "deep"
    if len(q) <= DIRECT_MAX_CHARS and (_EXPLAIN.search(q) or _DIRECT_TASK.search(q)) and not _FRESH.search(q) and not _LOOKUP.search(q):
        return "direct"
    return "standard"


# The three sizes of work. Simple: one thing to find or explain (the "direct" and "standard" lanes). Medium: a few parts, or analysis, comparison or a list of things to
# check: the agent writes a checklist first. Complex ("deep"): a long or multi-part request, files, or a deliverable: the agent writes a detailed plan (what each step
# produces and the check that proves it), kept as plan.md in the task folder. For medium and complex the only measure of "finished" is the plan: every step done
# (or marked blocked, with the reason). Rounds and minutes are never the measure; the loop keeps a very high round cap only as a safety net, and the user's Stop works.
# Only genuinely complex ("deep") multi-file / multi-stage tasks write plan.md and run plan_check;
# small and medium tasks execute directly without plan.md overhead.
PLAN_TIERS = ("deep",)
FINISH_BY_PLAN = True
MEDIUM_MIN_CHARS = 70
_ANALYTIC = re.compile(
    r"分析|对比|比较|评估|梳理|整理|汇总|调研|核查|核实|筛选|归纳|总结|盘点|设计|制定|优化|拟合|建模|统计|"
    r"analy|compar|evaluat|assess|summari[sz]e|investigat|screen|verify|audit|design|draft|plan for|optimi[sz]e",
    re.IGNORECASE,
)
_AND_THEN = re.compile(r"并且|并|然后|接着|同时|以及|再|之后|and then|as well as|followed by|also|,\s*and\s", re.IGNORECASE)


def is_medium(question: str) -> bool:
    """A simple-looking request that still has several parts: two or more listed parts, a long request, an analytic verb, or two things joined by "and then"."""
    q = (question or "").strip()
    if not q:
        return False
    if parts_in(q) >= 2 or len(q) >= MEDIUM_MIN_CHARS:
        return True
    return bool(_ANALYTIC.search(q)) and (len(q) >= 20 or bool(_AND_THEN.search(q))) or (bool(_AND_THEN.search(q)) and len(q) >= 20)


def simple_tier(question: str, has_files: bool = False) -> bool:
    """True when the wording makes this a simple task: a direct answer or one thing to find. Such a task has no plan to confirm."""
    q = (question or "").strip()
    if not q:
        return False
    lane = pick(q, has_files)
    return lane in ("direct", "standard") and not is_medium(q)


def tier_of(question: str, lane: str) -> str:
    """The user-facing size of a task: simple, medium or complex."""
    return "complex" if lane == "deep" else "medium" if lane == "medium" else "simple"


def inherited_lane(prompt: str, earlier_prompts: list[str], has_files: bool = False) -> str | None:
    """"deep" or "medium" for a message that only says to go on ("继续", "continue") after a task of that size, else None. The wording of "继续" alone says nothing
    about the size of the work: it used to be taken for a lookup and given a lookup's budget (a reminder to answer after 8 rounds, 7 minutes in all, no plan gate),
    so a five-step investigation was cut off after two steps."""
    from biomni_ui.agent import assist

    if not assist.is_continue(prompt):
        return None
    for earlier in reversed(earlier_prompts):
        if earlier.strip() and not assist.is_continue(earlier):
            lane = pick(earlier, has_files)
            if lane == "deep":
                return "deep"
            return "medium" if lane == "standard" and is_medium(earlier) else None
    return None


# Effort scaling, as a research lead agent is told it: how much work a request deserves, so a lookup is not run like a literature review and a review is not run like a lookup.
HINTS = {
    "medium": (
        "Effort for this request: it has several parts. Before you work, call `todo` with its steps in the order you will do them, one line each saying what the step "
        "produces. Work through them; run independent steps together. This request is finished only when every step of your plan is done: not after a number of rounds, "
        "not after a number of minutes, and not because you have found a good deal already. A step that cannot be done (a blocked source, data that does not exist) is "
        "marked `blocked` in the todo list with the reason in `detail`, and you carry on with the rest. Tick each step as you finish it. Then answer, covering every step, "
        "and say plainly which steps were blocked and why."
    ),
    "standard": (
        "Effort for this request: it is lookup-sized. Plan about 4 to 8 tool calls in all, not dozens. Start with the one query that identifies the subject "
        "(the exact name, a registry, the official site), read the few best pages in full, then answer. Run independent lookups in the same round. "
        "Stop when each thing the user asked for has a sourced answer; for an item you cannot find after two different approaches, write \"not found\" and say what you tried. "
        "Do not keep searching to make a good answer longer."
    ),
    "deep": (
        "Effort for this request: it is complex. Before you work, write its plan with one `todo` call: 3 to 15 steps in the order you will do them, each with what it "
        "produces, `done_when` (the check that proves the step is done: a file that exists and holds what was asked, a figure with its source, a table with every row sourced) "
        "and, where it helps, `detail` (how, which sources). The plan is saved as plan.md in the task folder and it is your working document: tick each step as you finish it, "
        "and change the plan when you learn something (the whole list every time). Give each part that does not depend on the others to its own sub-agent in the same round, "
        "with the exact result it must return. Do the joins, cross-checks and the final deliverable yourself. This request is finished only when every step of the plan is done: "
        "not after a number of rounds, not after a number of minutes. A step that cannot be done (a blocked source, data that does not exist) is marked `blocked` with the reason "
        "in `detail`, after you tried another route. Then give the answer that covers every step, and say plainly which steps were blocked and why."
    ),
}

# What the same sizes of work are told with the pacing rules off: no limit on tool calls, no step held back for a plan.
FREE_HINTS = {
    "medium": (
        "This request has several parts. Keep a short checklist with `todo`, sent in the same round as your first real step, and tick it as you go; run independent steps together. "
        "Answer covering every part. A part that cannot be done (a blocked source, data that does not exist) is marked `blocked` with the reason, after you tried another route."
    ),
    "standard": (
        "Run independent lookups in the same round and read the best sources far enough to answer properly. Answer once each thing the user asked for has a sourced answer; "
        "for an item you cannot find after two different approaches, write \"not found\" and say what you tried."
    ),
    "deep": (
        "This is a substantial request. Keep its plan with `todo`: 3 to 15 steps, each with what it produces and `done_when` (the check that proves it is done), sent in the same "
        "round as your first real step. The plan is saved as plan.md and shown to the user; tick each step as you finish it and change it when you learn something. Read sources and "
        "files as far as the question needs, check the key facts and the deliverable yourself, and hand a part to a sub-agent only where the sub-agent rules allow it. The task is "
        "finished when every step is done, or marked `blocked` with the reason in `detail`; then answer, covering every step."
    ),
}


def hint(lane: str) -> str:
    """The instructions for a task of this size (see HINTS and FREE_HINTS)."""
    return (HINTS if pacing() else FREE_HINTS)[lane]


# A question about facts is looked up, however short: the model's training data can be old or wrong. These are the questions that need no lookup although they read like one.
_NO_LOOKUP = re.compile(
    r"不用(?:查|搜|联网)|不要(?:查|搜|联网)|无需(?:查|搜|联网)|凭你(?:的|自己的)?知识|do not search|don't search|without (?:searching|looking)|from (?:your )?(?:own )?(?:knowledge|memory)|"
    r"你是谁|你能做什么|你会什么|who are you|what can you do|"
    # about what was said a moment ago: the material is in the conversation
    r"上面|上述|刚才|刚刚|你说的|上一条|这个结果|the above|you (?:just )?said|previous answer",
    re.IGNORECASE,
)
_FACTUAL = re.compile(r"吗[?？]?$|有没有|是否|哪些|哪个|多少|什么时候|什么(?:细胞|基因|药|病|公司|工具|方法)|是个什么|which|when did|how many|is there|are there|does .{1,60}\?", re.IGNORECASE)


# A question about this app or computer: what it has, can do or has installed. A "system" alone is often biology (免疫系统有哪些细胞), so the words that mean this app are needed.
_ABOUT_APP = re.compile(
    r"(?:我们|咱们|本|当前|你们的|你的|你这个|这套)(?:的)?(?:系统|应用|平台|app|软件)[^。！!\n]{0,40}(?:工具|功能|能力|软件|插件|连接器|数据库|有什么|有哪些|吗|没有|作用)|"
    r"(?:我们|咱们|本系统)的[^。\n]{0,24}(?:工具|功能|插件)[^。\n]{0,10}(?:可以|能|干什么|做什么|有什么|有哪些|是什么|作用)|"
    r"这个(?:系统|应用|平台)[^。\n]{0,30}(?:工具|功能|能力|插件|支持|能|可以)|"
    r"(?:系统|应用|平台)(?:里|中|上)?[^。\n]{0,6}(?:有哪些|有什么|装了哪些)(?:工具|软件|插件|连接器)|"
    r"(?:系统|应用|平台)(?:里|中|上)?(?:装了|安装了)[^。\n]{0,40}(?:吗|没有|没)|"
    r"^(?:你|系统)?(?:都)?(?:有哪些|有什么|能用哪些)(?:工具|插件|连接器|功能)[?？。]?$|"
    r"(?:电脑|本机)(?:上|里)?[^。\n]{0,4}(?:装|安装)了?[^。\n]{0,40}(?:吗|没有|没)|"
    r"(?:在|对)(?:本|我们的?)?系统(?:里|中)?(?:有什么|起什么|是什么)作用|"
    r"what (?:tools|software|connectors)\b.{0,40}(?:do (?:you|we) have|available|installed)|\b(?:is|are) .{1,40} installed\b|what can this (?:app|system) do",
    re.IGNORECASE,
)


def about_this_app(question: str) -> bool:
    """True when the question asks what this app or computer has, can do or has installed."""
    q = (question or "").strip()
    return bool(q) and len(q) < DEEP_MIN_CHARS and bool(_ABOUT_APP.search(q))


APP_HINT = (
    "This asks what this app or computer has, can do or has installed. Call app_inventory once and answer from its report. Do not probe with the shell or Python (a shell does not "
    "see the app's add-ons), and do not hedge a line the report marks as tested."
)
APP_NUDGE = "You answered without checking. Call app_inventory now and give the answer again from its report."


def needs_lookup(question: str, has_files: bool = False) -> bool:
    """True when a short request asks about facts (what something is, whether, which, how many): it is answered after a lookup, not from memory. Translation, rewriting,
    arithmetic, work in an app and talk about the conversation itself need none."""
    q = (question or "").strip()
    if not q or has_files or len(q) >= DEEP_MIN_CHARS or _NO_LOOKUP.search(q) or _DIRECT_TASK.search(q) or self_contained_app_task(q) or about_this_app(q):  # the app has its own check
        return False
    if len(re.findall(r"\d+(?:\.\d+)?", q)) >= 2 and re.search(r"计算|换算|求|需要多少|[=×÷]", q):  # a calculation made of the numbers given
        return False
    return bool(_EXPLAIN.search(q) or _LOOKUP.search(q) or _FRESH.search(q) or _FACTUAL.search(q))


LOOKUP_HINT = (
    "This question asks about facts. Do not answer it from memory: your training data may be old or wrong. Look it up first with a tool (one search or database query is "
    "often enough; for something about this computer or this app, check it here), read what comes back, and answer with the source next to what it supports. Keep the answer "
    "as short as the question. If the lookup finds nothing, say so, and mark anything you add from memory as not checked."
)
LOOKUP_NUDGE = (
    "You answered from memory, without looking anything up. Check it now with a tool (a search, a database query, or a look at this computer), then give the answer again "
    "with its sources. Mark anything you could not check as not checked."
)

DIRECT_HINT = (
    "This is a short question about what something is or does. Answer it directly from what you know, in a few sentences, with no search and no tools. "
    "If you are not sure of a fact, say so in the answer instead of guessing. If the question actually depends on recent or exact data, say that in one "
    "sentence and what you would look up, and do not make anything up."
)
