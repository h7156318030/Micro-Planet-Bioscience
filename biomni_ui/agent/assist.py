"""Extra LLM calls around a finished task: a second-opinion review and follow-up suggestions."""

from __future__ import annotations

import json
import re
from typing import Any

MAX_TRANSCRIPT_CHARS = 14000

REVIEW_SYSTEM = """You are an independent scientific reviewer, checking a biomedical analysis that another agent has completed. Judge only from the execution record, and do not invent anything the record does not contain.
Check each of the five items below, giving a verdict (pass / doubtful / fail) and one or two specific reasons:
1. Data handling: whether the correct data were loaded, and whether filtering and preprocessing were sound
2. Method choice: whether the tools or methods used suit the question
3. Statistical reporting: whether significance, exact values and multiple-testing correction are appropriate (write "not applicable" if no statistics are involved)
4. Source reliability: whether the conclusions are backed by database returns or literature, and whether any claim has no source
5. Reasoning chain: whether the conclusions follow from the evidence, and whether limitations are stated
Finish with an "Overall judgement" (one sentence) and "Suggested improvements" (at most three). Reply in the user's language, in Markdown, concisely."""

SUGGEST_SYSTEM = """Based on the question and answer below, give 3 follow-up questions the user is most likely to ask next. Each must be no longer than 30 words, the three must not repeat each other, and each must be able to go deeper from the results already obtained. Write them in the user's language.
Output only a JSON array, for example ["question one","question two","question three"], with no other text."""


PLAN_SYSTEM = """You are the planner for a biomedical analysis agent. The user has set a research task. First decide whether it needs a multi-step plan, then give a draft plan.
Output only one JSON object with these fields:
- "simple": a boolean. true for a question that one query or one sentence can answer; false for a question that needs several retrieval, calculation or comparison steps.
- "questions": an array of at most 3 items. Ask only when key information is missing and work cannot start without it (species, dataset, comparison object, time range and so on), and keep each item to 40 characters or fewer; if the information is sufficient, give an empty array.
- "plan": an array of 3 to 6 concrete steps, each 40 characters or fewer, in the order they run. When simple is true, 1 or 2 steps are enough.
Write the questions and plan steps in the user's language. Output nothing except the JSON."""


def parse_plan(raw: str) -> dict[str, Any]:
    m = re.search(r"\{.*\}", raw, re.DOTALL)
    if not m:
        return {"simple": False, "questions": [], "plan": []}
    try:
        d = json.loads(m.group(0))
    except json.JSONDecodeError:
        return {"simple": False, "questions": [], "plan": []}
    clean = lambda xs, n: [s.strip() for s in xs if isinstance(s, str) and s.strip()][:n] if isinstance(xs, list) else []
    return {"simple": bool(d.get("simple")), "questions": clean(d.get("questions"), 3), "plan": clean(d.get("plan"), 8)}


def draft_plan(llm, prompt: str, earlier: list[tuple[str, str]] | None = None) -> dict[str, Any]:
    ctx = "".join(f"[Earlier conversation]\nQ: {q}\nA: {a}\n\n" for q, a in (earlier or []))
    return parse_plan(_ask(llm, PLAN_SYSTEM, f"{ctx}[User task]\n{prompt}"))


def approved_prompt(prompt: str, plan: list[str], answers: list[tuple[str, str]]) -> str:
    """Text appended to the task so the agent follows the plan the user approved."""
    parts = []
    if answers:
        parts.append("The user's answers to the clarifying questions:\n" + "\n".join(f"- {q} → {a}" for q, a in answers if a.strip()))
    if plan:
        parts.append("The plan the user approved (follow it; if you must change it, say why):\n"
                     + "\n".join(f"{i}. [ ] {s}" for i, s in enumerate(plan, 1)))
    return "\n\n".join(parts)


def transcript(prompt: str, events: list[dict[str, Any]], earlier: list[tuple[str, str]] | None = None) -> str:
    """`earlier` holds (question, answer) pairs from previous turns of the same conversation."""
    parts = [f"[Earlier conversation]\nQ: {q}\nA: {a}" for q, a in (earlier or [])]
    parts.append(f"[User question]\n{prompt}")
    for e in events:
        t = e.get("type")
        if t == "plan":
            parts.append("[Plan]\n" + "\n".join(f"- [{s['status']}] {s['text']}" for s in e["steps"]))
        elif t == "reasoning":
            parts.append(f"[Reasoning]\n{e['text']}")
        elif t == "code":
            parts.append(f"[Code ({e['language']})]\n{e['code']}")
        elif t == "observation":
            parts.append(f"[Execution output]\n{e['text'][:1500]}")
        elif t == "answer":
            parts.append(f"[Final answer]\n{e['text']}")
    text = "\n\n".join(parts)
    if len(text) > MAX_TRANSCRIPT_CHARS:  # keep the head (question/plan) and the tail (answer)
        half = MAX_TRANSCRIPT_CHARS // 2
        text = text[:half] + "\n\n…(middle part omitted)…\n\n" + text[-half:]
    return text


def _ask(llm, system: str, user: str) -> str:
    from langchain_core.messages import HumanMessage, SystemMessage

    out = llm.invoke([SystemMessage(content=system), HumanMessage(content=user)])
    return out.content if isinstance(out.content, str) else str(out.content)


REPORT_SYSTEM = """You are the proactive agent, a colleague reporting to a researcher that a task you started has finished. The task's own session holds its full, detailed answer;
you give the SECOND summary of it, in your own words: you do not read the answer out and you do not copy its sentences. In the language of the answer:
- at most three short sentences: the result first, then one line on why it matters or how far to trust it (say so when the answer says it is uncertain or unverified);
- add one line that starts with "Next:" only when a next step is clear;
- no headings, lists, tables, links, file paths or markdown;
- say plainly what did not work, if the task failed or ended without an answer;
- end by saying that the full answer is in the task."""

REPORT_CHARS = 6000  # the part of the task's answer the report is written from


def report(llm, title: str, answer: str, state: str = "done") -> str:
    """The proactive agent's second-pass summary of a finished task (see REPORT_SYSTEM). One model call; the text, or "" when the model gave nothing."""
    body = (answer or "").strip()[:REPORT_CHARS]
    return _ask(llm, REPORT_SYSTEM, f"Task: {title or 'untitled'}\nState: {state}\n\nThe task's answer:\n{body or '(no answer)'}").strip()


GOAL_SYSTEM = """You judge whether a goal has been reached. You are not the one who works: you only judge the latest answer against the goal.
Count the goal as met only when the answer itself contains what the goal asks for (every part, every item, every format or limit it names), or says plainly that it was done
and shows the result. An answer that only describes a plan, or says what remains to be done, has not met it. Be strict but fair: do not ask for more than the goal asked.
Reply with only a JSON object: {"met": true or false, "reason": "one short sentence", "missing": "what is still missing, in one or two sentences ('' when met)"}."""


def judge_goal(llm, goal: str, answer: str) -> dict[str, Any]:
    """Whether the latest answer meets the goal (goal mode): {"met", "reason", "missing"}, or {} when the model's reply cannot be read."""
    import json as _json

    body = (answer or "").strip()[-REPORT_CHARS:]
    raw = _ask(llm, GOAL_SYSTEM, f"Goal:\n{goal}\n\nThe latest answer:\n{body or '(no answer)'}").strip()
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        return {}
    try:
        data = _json.loads(raw[start : end + 1])
    except ValueError:
        return {}
    if not isinstance(data, dict) or "met" not in data:
        return {}
    return {"met": data.get("met") is True, "reason": str(data.get("reason") or ""), "missing": str(data.get("missing") or "")}


def lead_summary(answer: str, title: str = "", limit: int = 220) -> str:
    """A short report made without a model, for the moment the task ends (and when no model can be called): the first sentences of the answer in plain words,
    without headings, tables, code, links and markdown marks. The model's report replaces it when it is ready."""
    text = re.sub(r"```[\s\S]*?```", " ", answer or "")
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"^\s*(?:#{1,6}|[-*>]|\d+[.)])\s+", "", text, flags=re.M)
    text = re.sub(r"[|*_`~#>]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return ""
    said = ""
    for sentence in re.findall(r"[^。！？.!?]+[。！？.!?]?", text):
        if len(said) + len(sentence) > limit and said:
            break
        said += sentence
    return (said or text[:limit]).strip()


def review(llm, prompt: str, events: list[dict[str, Any]], earlier=None) -> str:
    return _ask(llm, REVIEW_SYSTEM, transcript(prompt, events, earlier)).strip()


CHECK_SYSTEM = """You check whether a finished answer meets the task. You are not the one who answers: you only judge.
First list the explicit requirements of the user's question, one by one (every item asked for, every format or limit, every entity or
question that must be covered, any "verify" or "cite" instruction). Then judge each against the answer and the record of steps.
Count a requirement as met only when the answer itself contains what it asks for, or the record shows it was done.
Reply with only a JSON object: {"requirements": [...], "unmet": [...], "fix": "...", "meets": true or false}.
"unmet" lists the requirement texts that are not met (empty when all are met). "fix" says, in one or two sentences, exactly what
must be done next to meet them (for example which source to open, which entity to look up, which item to add). Be strict but fair:
do not mark a requirement unmet for a style choice, and do not invent requirements the user did not state."""


def check_result(llm, prompt: str, answer: str, events: list[dict[str, Any]], earlier=None) -> dict[str, Any]:
    """The verdict of the result check on one answer: {meets, unmet, fix, requirements}. A reply that cannot be read counts as meeting
    (the check never blocks an answer on its own failure)."""
    user = transcript(prompt, events, earlier) + f"\n\n[Answer to check]\n{answer[:6000]}"
    raw = _ask(llm, CHECK_SYSTEM, user)
    return parse_check(raw)


def parse_check(raw: str) -> dict[str, Any]:
    m = re.search(r"\{.*\}", str(raw or ""), re.DOTALL)
    try:
        data = json.loads(m.group(0)) if m else {}
    except ValueError:
        data = {}
    if not isinstance(data, dict) or "meets" not in data:
        return {"meets": True, "unmet": [], "fix": "", "requirements": [], "readable": False}
    unmet = [str(x).strip() for x in (data.get("unmet") or []) if str(x).strip()][:8]
    meets = bool(data.get("meets")) and not unmet
    return {"meets": meets, "unmet": unmet, "fix": " ".join(str(data.get("fix") or "").split())[:600],
            "requirements": [str(x).strip() for x in (data.get("requirements") or []) if str(x).strip()][:12], "readable": True}


def parse_suggestions(raw: str) -> list[str]:
    m = re.search(r"\[.*\]", raw, re.DOTALL)
    if not m:
        return []
    try:
        items = json.loads(m.group(0))
    except json.JSONDecodeError:
        return []
    return [s.strip() for s in items if isinstance(s, str) and s.strip()][:4]


def suggest(llm, prompt: str, events: list[dict[str, Any]], earlier=None) -> list[str]:
    return parse_suggestions(_ask(llm, SUGGEST_SYSTEM, transcript(prompt, events, earlier)))


SKILL_SYSTEM = """You turn one finished research task into a reusable skill: a short run-book the agent follows for similar questions. Write in the language of the user's question.
Generalise: replace the specific gene, file, number or name of the task with a clear placeholder, and say where it goes. Keep the working code as short templates. Do not include the answer's results, personal data, file paths of the user, or sources the task did not use. Do not invent APIs the task did not call.
Output only one JSON object with these keys: "title" (short, lowercase, hyphens), "description" (one sentence: what it does and for which questions), "category" (one word), "when_to_use" (when this applies), "avoid" (when not to use it), "body" (markdown: numbered steps; each step names the tool or function and what to check)."""

SKILL_KEYS = ("title", "description", "category", "when_to_use", "avoid", "body")


def parse_skill(raw: str) -> dict[str, str]:
    """The draft skill from the model's reply. Raises ValueError when the reply has no usable skill."""
    m = re.search(r"\{.*\}", raw, re.DOTALL)
    if not m:
        raise ValueError("The model did not return a skill draft.")
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError as e:
        raise ValueError("The skill draft was not readable JSON.") from e
    out = {k: " ".join(str(data.get(k, "")).split()) if k != "body" else str(data.get(k, "")).strip() for k in SKILL_KEYS}
    if not out["title"] or not out["body"]:
        raise ValueError("The skill draft has no title or no steps.")
    out["title"] = re.sub(r"[^a-z0-9]+", "-", out["title"].lower()).strip("-")[:48] or "skill-draft"
    return out


def draft_skill(llm, prompt: str, code_steps: list[str], answer: str) -> dict[str, str]:
    """A reusable skill drafted from one finished task (the user reviews and saves it)."""
    user = (f"Task:\n{prompt[:1500]}\n\nCode the agent ran, in order:\n" + "\n\n".join(c[:1200] for c in code_steps[:8])
            + f"\n\nThe answer it gave:\n{answer[:1200]}")
    return parse_skill(_ask(llm, SKILL_SYSTEM, user))


# ---- "continue": which unfinished task the user means ------------------------------------------------------------------------

CONTINUE_WORDS = ("继续", "接着", "接下去", "往下做", "continue", "go on", "keep going", "resume")
UNFINISHED = ("interrupted", "error", "failed", "cancelled", "stopped")


def is_continue(prompt: str) -> bool:
    """A short message that asks to carry on ("请继续", "我需要你继续PPT", "continue"), not a new question."""
    text = " ".join(str(prompt or "").split()).lower()
    return len(text) <= 40 and any(w in text for w in CONTINUE_WORDS)


def continue_target(tasks: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The task that "continue" means, from the conversation's tasks in order (oldest first).

    Walk back from the newest task. A finished answer ends the search: whatever came before it is done, so nothing is left to continue.
    A running task and a "continue" message are skipped. The first unfinished task that is a real question is the one to carry on.
    An unfinished answer from earlier in the conversation is never picked up when a later answer already exists."""
    for t in reversed(tasks or []):
        status = t.get("status")
        answered = any(e.get("type") == "answer" for e in t.get("events", []))
        if status == "done" and answered:
            return None
        if status in UNFINISHED and not is_continue(t.get("prompt", "")):
            return t
    return None


# ---- fully automatic mode: which prompts need no plan at all -------------------------------------------------------------------

SIMPLE_MAX = 60  # characters: a plain question this short is answered directly
NEEDS_PLAN = re.compile(
    r"比较|对比|分析|计划|方案|步骤|流程|报告|汇报|幻灯片|PPT|综述|全面|系统|所有|全部|多个|几个|批量|整理|设计|撰写|写一|制作|"
    r"compare|analy[sz]|plan|report|review|pipeline|workflow|several|multiple|steps?|systematic|all of|slides?|deck|survey|design|build|write",
    re.IGNORECASE,
)


def looks_simple(prompt: str) -> bool:
    """A short, single plain question (a lookup, a definition, a conversion) that the fully automatic mode can answer without a plan.
    Anything that asks for several steps, a comparison, a document or a deck is planned as before."""
    raw = str(prompt or "")
    text = " ".join(raw.split())
    return 0 < len(text) <= SIMPLE_MAX and "\n" not in raw and text.count("?") + text.count("？") <= 1 and not NEEDS_PLAN.search(text)


PROMPT_SYSTEM = """You improve a research question before it is sent to a research agent. Rewrite the user's question so that it is
clear, specific and complete: state the goal, the data or sources it concerns, the output wanted and any check to do. Keep the
user's language, every fact, number, identifier and file path exactly as written, and keep the same scope: do not add questions the
user did not ask. Reply with only the rewritten question, with no preface and no quotation marks."""


def optimize_prompt(llm, text: str) -> str:
    """提示词优化: the question rewritten to be clearer and more specific. The text is returned as the model wrote it."""
    return _ask(llm, PROMPT_SYSTEM, text).strip()


SESSION_DETAILS_SYSTEM = """You summarise a research session for its owner. From the questions and answers given, write: a one-line
title; then the main findings in at most five short bullets; then the files produced, if any. Use the language of the questions.
Do not add anything the record does not show. Reply in plain text, with no preface."""


def session_details(llm, record: str) -> str:
    """会话详情: a short summary of a finished session, from its questions and answers."""
    return _ask(llm, SESSION_DETAILS_SYSTEM, record).strip()
