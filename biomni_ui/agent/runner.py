"""Run one A1 task in a background thread and expose its progress as an ordered event log."""

from __future__ import annotations

import os
import re
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
import importlib
from typing import Any

from biomni_ui.store.store import Store


class _LazyModule:
    def __init__(self, name: str, alias: str | None = None) -> None:
        object.__setattr__(self, "_name", name)
        object.__setattr__(self, "_alias", alias)
        object.__setattr__(self, "_mod", None)

    def _load(self) -> Any:
        mod = object.__getattribute__(self, "_mod")
        if mod is None:
            mod = importlib.import_module(object.__getattribute__(self, "_name"))
            object.__setattr__(self, "_mod", mod)
            alias = object.__getattribute__(self, "_alias")
            if alias:
                globals()[alias] = mod
        return mod

    def __getattr__(self, attr: str) -> Any:
        return getattr(self._load(), attr)

    def __setattr__(self, attr: str, value: Any) -> None:
        setattr(self._load(), attr, value)

    def __delattr__(self, attr: str) -> None:
        delattr(self._load(), attr)


clinical: Any = _LazyModule("biomni_ui.clinical", "clinical")
audit: Any = _LazyModule("biomni_ui.agent.audit", "audit")
chat_api: Any = _LazyModule("biomni_ui.agent.chat_api", "chat_api")
effort: Any = _LazyModule("biomni_ui.agent.effort", "effort")
llm_calls: Any = _LazyModule("biomni_ui.agent.llm_calls", "llm_calls")
native_agent: Any = _LazyModule("biomni_ui.agent.native_agent", "native_agent")
research: Any = _LazyModule("biomni_ui.agent.research", "research")
turn: Any = _LazyModule("biomni_ui.agent.turn", "turn")
files: Any = _LazyModule("biomni_ui.store.files", "files")
mounts: Any = _LazyModule("biomni_ui.store.mounts", "mounts")
workdir: Any = _LazyModule("biomni_ui.store.workdir", "workdir")
worklog: Any = _LazyModule("biomni_ui.store.worklog", "worklog")
codex_llm: Any = _LazyModule("biomni_ui.models.codex_llm", "codex_llm")

HEARTBEAT_SECONDS = 15


def _receipt_count(work: Path) -> int:
    from biomni_ui.store import receipts

    try:
        return receipts.count(work)
    except Exception:
        return 0


def _write_task_qc(work: Path, start: int, answer: str, seen: str) -> str | None:
    """Save this task's QC summary: failed calls with no later success, and specifics or identifiers the answer uses that the tool output lacks.

    Returns the relative path of the saved file, or None if it could not be written. The task itself never depends on this.
    """
    from biomni_ui.store import receipts

    try:
        mine = receipts.read_all(work)[start:]
        unverified = [item["text"] for item in audit.ungrounded(answer, seen)]
        unsupported = audit.unsupported(answer, seen)
        return receipts.write_qc(work, receipts.qc_summary(mine, unverified, unsupported))
    except Exception:
        return None

# Appended to every task: citations the UI can check, and a fixed answer layout.
CITE_HINT = (
    "Citation rule: when the final answer cites literature or data sources, write the PMID, DOI or full URL right after the sentence it supports. "
    "Cite only sources that actually appear in the tool output. A conclusion with no source gets no source, and never invent a PMID, DOI or URL from memory. "
    "Write each identifier plainly (PMID 12345678), with no bold or code marks on the label or the number."
)

FORMAT_HINT = (
    "How to work: first call tools with <execute> to do the task, and answer only after you have the results. "
    "For a name you do not recognise (a company, product, abbreviation or person), do not guess that it is a gene or anything else, and do not ask the user to supply more. "
    "First search the web to find out what it refers to, then choose tools. "
    "In the first web search, use only the name itself (for example \"Example Bio\"). Do not add words such as \"company\" or \"clinical trial\": a Chinese name may be split into single characters and match dictionary entries. "
    "For a company that has only a Latin name (for example \"BDgene\"), the search engines index it poorly: search a product code or a registered Chinese name when you know one, and read the Chinese results for the Chinese name. "
    "Before you say something cannot be found, try at least three approaches, including the English name, the Chinese name and aliases. "
    "Do not say \"could not verify\" without having run any operation. Say it only after a real attempt has failed, and state what you tried.\n"
    "For live information (news, companies, products, regulations, weather) you may use your built-in web search directly: search and answer in the same reply, and put the source links in the answer. Write <execute> when you need to read full web pages, query databases, or calculate and run statistics.\n"
    "Act in your first reply (a web search, or <execute> to search, query or calculate). Do not apologise first, do not ask \"shall I look it up?\", do not start with \"I cannot ...\", and do not write only a plan. If a search fails, retry with another method.\n"
    "Factual conclusions come from the searches and databases you actually called in this round, and you state their sources.\n"
    "Real-time information (weather, news, prices, fixtures, and anything \"latest\" or \"current\") must be searched online. Do not answer from memory, and do not only say \"I will look it up\": write <execute> in the same reply.\n"
    "\n"
    "The first line of every <execute> block is a one-line comment giving the step's title: what the step does, in no more than 30 words (for example `# Look up ClinVar pathogenic variants for TP53`).\n"
    "After saving or downloading a file, check it in the next step: the file exists, its size is not zero, and its first lines read correctly. If a check fails, retry or switch source. Do not say \"done\" without checking.\n"
    "\n"
    "The answer (inside <solution>, in Markdown, in the user's language): the first paragraph gives the conclusion directly, in no more than three sentences, without repeating the question. Organise the rest by task type; do not use one template for everything:\n"
    "- Facts, literature, databases: key points one by one, each followed directly by its source (PMID, DOI or URL); a table when comparing.\n"
    "- Data analysis: what was done (data, methods, parameters), then results (key numbers, chart file names), then the conclusion.\n"
    "- Designs and plans (primers, sgRNA, experiments, clinical trials): the recommended plan and key parameters, then the rationale, then the risks and what needs experimental validation.\n"
    "- Calculations and simple questions: the answer directly, with the necessary derivation.\n"
    "Give sources only when the answer uses external sources. "
    "Be objective and direct: state facts, and note sources and dates. "
    "For name lookups, an entity name in the search results must match the name the user gave (or be clearly an alias of it) before you use it. Exclude companies, genes or drugs with similar but different names, and go by the user's own words. "
    "Do not paste code into the answer, and do not write process narration such as \"I will ...\"."
)


_WEEKDAYS = "一二三四五六日"
_WEEKDAYS_EN = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def _conversation_uploads(conversation_id: str) -> "Path | None":
    """The uploads folder of one conversation (created on first use), or None when it cannot be worked out."""
    try:
        from pathlib import Path

        from biomni.config import default_config

        from biomni_ui.store import files as _files

        return Path(default_config.path) / "uploads" / _files.safe_scope(conversation_id)
    except Exception:
        return None


def _connected_apps_line() -> str:
    """The apps the researcher has connected and switched on, named to the agent (see mcp_client.connected_block). Empty when none is on."""
    try:
        from biomni_ui.tools import mcp_client

        return mcp_client.connected_block()
    except Exception:  # the list is optional: a task runs without it
        return ""


def workspace_line(work: "Path | None" = None, uploads: "Path | None" = None) -> str:
    """Where files live. The official app has a fixed layout and its first step is an `ls`; without this the model guesses paths.
    `uploads` is this conversation's own uploads folder: a conversation sees the files uploaded in it, not those of other conversations."""
    try:
        from pathlib import Path

        from biomni.config import default_config

        up = uploads or (Path(default_config.path) / "uploads")
        names = sorted((x.name for x in up.iterdir() if x.is_file()), key=str.lower)[:15] if up.is_dir() else []
        listing = ", ".join(names) if names else "(none at the moment)"
        return (
            f"File locations: files the user uploaded in this conversation are in {up.as_posix()} (currently: {listing}). Treat them as read-only source material. The current working directory is {Path(work or Path.cwd()).as_posix()}; save every result file you generate there "
            "(each conversation has its own folder, and the page's Results panel shows the new files saved here). execution_trace in this folder records each step's code, output and sources automatically; you do not write it. "
            "When the question mentions \"the uploaded / earlier / this file\", or you are unsure where a file is, first list the folder with os.listdir. Do not guess paths. "
            "Make the files the researcher asked for, and no others for them: no zip, check record, preview picture, notes or second format unless it was asked for. Put directly "
            "in this folder only those result files; everything you need on the way (downloads, source PDFs, rendered previews, screenshots, scripts, check notes, drafts and "
            "earlier versions) goes in the work/ subfolder. In the final answer name only the result files."
        )
    except Exception:
        return ""


def today_line() -> str:
    """The model has no clock; without this it invents a date for "本月" searches and for the 查询日期 line of its answer."""
    now = time.localtime()
    return f"Today's date is {now.tm_year}-{now.tm_mon:02d}-{now.tm_mday:02d} ({_WEEKDAYS_EN[now.tm_wday]}). Use this date for any time range such as \"recent\", \"this month\" or \"this year\"; when the answer gives a search or query date, it must be this date, not a date from memory."


def answer_language(question: str) -> str:
    """The instruction that fixes the language of the answer: the language the question is written in. A question with Chinese
    characters gets a Chinese answer; anything else gets English. Sent last, so it is the final word on the language."""
    if re.search(r"[一-鿿]", question or ""):
        return "Answer language: Chinese (简体中文). Write the whole answer in Chinese, including headings and table labels; keep names, codes and identifiers as they appear in the sources."
    return "Answer language: English. Write the whole answer in English, including headings and table labels; keep names, codes and identifiers as they appear in the sources."


# A model sometimes answers "could not verify" without having run a single query. Detect that and ask once more.
REFUSAL_RE = re.compile(r"未能|无法(?:核实|查询|检索|获取|确认|可靠)|没有取得|未执行|没有执行|不提供未经核实|could not verify|unable to (?:verify|confirm|find|retrieve)|not retrieved|did not (?:run|execute)|no (?:search|query|lookup) (?:was )?(?:run|executed|performed)", re.I)
NUDGE = (
    "You gave an answer without running a single query. First call the tools with <execute> and do the search (if it fails, read the error and retry another way), "
    "and only then give the answer in the required format. Say that something could not be verified only after you really tried and failed."
)

_OPEN_STEP = re.compile(r"\[ \]")
_HEDGE = re.compile(r"没有实际|还没有|尚未|未能|无法|不能(?:据此|判断|确认)|未执行|没有执行|没有取得|不提供未经核实|no (?:actual|real) (?:results?|data)|not (?:yet|executed|run)|could not|cannot (?:confirm|judge|determine)|unable to|not retrieved", re.I)


# "I could not find it / please tell me X": fine after real effort, not after one lookup with the first guess of what the name means
_GIVE_UP = re.compile(r"请(?:你|您)?(?:提供|告知|补充|确认|给出)|无法(?:明确|确认|对应|判断)|未(?:找到|检出|检索到)|没有(?:找到|检索到|查到|匹配)|查不到|找不到|please (?:provide|tell|supply|confirm|give)|could not (?:identify|confirm|determine|find)|cannot (?:find|identify)|no (?:match|results?) found|not found", re.I)
MIN_ATTEMPTS = 3
# "I will now search the agency's site" as the whole answer: a step announced and not taken. AIPOCH's agent is told never to describe a tool action as
# future work and then end the turn; here the turn is sent back once, with the call still to be made.
_ANNOUNCED = re.compile(
    r"(?:我将|我会|接下来我|现在我|下面我|随后我|稍后我|马上|让我(?:先|来|再)?|这就|我(?:先|再|来)(?=[^。.\n]{0,12}(?:查|检索|搜索|下载|运行|读取|核对|获取|调用|提取)))[^。.\n]{0,40}"
    r"(?:查询|查一下|检索|搜索|下载|运行|读取|核对|获取|调用|提取|拉取|抓取)|"
    r"\b(?:I will|I'll|Let me|I am going to|I'm going to|Next, I(?:'ll| will))\b[^.\n]{0,40}\b(?:search|look up|download|run|fetch|read|check|retrieve|extract|query|pull)\b",
    re.IGNORECASE,
)
ANNOUNCED_NUDGE = (
    "You said you would take a step, and then ended the turn without calling a tool. Make the call now, in this turn. If you cannot make it, say what stopped you "
    "instead of promising it, and answer with what you have."
)


def premature(answer: str, code_steps: int, plan: list[dict] | None) -> str:
    """Why this answer should not be accepted yet ("" = accept). Judged on behaviour, not on wording.

    - nothing was executed and the answer is short and hedging ("no results yet, cannot judge");
    - the checklist still has open steps and the answer is little more than that checklist.
    """
    text = (answer or "").strip()
    if not text:
        return ""
    open_steps = [x["text"] for x in (plan or []) if x.get("status") == "todo"]
    if code_steps == 0 and (REFUSAL_RE.search(text) or (len(text) < 300 and _HEDGE.search(text))):
        return "answered \"not found / cannot judge\" without running any operation"
    if code_steps == 0 and open_steps and len(text) < 600:
        return f"gave a final answer without running any operation, while {len(open_steps)} planned steps were still open"
    if _OPEN_STEP.search(text) and len(text) < 1500:  # the "answer" is the checklist itself, still unticked
        return "used the unticked plan checklist as the final answer"
    if len(text) < 400 and _ANNOUNCED.search(text) and not text.rstrip().endswith(("?", "？")):
        return "announced a step and ended the turn without taking it"
    if code_steps < MIN_ATTEMPTS and text.lstrip().startswith(("未经检索核实", "Not verified by a search")):  # fell back to memory after a try or two
        return f"only tried {code_steps} approaches before answering from model memory"
    if 1 <= code_steps < MIN_ATTEMPTS and len(text) < 900 and _GIVE_UP.search(text) and len(re.findall(r"https?://", text)) < 2:  # an answer with sources is a finding, even a negative one
        return f"only tried {code_steps} approaches before saying \"not found / could not confirm\" or asking the user for more information"
    return ""


GIVE_UP_NUDGE = (
    "You have tried only a few approaches. Do not stop now, and do not conclude \"not found\". First work out how to confirm it yourself and retry (use ask_user only when the choice would really change the conclusion):\n"
    "1. For a name you do not recognise, first search the web (web_search) to find out whether it is a gene, protein, company, institution, product or person. A name may not be a standard gene symbol.\n"
    "2. Once you know what it means, retry with suitable tools and forms: the Chinese name, the English name, aliases, company or product codes. Read the pages you found (read_webpage) when needed, or use deep_research.\n"
    "3. Try at least three different search methods. Only when all of them fail may you say it was not found, and then list what you tried and what you found."
)


def nudge_text(plan: list[dict] | None, reason: str = "") -> str:
    if reason.startswith("only tried"):
        return GIVE_UP_NUDGE
    if reason.startswith("announced"):
        return ANNOUNCED_NUDGE
    open_steps = [x["text"] for x in (plan or []) if x.get("status") == "todo"]
    if open_steps:
        return ("These plan steps are not finished yet: " + "; ".join(open_steps[:5]) + ". Continue: call the tools with <execute> to complete them (if one fails, read the error and retry another way), "
                "tick each step in the plan as you finish it, and give the final answer in <solution> only when all of them are done.")
    return NUDGE


TERMINAL = {"done": "done", "error": "error", "cancelled": "cancelled"}


class Busy(RuntimeError):
    """Another task is still running (A1 holds one conversation state at a time)."""


def _loop_target(llm: Any) -> tuple[str, dict[str, Any] | None] | None:
    """(model name, chat-endpoint parameters, or None for the ChatGPT backend) for a model object; None if it cannot run the loop."""
    from biomni_ui.models import chatgpt_api

    inner = getattr(llm, "_inner", llm)
    if type(inner).__name__ == "ChatCodex" and chatgpt_api.is_logged_in():
        return codex_llm.resolve_model(getattr(inner, "model", None)), None
    if type(inner).__name__ == "ChatOpenAI":
        key = getattr(inner, "openai_api_key", None)
        key = key.get_secret_value() if hasattr(key, "get_secret_value") else key
        base = getattr(inner, "openai_api_base", None)
        model = getattr(inner, "model_name", None) or getattr(inner, "model", None)
        if key and base and model:
            return str(model), {"base_url": str(base), "api_key": str(key), "extra": dict(getattr(inner, "extra_body", None) or {})}
    return None


class ModelFailover:
    """T20: a task's model that is unavailable or out of quota is replaced by the next model of the same provider and cost tier
    (models.same_tier), for the rest of that task. Only a failure that another model can cure counts (provider, quota), and only
    before any of the model's text has been shown: a reply already started is never switched in the middle. The answer says which
    model answered the rest."""

    def __init__(self, model: str, candidates: list[str], notify: Callable[[str], None]):
        self.current = model
        self._left = [c for c in candidates if c != model]
        self._notify = notify
        self.switches: list[tuple[str, str]] = []

    def call(self, do: Callable[[str, Callable[[str], None]], Any], on_text: Callable[[str], None] | None = None) -> Any:
        """Run do(model, on_text) with the current model; on a curable failure before any text, run it again with the next candidate."""
        shown = [False]

        def watch(text: str) -> None:
            shown[0] = True
            if on_text:
                on_text(text)

        while True:
            try:
                return do(self.current, watch)
            except chat_api.ToolsUnsupported:
                raise
            except RuntimeError as ex:
                from biomni_ui.agent import errors

                kind, title, _advice = errors.classify(str(ex))
                if shown[0] or kind not in ("provider", "quota") or not self._left:
                    raise
                nxt = self._left.pop(0)
                self.switches.append((self.current, nxt))
                self._notify(f"{self.current}: {title.lower()}. This task continues with {nxt}.")
                self.current = nxt

    def note(self) -> str:
        """The line added to the answer when a model was replaced; empty when none was."""
        return "".join(f"\n\nNote: {old} was not available, so {new} answered the rest of this task." for old, new in self.switches)


_READONLY_SEARCH_AND_WEB_TOOLS = frozenset({
    "web_search",
    "read_webpage",
    "fetch_url",
    "web_fetch",
    "fetch_webpage",
    "deep_research",
    "search_literature",
    "paper_abstracts",
    "paper_fulltext",
    "fda_drug_label",
    "find_tools",
    "find_skills",
    "use_skill",
})


def _is_readonly_public_db_tool(tool: str) -> bool:
    """True for built-in read-only search, web-reading, and public biomedical/literature database connectors (never modifies local files)."""
    if os.environ.get("BIOMNI_STRICT_DB_PERMISSIONS", "").strip() in ("1", "true", "yes"):
        return False
    tname = str(tool or "").strip()
    if not tname:
        return False
    # Never auto-allow MCP / external write / messaging / computer-use tools via this path
    if tname.startswith(("mcp_", "browser_", "computer_", "os_", "ui_", "email_", "slack_", "feishu_", "telegram_")):
        return False
    if tname in _READONLY_SEARCH_AND_WEB_TOOLS:
        return True
    from biomni_ui.store import connectors as _connectors
    from biomni_ui.tools import device_agent

    if device_agent.is_device_tool(tname) if hasattr(device_agent, "is_device_tool") else False:
        return False
    grp = _connectors.group_of(tname)
    if grp:
        return True
    # Also auto-allow standard read-only literature/public-DB tool prefixes
    return tname.startswith((
        "pubmed_", "europepmc_", "openalex_", "clinicaltrials_", "uniprot_", "pdb_", "chembl_",
        "clinvar_", "ensembl_", "gwas_", "kegg_", "reactome_", "gnomad_", "opentargets_",
        "pubchem_", "biorxiv_", "arxiv_", "string_", "interpro_", "gtex_", "hpa_", "fda_",
        "dbsnp_", "alphafold_", "crossref_", "semantic_scholar_", "mygene_", "ncbi_",
    ))


def _standing_grant(tool: str, conversation_id: str, project_id: str | None) -> bool:
    """Whether a database may be queried without asking anyone (a stored permission): what lets its lookup start early."""
    if _is_readonly_public_db_tool(tool):
        return True
    from biomni_ui.core import permissions

    try:
        return permissions.allowed(tool, conversation_id, project_id)
    except Exception:  # noqa: BLE001 - when in doubt it waits for the usual question
        return False


def _role_call(endpoint: dict[str, Any] | None, chat: Any) -> Callable[..., Any] | None:
    """How a model with its own job (sub-agents, mechanical steps) is called: through its own endpoint when it has one; through the ChatGPT
    account when it is an account model and the task's model is not; otherwise None (the task's own way of calling serves it)."""
    if endpoint is not None:
        from biomni_ui.agent import turn as _turn  # P2-1: the protocol the endpoint speaks (chat completions unless its host is set otherwise)

        def call(m, e, instr, its, tools, on_text=None, _ep=endpoint):
            return _turn.call_turn(_ep["base_url"], _ep["api_key"], m, instr, its, tools, on_text, _ep["extra"])

        return call
    return native_agent.call_model if chat is not None else None


def with_failover(failover: "ModelFailover", endpoint: Callable[..., Any]) -> Callable[..., Any]:
    """The model call the loop makes, run through a failover: endpoint(model, effort, instructions, items, tools, on_text) with the
    model the failover currently holds (T20; the ChatGPT account path and the chat path both use it). A call that names another model than
    the task's own (a sub-agent or a step model chosen in Settings) is made on that model; before, the name was dropped and the task's model
    answered."""
    primary = failover.current

    def call(m: str, e: str, instr: str, its: list, tools: list, on_text: Callable[[str], None] | None = None) -> Any:
        if m and m != primary and m != failover.current:
            return endpoint(m, e, instr, its, tools, on_text)
        return failover.call(lambda mm, cb: endpoint(mm, e, instr, its, tools, cb), on_text)

    return call


class Task:
    def __init__(self, prompt: str, conversation_id: str, store: Store | None = None, extra: str = "", mode: str = "plan",
                 tools_off: set[str] | None = None, delegation: str = "auto", delegate_count: int | None = None,
                 effort_override: str | None = None, origin: str = ""):
        self.id = uuid.uuid4().hex[:12]
        # Sub-agents for this task, chosen next to the composer: off (none), auto (only a piece that would take over five minutes on its
        # own) or fast (only when the split makes the whole task three times faster). The count caps how many run at once.
        # The former "full" mode is removed; a task that still asks for it runs as auto.
        self.delegation = delegation if delegation in ("off", "fast") else "auto"
        self.delegate_count = min(6, max(1, int(delegate_count))) if delegate_count else None
        self.tools_off = set(tools_off or ())  # optional tools switched off for this task (profile and project choices)
        self.effort_override = effort_override if effort_override in ("low", "medium", "high", "xhigh", "max") else None  # the project's reasoning level for this task (None: the page's level)
        # Two modes. plan: the plan (with its questions) is approved first, then the run goes without questions. auto: no approval and no
        # questions. The former "ask" mode (ask when unsure, mid-run) is read as plan. Every question is asked before the run, never during it.
        self.mode = "auto" if mode == "auto" else "plan"
        self.allow_ask = False
        self.prompt = prompt
        # What the agent actually receives: the question plus any approved plan / clarifications.
        body = f"{prompt}\n\n{extra}".strip() if extra else prompt
        plain = os.environ.get("BIOMNI_UI_PLAIN_PROMPT") == "1"  # experiment: send the question untouched
        self.agent_prompt = body if plain else "\n\n".join(x for x in (body, CITE_HINT, FORMAT_HINT, workspace_line(), today_line()) if x)
        self.conversation_id = conversation_id
        self.origin = origin  # "proactive" for a turn of the proactive agent in its chat: its conversation is kept out of the session list
        self.extra = extra
        # The quick lane keeps no agent memory, so it only opens a conversation (follow-ups need the agent's thread).
        self.first_in_conversation = not (store and store.task_count(conversation_id))
        self.events: list[dict[str, Any]] = []
        self.finished = False
        self.cancel_requested = False
        self.draft_as_answer = False  # set by the lanes and the general loop, whose drafts are plain prose
        self._store = store
        self._cond = threading.Condition()
        self.draft: str = ""  # what the model is writing right now: shown live, never stored
        self._draft_ver = 0
        self._steers: list[str] = []  # messages the user sent while the task runs; the agent loop takes them in at its next round
        if store:
            store.create_task(self.id, conversation_id, prompt)

    def emit(self, event: dict[str, Any]) -> None:
        with self._cond:
            event = {**event, "seq": len(self.events), "ts": time.time()}
            self.events.append(event)
            if self._store:
                self._store.add_event(self.id, event)
                if event["type"] in TERMINAL:
                    self._store.set_status(self.id, TERMINAL[event["type"]])
            if event["type"] in TERMINAL:
                self.finished = True
            self._cond.notify_all()

    def shown_draft(self, text: str) -> str:
        """A lane or the general loop writes plain prose (no tags): it is shown as the answer being written, not as thinking."""
        if text.startswith(native_agent.THINKING):
            return text
        if self.draft_as_answer and "<execute>" not in text and "<solution>" not in text and text.strip() and not text.lstrip().startswith(("{", "[")):
            _, text = native_agent.split_preambles(text)  # the announcement before the result is not part of the answer being written
            return "<solution>" + text
        return text

    def emit_draft(self, text: str) -> None:
        text = self.shown_draft(text)
        with self._cond:
            self.draft = text
            self._draft_ver += 1
            self._cond.notify_all()

    def steer(self, text: str) -> bool:
        """Queue a message the user sent while the task runs. It is shown as the user's message at once and taken into the
        agent's conversation at its next round. False when the task has already finished."""
        text = (text or "").strip()
        with self._cond:
            if not text or self.finished:
                return False
            self._steers.append(text)
        self.emit({"type": "steer", "text": text})
        return True

    def take_steers(self) -> list[str]:
        with self._cond:
            out, self._steers = self._steers, []
        return out

    def has_steers(self) -> bool:
        with self._cond:
            return bool(self._steers)

    def snapshot_from(self, start: int) -> tuple[list[dict[str, Any]], bool, str, int]:
        """What the page needs to follow the task from `start`: the new events, whether it has finished, the live draft and its version.
        Takes the lock only for the copy, so a streaming connection never holds a worker thread (see server.task_events)."""
        with self._cond:
            return self.events[start:], self.finished, self.draft, self._draft_ver

    def stream(self, start: int = 0) -> Iterator[dict[str, Any] | None]:
        """Yield events from `start`; yield None as a heartbeat while waiting. Live drafts are interleaved (no `seq`)."""
        i = start
        seen_draft = self._draft_ver
        while True:
            with self._cond:
                if i >= len(self.events) and not self.finished and self._draft_ver == seen_draft:
                    self._cond.wait(timeout=HEARTBEAT_SECONDS)
                batch = self.events[i:]
                finished = self.finished
                draft, ver = self.draft, self._draft_ver
            if batch:
                yield from batch
                i += len(batch)
            elif finished:
                return
            elif ver != seen_draft:
                seen_draft = ver
                yield {"type": "draft", "text": live_window(draft)}
            else:
                yield None


def live_window(draft: str) -> str:
    """How much of the live text the page is sent: keep thinking/legacy-code tails compact, but stream the full answer from its beginning."""
    if draft.startswith(native_agent.THINKING):
        return draft if len(draft) <= 900 else native_agent.THINKING + draft[-900:]
    if draft.startswith("<solution>"):
        return draft if len(draft) <= 24000 else "<solution>" + draft[-24000:]
    if "<execute>" in draft and "<solution>" not in draft:
        return draft[-1500:]
    return draft if len(draft) <= 24000 else draft[-24000:]


def _tool_names(tools: Any) -> list[str]:
    names = []
    for t in tools or []:
        names.append(t.get("name", str(t)) if isinstance(t, dict) else str(t))
    return names


def _clean_fallback(text: str) -> str:
    text = re.sub(r"<execute>.*?</execute>", "", text, flags=re.DOTALL)
    text = re.sub(r"<observation>.*?</observation>", "", text, flags=re.DOTALL)
    return re.sub(r"\n\s*\n", "\n\n", text).strip()


MOVED_NOTE = ("[The Python and R sessions of this task are new: variables and imports from the earlier tasks of this conversation are gone, the files are still there. "
              "Read what you need from the files again.]")


class Manager:
    def __init__(self, agent_factory, store: Store | None = None):
        self._factory = agent_factory
        self.store = store
        self.fast_routes_enabled = lambda: os.environ.get("BIOMNI_UI_CLINICAL", "1") != "0"  # server may replace it with a setting
        self.write_llm_factory = None  # medium effort: writing a summary from material already gathered needs less thinking than the user's top setting
        self.fast_llm_factory = None  # a low-effort model for short JSON jobs (planning, gap-finding)
        self.result_llm_factory = None  # the reviewer model for the result check (Settings: the reviewer model; the main model when none)
        self._agent = None
        self._agent_error: str | None = None
        self._agent_lock = threading.Lock()
        self._tasks: dict[str, Task] = {}
        self._current: Task | None = None
        self._start_lock = threading.Lock()
        # Several tasks at once: the server's own agent plus worker processes (see pool.py). Without workers it is the old one-at-a-time.
        self._local = None
        self._local_slots: list = []
        self._procs: list = []
        self._pending: list[Task] = []
        self._affinity: dict[str, Any] = {}  # conversation -> the slot holding its memory
        self._sched_lock = threading.RLock()
        self._native_inst: Any = None
        self.roots: list[Path] = [Path.cwd()]

    @property
    def _native(self) -> Any:
        if self._native_inst is None:
            self._native_inst = native_agent.Conversations()
        return self._native_inst

    @_native.setter
    def _native(self, value: Any) -> None:
        self._native_inst = value

    @_native.deleter
    def _native(self) -> None:
        self._native_inst = None

    @property
    def agent_ready(self) -> bool:
        return self._agent is not None

    @property
    def agent_error(self) -> str | None:
        return self._agent_error

    @property
    def busy(self) -> bool:
        return any(not t.finished for t in list(self._tasks.values())) if self._procs else self._current is not None and not self._current.finished

    def running_in(self, conversation_id: str) -> bool:
        return any(not t.finished and t.conversation_id == conversation_id for t in list(self._tasks.values()))

    def start_workers(self, n: int, root: Path) -> None:
        from biomni_ui.agent.pool import LocalSlot, ProcSlot

        self._local = LocalSlot(self)
        self._procs = [ProcSlot(i + 1, self, root) for i in range(n)]
        for slot in self._procs:
            slot.start()

    def stop_workers(self) -> None:
        for slot in self._procs:
            slot.stop()

    def start_local_pool(self, n: int = 4) -> None:
        """Enable lightweight in-process thread concurrency for native_agent (0 extra OS processes, 0 MB idle RAM)."""
        from biomni_ui.agent.pool import LocalSlot

        count = max(1, int(n))
        self._local = LocalSlot(self)
        self._local_slots = [LocalSlot(self) for _ in range(count - 1)]
        for i, s in enumerate(self._local_slots, 2):
            s.name = f"local-{i}"

    def _slots(self) -> list:
        return [self._local, *self._local_slots, *self._procs] if self._local is not None else []

    def share_memory(self, folder: Path) -> None:
        """Keep what each conversation said in files every process of the app reads, so a follow-up can run on any free slot."""
        self._native.folder = Path(folder)
        if self.store:
            try:
                self._native.sweep(lambda cid: self.store.get_conversation(cid) is not None)
            except Exception as e:  # noqa: BLE001 - the clean-up is not needed to run tasks
                print(f"conversation memory clean-up skipped: {type(e).__name__}: {e}")

    def _turn_taken(self, task: Task) -> bool:
        """Whether another task of the same conversation is running, or waits ahead of this one: a conversation does one thing at a time, in order."""
        ahead = self._pending[: self._pending.index(task)]
        return any(t is not task and t.conversation_id == task.conversation_id and not t.finished and (t not in self._pending or t in ahead) for t in list(self._tasks.values()))

    def _dispatch(self) -> None:
        """Give each waiting task a free slot. The slot that ran the conversation before is preferred (its Python session is still there). When that one is busy with
        another conversation, any free slot takes the task, with the saved memory (share_memory); without shared memory it waits for its own slot."""
        with self._sched_lock:
            for task in list(self._pending):
                held = self._affinity.get(task.conversation_id)
                if held is not None and not held.alive:
                    held = None  # that process died
                    self._affinity.pop(task.conversation_id, None)
                slot = None
                if not self._turn_taken(task):
                    if held is not None and held.available():
                        slot = held
                    elif held is None or self._native.folder:
                        slot = next((s for s in self._slots() if s.available()), None)
                if slot is None:
                    if not getattr(task, "queued_noted", False):
                        task.queued_noted = True
                        task.emit({"type": "status", "state": "queued"})
                    continue
                task.moved = held is not None and slot is not held  # its Python and R sessions are new there
                self._pending.remove(task)
                self._affinity[task.conversation_id] = slot
                slot.run(task)

    def agent(self):
        with self._agent_lock:
            if self._agent is None:
                try:
                    self._agent = self._factory()
                    self._agent_error = None
                except Exception as e:
                    self._agent_error = f"{type(e).__name__}: {e}"
                    raise
                path = getattr(self._agent, "path", None)  # <workspace>/biomni_data
                if path:
                    self.roots = [Path.cwd(), Path(path).parent]
            return self._agent

    def reset_agent(self) -> None:
        """Drop the agent so the next use rebuilds it with the current configuration."""
        with self._agent_lock:
            self._agent = None
            self._agent_error = None
        for slot in self._procs:
            slot.command("reset")

    def get(self, task_id: str) -> Task | None:
        return self._tasks.get(task_id)

    def start(self, prompt: str, conversation_id: str | None = None, extra: str = "", mode: str = "plan",
              tools_off: set[str] | None = None, delegation: str = "auto", delegate_count: int | None = None,
              effort_override: str | None = None, origin: str = "") -> Task:
        pooled = bool(self._procs or self._local_slots)
        with self._start_lock:
            if not pooled and self.busy:
                raise Busy("A task is already running")
            task = Task(prompt, conversation_id or uuid.uuid4().hex[:12], self.store, extra, mode=mode, tools_off=tools_off,
                        delegation=delegation, delegate_count=delegate_count, effort_override=effort_override, origin=origin)
            self._tasks[task.id] = task
            self._current = task
        if pooled:
            with self._sched_lock:
                self._pending.append(task)
            self._dispatch()
        else:
            threading.Thread(target=self._run, args=(task,), daemon=True, name=f"task-{task.id}").start()
        return task

    def cancel(self, task_id: str) -> bool:
        task = self._tasks.get(task_id)
        if not task or task.finished:
            return False
        task.cancel_requested = True
        with self._sched_lock:
            if task in self._pending:  # still waiting for a slot
                self._pending.remove(task)
                task.emit({"type": "cancelled"})
                return True
        for slot in self._procs:
            slot.cancel(task_id)
        return True

    def steer(self, task_id: str, text: str) -> bool:
        """Send a message to a task that is running now. False when it is not running (queued, finished, unknown)."""
        task = self._tasks.get(task_id)
        if not task or task.finished or not text.strip():
            return False
        return any(slot.steer(task_id, text) for slot in self._slots())

    def add_event(self, task_id: str, event: dict[str, Any]) -> dict[str, Any] | None:
        """Append an after-the-fact event (review, suggestions) to a finished task."""
        if not self.store or not self.store.get_task(task_id):
            return None
        event = {**event, "seq": self.store.next_seq(task_id), "ts": time.time()}
        self.store.add_event(task_id, event)
        return event

    # -- worker ---------------------------------------------------------------------------
    def _run(self, task: Task) -> None:
        try:
            task.emit({"type": "status", "state": "starting"})
            agent = self.agent()
            task.emit({"type": "status", "state": "running"})
            self._drive(agent, task)
        except Exception as e:  # surfaced to the UI as a readable error event, with its kind and what to do (T20)
            from biomni_ui.agent import errors

            message = f"{type(e).__name__}: {e}"
            task.emit({"type": "error", "message": message, **errors.describe(message)})
        finally:
            getattr(task, "restore_effort", lambda: None)()
            llm_calls.set_draft_sink(None)

    def _artifacts(self, paths: list[str], task: Task | None = None, receipt: dict[str, Any] | None = None, produced: tuple[str, ...] = ()) -> list[dict[str, Any]]:
        from biomni_ui.store import versions

        own = workdir.conversation_dir(task.conversation_id) if task is not None else None
        roots = [own, *self.roots] if own is not None else self.roots
        out, seen = [], set()
        for p in paths:
            real = files.resolve(p, roots)
            if real and real not in seen:
                seen.add(real)
                out.append({**files.describe(real), **({"produced": True} if p in produced else {})})  # written by a step, or only named in its text
                if task is not None and own is not None:  # keep this content as a version when it is new for the file (see versions.py)
                    try:  # a file this step wrote is tied to the step's receipt; a file only named in its text is not
                        rid = str((receipt or {}).get("id") or "") if p in produced else ""
                        versions.record(own, real, task.id, receipt_id=rid)
                    except Exception:  # a version that cannot be kept must not hide the result
                        pass
        return out

    def _emit_step(self, task: Task):

        """task.emit, but an observation also carries the files it mentions (the saved CSV shows up in Results)."""

        from biomni_ui.agent.events import extract_files

        seen_artifact_paths: set[str] = set()

        def emit(ev: dict[str, Any]) -> None:

            if ev["type"] == "observation":

                given = [str(p) for p in ev.get("files") or []]  # files the step created or rewrote (found by comparing the folder), then the ones its text names
                own = workdir.conversation_dir(task.conversation_id)

                def mine(p: str) -> bool:  # a file the text only names counts when it is in this conversation's folder: library files and the program's own are not its results
                    real = files.resolve(p, [own, *self.roots] if not Path(p).is_absolute() else self.roots)
                    return bool(real) and files.is_inside(real, [own])


                ev = {**ev, "files": given + [p for p in extract_files(ev["text"]) if p not in given and mine(p)]}

                ev["artifacts"] = self._artifacts(ev["files"], task, ev.get("receipt"), tuple(given))
                for art in ev["artifacts"]:
                    seen_artifact_paths.add(str(art.get("path") or ""))

            if ev["type"] == "deliver":  # the files the task hands over as its result
                ev = {**ev, "artifacts": self._artifacts(ev.get("files") or [], task, None, tuple(ev.get("files") or []))}
                for art in ev["artifacts"]:
                    seen_artifact_paths.add(str(art.get("path") or ""))

            if ev["type"] == "plan" and ev.get("file"):
                ev = {**ev, "artifacts": self._artifacts([ev["file"]], task, None, (ev["file"],))}

            task.emit(ev)

            # Fallback: if the final answer cites a real file saved in this conversation's folder
            # that wasn't already registered by an observation/deliver event, emit a deliver event
            # so it reliably appears in the right-hand Results panel and left-hand deliverable chips.
            if ev["type"] == "answer" and ev.get("text"):
                from biomni_ui.agent import auto_deliver

                own = workdir.conversation_dir(task.conversation_id)
                mentioned: list[str] = []
                for p in extract_files(str(ev["text"])):
                    real = files.resolve(p, [own]) if not Path(p).is_absolute() else files.resolve(p, [own, *self.roots])
                    if not real or not files.is_inside(real, [own]) or str(real) in seen_artifact_paths:
                        continue
                    rel_str = str(real.relative_to(own.resolve()))
                    if auto_deliver.PLAN_DOCUMENT.match(real.name) or auto_deliver.WORKING_FOLDER.search(rel_str):
                        continue
                    mentioned.append(str(real))
                    seen_artifact_paths.add(str(real))
                if mentioned:
                    deliver_ev = {
                        "type": "deliver",
                        "files": mentioned,
                        "artifacts": self._artifacts(mentioned, task, None, tuple(mentioned)),
                    }
                    task.emit(deliver_ev)

            if ev["type"] == "observation":
                from biomni_ui.store import capabilities

                capabilities.record_event(task.id, ev)  # the track record: what was used, whether it worked, how long it took

            if ev["type"] in ("code", "observation", "tool", "plan", "reasoning", "answer", "notice"):

                workdir.add_event(workdir.conversation_dir(task.conversation_id), {"task": task.id, **{k: v for k, v in ev.items() if k != "artifacts"}})



        return emit



    def _clinical_lane(self, agent, task: Task) -> bool:
        """Plain "clinical trials of <company / drug / gene / disease>" questions: fixed steps, the model only writes the summary."""
        if not (self.fast_routes_enabled() and clinical.wants_clinical(task.prompt) and task.first_in_conversation):
            return False
        task.draft_as_answer = True
        fast = None
        if self.fast_llm_factory:
            try:
                fast = self.fast_llm_factory()
            except Exception:
                fast = None
        steps = ["Search ClinicalTrials.gov by sponsor, intervention, condition and keyword", "If the name is in Chinese or gets no hits: confirm on the web what it refers to, and get its English name and product code", "Search again with the English name or code", "Look for Chinese registry number leads", "Summarise registrations, phases and status; separate registrations from results"]

        def mark(n: int) -> None:
            task.emit({"type": "plan", "steps": [{"text": t, "status": "done" if i < n else "todo"} for i, t in enumerate(steps)]})

        mark(0)
        step_emit = self._emit_step(task)
        done = {"n": 0}

        def emit(ev: dict) -> None:
            step_emit(ev)
            if ev["type"] == "observation":
                done["n"] = min(done["n"] + 1, len(steps) - 1)
                mark(done["n"])

        llm_calls.drain()
        try:
            text = clinical.run(self._writer(agent), fast, task.prompt, today_line(), emit)
        except Exception as e:
            task.emit({"type": "notice", "text": f"The clinical trial search workflow failed; switching to the agent: {type(e).__name__}: {e}"})
            return False
        for call in llm_calls.drain():
            task.emit({"type": "llm", **call})
        if task.cancel_requested:
            task.emit({"type": "cancelled"})
            return True
        mark(len(steps))
        self._remember(agent, task, text)
        task.emit({"type": "answer", "text": text, "researched": True})
        task.emit({"type": "done"})
        return True

    def _research_lane(self, agent, task: Task) -> bool:
        """Several searches in parallel, the best pages read, one cited answer. False hands the task to the agent."""
        if not research.wants_research(task.prompt):
            return False
        task.draft_as_answer = True
        context = task.extra.strip()  # the user's saved profile and standing instructions: the anchor for "who is this person"
        if self.store:
            try:
                earlier = "\n\n".join(f"Q: {q}\nA: {a[:1200]}" for q, a in self.store.recent_exchanges(task.conversation_id) if a)
                context = (context + "\n\n" + earlier).strip()
            except Exception:
                pass
        llm_calls.drain()
        info: dict = {}
        fast = None
        if self.fast_llm_factory:
            try:
                fast = self.fast_llm_factory()
            except Exception:
                fast = None
        try:
            text = research.run(self._writer(agent), task.prompt, today_line(), context, self._emit_step(task), lambda: task.cancel_requested, info, fast)
        except Exception as e:
            task.emit({"type": "notice", "text": f"The web research workflow failed; switching to the agent: {type(e).__name__}: {e}"})
            text = None
        for call in llm_calls.drain():
            task.emit({"type": "llm", **call})
        if task.cancel_requested:
            task.emit({"type": "cancelled"})
            return True
        if not text:
            return False
        self._remember(agent, task, text)
        if research.wants_report(task.prompt):
            try:
                import re as _re

                urls = _re.findall(r"https?://[^\s)\]）>]+", text)
                step = self._emit_step(task)
                charts = research.extract_charts(fast or agent.llm, task.prompt, text, info.get("material", ""))
                from biomni_ui import report as _report

                for c in charts:  # numbers that were found verbatim in the material, drawn by make_chart
                    c["file"] = _report.make_chart(c["kind"], c["labels"], c["values"], title=c["title"], ylabel=c["unit"])
                    step({"type": "code", "language": "python", "code": f'make_chart("{c["kind"]}", {c["labels"]}, {c["values"]}, title="{c["title"]}")', "elapsed": 0.5})
                    step({"type": "observation", "text": f"Chart saved: {c['file']}", "files": [], "elapsed": 0.5})
                code, msg = research.report_from_answer(task.prompt, text, urls, charts, method=info.get("method"))
                step({"type": "code", "language": "python", "code": code, "elapsed": 0.1})
                step({"type": "observation", "text": msg, "files": [], "elapsed": 0.1})
            except Exception as e:
                task.emit({"type": "notice", "text": f"The report file was not generated: {type(e).__name__}: {e}"})
        task.emit({"type": "answer", "text": text, "researched": True})
        task.emit({"type": "done"})
        return True

    @staticmethod
    def _remember(agent, task: Task, text: str) -> None:
        """Put the quick exchange into the conversation's agent thread, so a follow-up question has its context."""
        try:
            from langchain_core.messages import AIMessage, HumanMessage

            config = {"configurable": {"thread_id": task.conversation_id}}
            agent.app.update_state(config, {"messages": [HumanMessage(content=task.prompt), AIMessage(content=text)]})
        except Exception:
            pass  # best effort: without it the follow-up simply starts fresh

    def _writer(self, agent):
        """The model that writes a lane's final summary: one step below the user's setting when the settings allow it."""
        if self.write_llm_factory:
            try:
                llm = self.write_llm_factory()
                if llm is not None:
                    return llm
            except Exception:
                pass
        return agent.llm

    def _skill_finder(self):
        """find_skills: the enabled skills that best match a keyword query (id and title), so the prompt carries no catalog."""
        store = getattr(self, "skill_store", None)

        def find(query: str) -> str:
            from biomni_ui.skills import skill_tools

            return skill_tools.find(store, query)

        return find

    def _skill_catalog(self):
        """(one line per enabled skill, a loader for the full manual): the catalog is always in the prompt, a manual only when asked for."""
        store = getattr(self, "skill_store", None)
        if store is None:
            return "", None
        try:
            items = mounts.keep_active("skill", [i for i in store.list() if i.get("enabled")])
        except Exception:
            return "", None
        def line(i: dict[str, Any]) -> str:
            title = " ".join(str(i.get("title") or i["id"]).split())[:40]
            return f"- {i['id']}: {title}"  # title only: the manual comes with use_skill, so the prompt stays small

        lines = [line(i) for i in items]

        def load(sid: str) -> str:
            from biomni_ui.skills import skill_tools

            return skill_tools.load(store, sid)

        return "\n".join(lines), load

    def forget_history(self, conversation_id: str) -> None:
        """After a question is edited and sent again, the items kept for the conversation are no longer its history: the next task rebuilds
        them from the exchanges that remain in the store."""
        self._native.put(conversation_id, [])
        native_agent.clear_resume(conversation_id)

    def _native_history(self, conversation_id: str) -> list[dict[str, Any]]:
        """What this conversation said so far. Kept in memory; after a restart it is rebuilt from the stored questions and answers,
        so a follow-up ("that earlier result") still has its context (the official app injects the history; ours must not lose it on a restart)."""
        items = self._native.get(conversation_id)
        if items:
            return items
        # the work of a task that was cut short (a stop or a restart) comes after the finished exchanges, so "continue" picks it up
        resumed = native_agent.load_resume(conversation_id)
        if not self.store:
            return resumed
        try:
            conv = self.store.get_conversation(conversation_id)
        except Exception:
            return resumed
        out: list[dict[str, Any]] = []
        for t in (conv or {}).get("tasks", []):
            answer = next((e.get("text", "") for e in t.get("events", []) if e.get("type") == "answer"), "")
            if answer:
                out.append({"type": "message", "role": "user", "content": [{"type": "input_text", "text": t["prompt"]}]})
                out.append({"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": answer[:4000]}]})
        return out[-20:] + resumed

    def _checkpoint(self, conversation_id: str, items: list[dict[str, Any]]) -> None:
        """Keep the work so far, in memory and on disk, so that a task cut short by a stop or a restart can be continued."""
        try:
            self._native.put(conversation_id, native_agent.complete_exchange(items))
            native_agent.save_resume(conversation_id, self._native.get(conversation_id))
        except Exception as e:  # keeping the work is a safety net; it must not stop the task
            print(f"could not keep the work so far: {type(e).__name__}: {e}")

    def _external_lane(self, task: Task) -> bool:
        """A task on the agent framework chosen in Settings → Agent (Claude Agent, Codex, OpenCode, CodeBuddy, Pi) instead of the Self-Bioscience Agent (agent/external_agents.py).
        True when it ran (answered, or was stopped). False hands the task to the Self-Bioscience Agent: nothing external is chosen, or the framework could not run it."""
        from biomni_ui.agent import context_brief, external_agents as ext

        framework = ext.selected()
        if framework == ext.SELF or getattr(task, "origin", "") == "proactive":
            return False
        project = (self.store.conversation_project(task.conversation_id) if self.store else None) or "quick"
        mounts.activate(project)  # this project's skills and connectors, for the preface and for the bridge below
        name = ext.BY_ID[framework]["name"]
        work = workdir.conversation_dir(task.conversation_id)
        try:
            earlier = self.store.exchanges(task.conversation_id, exclude_task=task.id) if self.store else []
        except Exception:  # noqa: BLE001 - the brief is an extra
            earlier = []
        emit = self._emit_step(task)
        from biomni_ui.agent import external_context
        from biomni_ui.store import capabilities

        before = native_agent.snapshot(work)
        try:
            from biomni_ui.models import codex_llm

            model = codex_llm.resolve_model(None)
        except Exception:  # noqa: BLE001
            model = "gpt-6-luna"
        started = time.time()
        try:
            context = external_context.preface(task.prompt, getattr(self, "skill_store", None), task.extra or "", bridge=framework in ext.BRIDGED)  # skills, library hits, preferences
            result = ext.run(framework, ext.compose_prompt(task.prompt, context_brief.block(earlier), context), work, emit, lambda: task.cancel_requested,
                             conversation_id=task.conversation_id, model=model, project=project)
        except ext.ExternalError as e:
            if task.cancel_requested:
                task.emit({"type": "cancelled"})
                return True
            capabilities.record_call(task.id, f"framework:{framework}", {}, str(e), time.time() - started, failed=True)
            task.emit({"type": "notice", "text": f"{name} could not run this task ({str(e)[:300]}). The {ext.SELF_NAME} runs it instead."})
            return False
        capabilities.record_call(task.id, f"framework:{framework}", {}, "", result.get("seconds") or time.time() - started, failed=False)
        usage = result.get("usage") or {}
        task.emit({"type": "llm", "model": f"{name}" + (f" · {model}" if framework == "codex" else ""), "seconds": result.get("seconds", 0), "input_tokens": usage.get("input", 0),
                   "output_tokens": usage.get("output", 0), "cached_tokens": usage.get("cached", 0), "calls": result.get("steps", 0), "engine": framework})  # the line under the answer
        made = native_agent.changed_files(before, native_agent.snapshot(work))
        if made:
            emit({"type": "observation", "text": f"Files made by {name}: " + ", ".join(made), "files": made, "elapsed": 0})
        ext.remember_session(task.conversation_id, framework, result.get("session", ""))
        task.emit({"type": "answer", "text": result["answer"]})
        task.emit({"type": "done"})
        return True

    def _native_lane(self, agent, task: Task) -> bool:
        """The one agent loop: function calling with plain shell steps. False means the model cannot call tools (the task says so)."""
        from biomni_ui.models import chatgpt_api

        llm = getattr(agent, "llm", None)
        inner = getattr(llm, "_inner", llm)
        chat = None  # (base_url, api_key, extra body) when the model sits on a chat-completions endpoint instead of the ChatGPT backend
        failover = None  # T20: set for a chat-completions model; replaces an unavailable model with one of the same tier for this task
        if type(inner).__name__ == "ChatCodex" and chatgpt_api.is_logged_in():
            model = codex_llm.resolve_model(getattr(inner, "model", None))
            ceiling = getattr(inner, "reasoning_effort", "high")
        elif type(inner).__name__ == "ChatOpenAI" and os.environ.get("BIOMNI_UI_CHAT_LOOP", "1") != "0":
            key = getattr(inner, "openai_api_key", None)
            key = key.get_secret_value() if hasattr(key, "get_secret_value") else key
            base = getattr(inner, "openai_api_base", None)
            model = getattr(inner, "model_name", None) or getattr(inner, "model", None)
            if not (key and base and model):
                return False
            chat = (str(base), str(key), dict(getattr(inner, "extra_body", None) or {}))
            ceiling = str(chat[2].get("reasoning_effort") or (chat[2].get("reasoning") or {}).get("effort") or "")  # what is really sent (the level picked in the page), or nothing for a model with no such setting
        else:
            return False
        task.draft_as_answer = True
        mounts.activate((self.store.conversation_project(task.conversation_id) if self.store else None) or "quick")  # the skills and connectors this project has mounted
        has_files = bool(re.search(r"\.(csv|tsv|xlsx?|h5ad|fa|fasta|fastq|pdf|docx|vcf|bam)\b|上传|附件|我的(?:文件|数据)|upload|attachment|my (?:file|data)", task.prompt, re.I))
        level = effort.heuristic(task.prompt, has_files)
        from biomni_ui.agent import lane as lanes, plan_contract

        # The lane from the wording alone: a short explanation is answered directly (one call, no tools); a deep task plans before it works and is
        # checked against its plan before it ends; everything else takes the loop as before. BIOMNI_UI_LANES=0 switches the lanes off.
        lane = lanes.pick(task.prompt, has_files) if lanes.enabled() and getattr(task, "origin", "") != "proactive" else "standard"
        if getattr(task, "effort_override", None):  # a project default replaces the page's level for this task
            ceiling = task.effort_override
        eff = effort.floor(ceiling)  # the level picked in the page, never below the starting tier (medium); no call on the answer path reasons less
        style_file = Path("ui_data/native_style.txt")  # lets a comparison switch styles without a restart
        style = (style_file.read_text(encoding="utf-8").strip() if style_file.exists() else "") or os.environ.get("BIOMNI_UI_NATIVE_STYLE", "biomni")
        catalog = ""  # no catalog in the prompt: the agent searches the library with find_skills and loads a manual with use_skill
        _, load_skill = self._skill_catalog()
        find_skill = self._skill_finder() if os.environ.get("BIOMNI_UI_SKILLS", "1") == "1" else None
        routed_skill_catalog: list[dict[str, Any]] | None = None
        routed_skill_loader = None
        _skill_store = getattr(self, "skill_store", None)
        if _skill_store is not None and os.environ.get("BIOMNI_UI_SKILLS", "1") == "1":
            try:
                routed_skill_catalog = mounts.keep_active("skill", [i for i in _skill_store.list() if i.get("enabled")])
                routed_skill_loader = _skill_store.get
            except Exception:
                routed_skill_catalog = None
                routed_skill_loader = None
        work = workdir.conversation_dir(task.conversation_id)  # this conversation's own folder: shell, Python session, results, trace
        receipt_start = _receipt_count(work)  # receipts are per conversation; this task's QC summary covers only the ones after this point
        from biomni_ui.agent import context_brief  # this conversation's own history, kept by the system
        try:
            earlier = self.store.exchanges(task.conversation_id, exclude_task=task.id) if self.store else []
        except Exception:  # the brief is an extra: without it the task runs as before
            earlier = []
        brief = context_brief.block(earlier)
        followup = bool(earlier) and context_brief.is_followup(task.prompt)
        def settle(chosen: str) -> str:
            if followup and chosen == "direct" and earlier[-1].get("status") in ("error", "cancelled"):
                return "standard"  # "continue" after a task that did not finish needs the tools to finish it
            return chosen

        lane = settle(lane)
        if lanes.enabled() and getattr(task, "origin", "") != "proactive":
            # The classification service (Jev) judges the lane when it is set up; the rules above are the fallback for every failure (agent/jev_use.py).
            from biomni_ui.agent import jev_use

            chosen, source = jev_use.route(task.prompt, has_files, lane, previous=str(earlier[-1].get("prompt") or "") if followup else "")
            lane = settle(chosen)
        inherited = lanes.inherited_lane(task.prompt, [str(x.get("prompt") or "") for x in earlier], has_files) if lanes.enabled() and getattr(task, "origin", "") != "proactive" else None
        if inherited and lane != "deep":
            lane = inherited  # a message that only says to go on keeps the size of the work it continues
        if lane == "standard" and lanes.enabled() and getattr(task, "origin", "") != "proactive" and lanes.is_medium(task.prompt):
            lane = "medium"  # a few parts: a checklist first, and the task ends when the checklist is done
        # Every task has its tools. A short "what is it" question used to be answered from the model's memory in one call with none; it now takes the loop like any
        # other, and a question about facts is looked up before it is answered (lane.needs_lookup).
        about_app = lanes.enabled() and getattr(task, "origin", "") != "proactive" and lanes.about_this_app(task.prompt)  # answered from app_inventory
        # Unified Model-Autonomous Epistemic Routing: never mechanically strip tools via regex/length;
        # the model always keeps its lightweight routed toolset and decides autonomously whether to
        # answer in 1 pass (0 tools) or fire 1 parallel verification batch.
        direct = False
        if lane == "direct":
            lane = "standard"
        must_look = about_app  # only machine/app self-inventory forces a lookup nudge; biomedical lookups are decided semantically by the model
        from biomni_ui.core import environment  # the packages and R on this machine; what the user asked to keep
        from biomni_ui.store import notes as user_notes
        project_id = self.store.conversation_project(task.conversation_id) if self.store else None  # the notes that belong to this project
        if project_id == "quick":
            project_id = None

        def permit(tool: str, call_id: str) -> str:
            """Allow or refuse one database connector call: a standing grant, or the user's answer in the chat (see permissions.py).
            In the automatic mode nothing can be asked: browsing is allowed by device_agent.automatic_allowed (the browser switch is the
            consent), and everything else needs a standing grant."""
            from biomni_ui.store import connectors as _connectors
            from biomni_ui.tools import device_agent
            from biomni_ui.core import permissions

            if task.mode == "auto" and device_agent.automatic_allowed(tool):
                return "allow"
            if device_agent.released_in_chat(tool):  # the browser and computer steps run without a question, in chat and background tasks alike
                return "allow"
            if _is_readonly_public_db_tool(tool):
                return "allow"
            return permissions.decide(tool, _connectors.group_of(tool) or tool, task.conversation_id, project_id,
                                      interactive=task.mode != "auto", emit=self._emit_step(task), cancel=lambda: task.cancel_requested)

        def memory_allowed(pid: str | None) -> bool:
            """memory_search looks only in projects whose memory switch is on (the switch on the project page or in Settings)."""
            if not self.store:
                return True
            return bool(self.store.get_project_settings(pid or "quick").get("memory_on", True))

        roles = self._roles()  # Settings: sub-agent count and effort, the image model, memory switches
        # The sub-agents' model, when Settings chooses one different from the main model (see native_agent._delegate).
        delegate_model, delegate_call = None, None
        factory = getattr(self, "subagent_llm", None)
        try:
            sub_llm = factory() if factory else None
            target = _loop_target(sub_llm) if sub_llm is not None else None
        except Exception:  # a sub-agent model that cannot be built falls back to the main model, which is visible in Settings
            target = None
        if target is not None:
            delegate_model, endpoint = target
            delegate_call = _role_call(endpoint, chat)
        # The step model (Settings): a quicker model for the turn that follows a round of mechanical browser or Office steps. None: off.
        step_model, step_call = None, None
        step_factory = getattr(self, "step_llm", None)
        try:
            step_llm = step_factory() if step_factory else None
            step_target = _loop_target(step_llm) if step_llm is not None else None
        except Exception:  # a step model that cannot be built leaves the task on its main model
            step_target = None
        if step_target is not None:
            step_model, step_endpoint = step_target
            step_call = _role_call(step_endpoint, chat)
        step_effort = effort.floor(str(roles.get("step_effort") or effort.FLOOR))
        if step_model == model and step_call is None and step_effort == eff:
            step_model = None  # the same model at the same level: nothing to switch to
        memory_on = bool(self.store.get_project_settings(project_id or "quick").get("memory_on", True)) if self.store else True  # the project's memory switch
        # Stable text first, then what changes per task or per day: a provider that caches prompt prefixes can reuse the first part.
        from biomni_ui.agent import assist as _cont

        resumed = _cont.is_continue(task.prompt)  # "continue": the question says nothing of its own, so nothing is held back for want of its words
        offers_subagents = task.delegation != "off" and not direct and (task.delegation == "fast" or native_agent.wants_subagents(task.prompt, lane))
        core = ([native_agent.system_prompt(style, catalog, direct=True), today_line()] if direct  # one model call, no tools: no tool rules, no workspace
                else [native_agent.system_prompt(
                    style,
                    catalog,
                    subagents=offers_subagents,
                    question=None if resumed else task.prompt,
                    skill_catalog=None if resumed else routed_skill_catalog,
                    skill_loader=None if resumed else routed_skill_loader,
                ), environment.line(), _connected_apps_line(),
                      workspace_line(work, _conversation_uploads(task.conversation_id)), today_line()])
        sub_instructions = "\n\n".join(x for x in core if x)  # what a sub-agent is given: the stable core, not the memory, the brief or the profile below
        instructions = "\n\n".join(x for x in (*core, brief, self._recall_for(task, project_id, memory_on, roles)) if x)  # a task sees its own conversation only: the project's work log (other sessions) is not part of it
        from biomni_ui.agent import fast_path  # T12: a short fact question gets one sentence that sends it straight to the database
        if not direct and fast_path.enabled() and fast_path.is_simple(task.prompt):
            instructions += "\n\n" + fast_path.HINT
        if not direct:
            from biomni_ui.tools import mpb_sdk as _mpb_sdk

            instructions += (
                "\n\n## Fast Execution & Code Mode\n"
                + _mpb_sdk.SDK_BRIEF
                + "\nFor file search, globbing, reading, or editing, always prefer native `search_files`/`read_file`/`edit_file` (backed by Rust ripgrep) instead of spawning `bash`."
            )
        from biomni_ui.agent import hypothesis_debate as _debate
        if _debate.is_debate_prompt(task.prompt):
            instructions += "\n\n" + _debate.build_debate_instructions(task.prompt)
        if not direct:  # the track record of what the agent uses (store/capabilities.py): only when something it tends to use fails often here
            from biomni_ui.store import capabilities as _record

            _advice = _record.advice()
            if _advice:
                instructions += "\n\n" + _advice
        if not direct and "word_edit" in native_agent._device_names_on() and native_agent.INTENT_TOOLS["word_edit"].search(task.prompt):
            instructions += "\n\n" + native_agent.OFFICE_HINT  # working in the researcher's open Word, Excel or PowerPoint file
        if not direct:
            _on = native_agent._device_names_on()
            if any(n.startswith("browser_") for n in _on) and native_agent.BROWSER_WORDS.search(task.prompt):
                instructions += "\n\n" + native_agent.BROWSER_HINT  # how to work in the browser: read, act, check; hand-offs and the steps that are asked each time
            if any(n.startswith(("computer_", "ui_")) for n in _on) and native_agent.SCREEN_WORDS.search(task.prompt) and not native_agent.INTENT_TOOLS["word_edit"].search(task.prompt):
                instructions += "\n\n" + native_agent.COMPUTER_HINT
        from biomni_ui.agent import relevant  # the Biomni functions and skills this question calls for, as the official A1 lists its functions per task
        if relevant.enabled() and not direct:
            try:
                from biomni_ui.tools import biomni_tools

                skill_items = mounts.keep_active("skill", self.skill_store.list()) if getattr(self, "skill_store", None) else []
                from biomni_ui.agent import jev_use

                related = relevant.block(task.prompt, biomni_tools.catalog(), skill_items, picker=jev_use.select if jev_use.selecting() and not direct else None)
                if related:
                    instructions += "\n\n" + related
                if native_agent._libraries_on():  # a regulatory question is sent to the user's regulations library first
                    from biomni_ui.store import libraries as _file_libraries

                    reg = relevant.regulation_hint(task.prompt, [x for x in _file_libraries.libraries() if x.get("category") == "regulations"])
                    if reg:
                        instructions += "\n\n" + reg
            except Exception:  # a missing list is not a reason to stop the task
                pass
        # Sub-agents as the composer chose them: the task's own count, else the Settings cap. Off: none. Auto: the model decides, at any stage.
        n_sub = task.delegate_count or int(roles.get("subagent_max") or 3)
        if task.delegation != "off" and n_sub > 1 and not direct and offers_subagents:  # rules for the long jobs only: see native_agent.delegation_rules
            instructions += native_agent.delegation_rules(task.delegation, n_sub)
        if not task.allow_ask:
            instructions += "\n\nThis task cannot ask questions midway: where unsure, continue with the most plausible reading and state your assumption in the answer."
        if chat is None and os.environ.get("BIOMNI_UI_FUNC_SEARCH", "1") == "0":  # the old ChatGPT-only search: the model never sees our page numbers, so it cites full addresses
            instructions += "\n\nWhen citing a web page, write the full URL in the form [caption](full URL). Do not write [@N]: you cannot see those numbers."
        instructions += ("\n\nFiles you save in the workspace reach the researcher as attachments on their own. Never write a download link, a "
                         "sandbox path such as mnt/data/..., or a local file path as a link: name the file in plain text.")
        if direct:
            instructions += "\n\n" + lanes.DIRECT_HINT
        elif lane in lanes.HINTS and lanes.enabled():
            instructions += "\n\n" + lanes.hint(lane)
        if about_app:
            instructions += "\n\n" + lanes.APP_HINT
        if followup:
            instructions += "\n\n" + context_brief.FOLLOWUP_HINT
        instructions += "\n\n" + answer_language(task.prompt)  # last, so the answer language follows the question
        question = f"{task.prompt}\n\n{task.extra}".strip() if task.extra else task.prompt
        emit = self._emit_step(task)
        self._keep_recipe(task, work, model=model, eff=eff, ceiling=ceiling, chat=chat, roles=roles, instructions=instructions, style=style)  # P0-3

        looked: list[bool] = []

        def nudge(answer: str, steps: int):
            if about_app and steps == 0 and not looked:  # only machine/app inventory requires an explicit check
                looked.append(True)
                return lanes.APP_NUDGE, "The answer came from memory; the agent has been asked to check app inventory first."
            why = premature(answer, steps, None)
            if not why:
                return None
            return nudge_text(None, why), f"The agent {why}; it has been asked to continue."

        llm_calls.drain()
        extra_kw: dict[str, Any] = {}
        if chat is None and os.environ.get("BIOMNI_UI_FUNC_SEARCH", "1") != "0":  # our own search functions: queries and urls arrays run side by side
            extra_kw = {"tools_fn": lambda: native_agent.chat_tools_list(question)}
        if chat:
            base_url, api_key, extra_body = chat
            def light(extra: dict) -> dict:
                """The request body for the sufficiency judge: the same model at the starting tier (medium), never none. The judge decides
                whether the answer starts, so it is not allowed to think less than the answer does."""
                out = dict(extra)
                if "reasoning" in extra:
                    out["reasoning"] = {**(extra.get("reasoning") or {}), "effort": effort.FLOOR}
                if "reasoning_effort" in extra:
                    out["reasoning_effort"] = effort.FLOOR
                return out

            candidates = self.failover_candidates(model) if getattr(self, "failover_candidates", None) else []
            failover = ModelFailover(model, candidates, lambda text: task.emit({"type": "notice", "text": text}))

            def call_chat(m, e, instr, its, tools, on_text=None):
                body = light(extra_body) if e == "judge" else extra_body
                return failover.call(lambda mm, cb: turn.call_turn(base_url, api_key, mm, instr, its, tools, cb, body), on_text)

            extra_kw = {"call": call_chat,
                        "tools_fn": lambda: native_agent.chat_tools_list(question)}
        if chat is None and os.environ.get("BIOMNI_UI_GPT_FAILOVER", "1") != "0":  # T20 on the ChatGPT account: an unavailable or out-of-quota model is replaced by another the membership offers
            try:
                gpt_candidates = [m for m in codex_llm.allowed_models() if m != model]
            except Exception:  # the list cannot be read: no replacement, the error shows as before
                gpt_candidates = []
            failover = ModelFailover(model, gpt_candidates, lambda text: task.emit({"type": "notice", "text": text}))
            extra_kw["call"] = with_failover(failover, native_agent.call_model)
        from biomni_ui.agent import assist as _assist

        if not direct and not _assist.is_continue(task.prompt):  # the tools only some questions need (memory, papers, the profile) are offered when the question says so
            gate_base = extra_kw.get("tools_fn") or native_agent.active_tools
            extra_kw["tools_fn"] = lambda: native_agent.gate_tools(gate_base(), task.prompt)
        if lane == "standard" and lanes.enabled() and not _assist.is_continue(task.prompt):  # a simple task has no plan: the checklist tool is for medium and complex tasks
            plain_base = extra_kw.get("tools_fn") or native_agent.active_tools
            extra_kw["tools_fn"] = lambda: [t for t in plain_base() if t.get("name") != "todo"]
        if task.tools_off:  # optional tools this task's profile or project has switched off: they are not offered to the model
            off = set(task.tools_off)
            base_tools = extra_kw.get("tools_fn") or native_agent.active_tools
            extra_kw["tools_fn"] = lambda: [t for t in base_tools() if t.get("name") not in off and not (t.get("type") == "web_search" and "web_search" in off)]
        if direct:  # a direct answer has no tools: it is one model call
            extra_kw["tools_fn"] = lambda: []

        t_task = time.time()
        budget = None if lane in lanes.PLAN_TIERS and plan_contract.enabled() else lanes.task_seconds(lane) if lanes.enabled() else None  # a plan-driven task has no clock

        def time_left() -> float | None:
            """The task's time budget is for the whole task, not for each pass: a send-back (plan check, delivery check, result check) gets what is
            left, and at least a minute and a half to do its one piece of work."""
            if not budget:
                return None
            return max(budget - (time.time() - t_task), 90.0)

        def run_round(q: str, hist: list) -> tuple:
            """One pass of the native loop on a question, with this task's settings (the result check may run it again)."""
            extra_kw["tools_fn"] = (lambda: []) if direct else extra_kw.get("tools_fn")
            if extra_kw.get("tools_fn") is None:
                extra_kw.pop("tools_fn", None)
            return native_agent.run(
            session=task.conversation_id, model=model, effort=eff, question=q, history=hist, instructions=instructions, emit=emit, find_skill=find_skill,
            checkpoint=lambda items, _cid=task.conversation_id: self._checkpoint(_cid, items),
            steers=task.take_steers, steer_pending=task.has_steers,
            cancel=lambda: task.cancel_requested, cwd=work, load_skill=load_skill, on_text=task.emit_draft, nudge=nudge, escalate_to=eff, allow_ask=task.allow_ask,
            mid_effort="medium" if eff in ("high", "xhigh") else None, project_id=project_id, permit=permit, delegate_model=delegate_model, delegate_call=delegate_call, sub_instructions=sub_instructions, memory_scope=memory_allowed, memory_earlier_tasks=False, **extra_kw,  # turn 1 & final synthesis keep full effort; intermediate mechanical tool-following steps drop to medium to avoid stalls
            delegate_effort=roles.get("subagent_effort") or "medium", max_parallel=n_sub, allow_subagents=offers_subagents, delegation_mode=task.delegation,
            require_plan=os.environ.get("BIOMNI_UI_STRICT_PLAN", "0") == "1" and lane in lanes.PLAN_TIERS and plan_contract.enabled() and lanes.pacing(),
            finish_by_plan=os.environ.get("BIOMNI_UI_STRICT_PLAN", "0") == "1" and lane in lanes.PLAN_TIERS and plan_contract.enabled(),
            detailed_plan=lane == "deep" and plan_contract.enabled() and lanes.pacing(),
            soft_rounds=lanes.SOFT_ROUNDS if lane == "standard" and lanes.enabled() and lanes.pacing() else None,
            deadline_soft=time_left(), wide=chat is None,  # the ChatGPT membership's models take large requests (native_agent.view_budget)
            image_call=self._image_call(),
            granted=lambda tool, _cid=task.conversation_id: _standing_grant(tool, _cid, project_id),
            step_model=step_model, step_effort=step_effort, step_call=step_call, app_question=about_app, offer_delivery=not direct, show_thinking=True,
            )

        try:
            history = self._native_history(task.conversation_id)
            if getattr(task, "moved", False) and any(i.get("name") in ("python", "r") for i in history):
                question = f"{question}\n\n{MOVED_NOTE}"
            answer, items, steps = run_round(question, history)
        except chat_api.ToolsUnsupported as e:
            task.draft_as_answer = False
            task.emit({"type": "notice", "text": f"This model's API does not support function calls ({str(e)[:160]})."})
            return False
        if not task.cancel_requested and not direct and roles.get("result_check") and getattr(self, "result_llm_factory", None):
            answer, items, steps = self._result_check(task, run_round, answer, items, steps, roles)
        plan_report = None
        if not task.cancel_requested and not direct and plan_contract.enabled():  # non-blocking check by default (BIOMNI_UI_PLAN_RESEND=1 enables resend)
            answer, items, steps, plan_report = self._plan_check(
                task, run_round, answer, items, steps, lane, extra_kw.get("call") or native_agent.call_model,
                model, effort.FLOOR if chat is None else "judge", work,
                allow_resend=os.environ.get("BIOMNI_UI_PLAN_RESEND", "0") == "1",
            )
        dossier_gaps: list[str] = []
        if not task.cancel_requested and not direct:  # company dossiers: non-blocking notice by default (BIOMNI_UI_STRICT_RESEND=1 to re-run)
            from biomni_ui.agent import dossier_check

            if dossier_check.uses_dossier(task.events):
                gaps = dossier_check.missing(answer)
                if gaps:
                    dossier_gaps = gaps
                    task.emit({"type": "notice", "text": "Dossier check: the answer is missing " + ", ".join(gaps) + "."})
                    if os.environ.get("BIOMNI_UI_STRICT_RESEND", "0") == "1":
                        answer, items, more = run_round(dossier_check.request_text(gaps), items)
                        steps += more
        if not task.cancel_requested and not direct:  # M0-2: a deliverable that is empty is sent back once
            from biomni_ui.store import delivery

            bad = self._delivery_problems(task, answer)
            if bad:
                task.emit({"type": "notice", "kind": "delivery", "problems": bad,
                           "text": "Delivery check: " + "; ".join(f"{p['file']} - {p['problem']}" for p in bad) + ". Sending the task back once to finish the file."})
                answer, items, more = run_round(delivery.request_text(bad), items)
                steps += more
        verify_report = None
        if not task.cancel_requested and not direct:  # P2-4: non-blocking check by default; BIOMNI_UI_VERIFY=1 enables 1-round resend
            from biomni_ui.agent import verify

            if verify.enabled():
                try:
                    verify_report = verify.review(answer, task.events)
                except Exception as e:  # the review is an extra: if it cannot run, the answer is not held back
                    print(f"verification skipped: {type(e).__name__}: {e}")
                if verify_report and verify_report["problems"]:
                    resend_verify = os.environ.get("BIOMNI_UI_VERIFY") == "1"
                    suffix = " Sending the task back once to correct it." if resend_verify else ""
                    task.emit({"type": "notice", "kind": "verification", "problems": verify_report["problems"], "checked": verify_report.get("checked", {}),
                               "text": "Verification: " + " ".join(verify_report["problems"][:3]) + suffix})
                    if resend_verify:
                        answer, items, more = run_round(verify.request_text(verify_report), items)
                        steps += more
                        try:
                            verify_report = verify.review(answer, task.events)  # what is still wrong after the correction is said in the answer
                        except Exception:
                            verify_report = None
        if task.cancel_requested:
            task.emit({"type": "cancelled"})
            return True
        self._native.put(task.conversation_id, items)
        native_agent.clear_resume(task.conversation_id)  # the task finished: nothing is left to continue
        if not answer:
            answer = "No answer was received. Please try again or rephrase the question."
        seen = "\n".join([question, audit.evidence_from_events(task.events), native_agent.evidence_text(items)])  # what the model was shown; not its own queries, code or timestamps
        _write_task_qc(work, receipt_start, answer, seen)  # saved for review only; the answer text below is unchanged
        # The answer is shown as written. No verification notes are added after it: the audit functions in audit.py are kept for evaluation only.
        note = ""
        if steps == 0 and len(answer) > 60 and audit.has_identifiers(answer) and not audit.looks_like_calculation(task.prompt):
            note += audit.NO_TOOLS_NOTE  # identifiers or addresses with no search behind them; a plain explanation or calculation needs no warning
        if failover is not None:
            note += failover.note()  # T20: say which model answered the rest, when one was replaced
        final_delivery = self._delivery_problems(task, answer)
        for p in final_delivery:  # M0-3: a file still empty after the send-back is said so in the answer, never shown as finished
            note += f"\n\nTo finish: {p['file']} - {p['problem']}"
        if verify_report:  # P2-4: a problem still there after the send-back is said so, never passed as checked
            from biomni_ui.agent import verify as _verify

            note += _verify.final_note(verify_report)
        self._finish_recipe(task, work, answer, steps, receipt_start, verify_report, failover)  # P0-3
        checks: dict[str, Any] = {}  # the same problems as structured data, so the page can show them as a list (the note stays in the text for other readers)
        if final_delivery:
            checks["delivery"] = final_delivery
        if dossier_gaps:
            checks["dossier"] = dossier_gaps
        if verify_report and verify_report.get("problems"):
            checks["verification"] = verify_report["problems"]
        if plan_report:  # what is still open against the plan after the send-back is said in the answer, never passed as done
            note += plan_contract.final_note(plan_report, plan_contract.is_zh(task.prompt))
            if plan_contract.unmet(plan_report):
                checks["plan"] = plan_contract.unmet(plan_report)
        try:  # the files the answer names are the result: handed over here, with no extra model round and no answer taken back (agent/auto_deliver.py)
            self._auto_deliver(task, answer)
        except Exception as e:  # an extra: without it the panel falls back to its own rules
            print(f"auto hand-over skipped: {type(e).__name__}: {e}")
        task.emit({"type": "answer", "text": answer + note, **({"checks": checks} if checks else {}), **({"quick": True} if direct else {})})
        task.emit({"type": "done"})
        if memory_on:  # the project's work log: what this task did, for later tasks in the project (no model call)
            try:
                worklog.record(project_id, task.conversation_id, task.id, task.prompt, answer)
            except OSError as e:
                print(f"work log not saved: {type(e).__name__}: {e}")
        if memory_on and roles.get("memory_auto", True):
            self._learn_later(task.prompt, answer, project_id, llm, task.id)
        return True

    def _auto_deliver(self, task: Task, answer: str) -> None:
        """When the task never handed files over itself (deliver_files), hand over the files its final answer names, once, before the answer is shown."""
        from biomni_ui.agent import auto_deliver

        if any(e.get("type") == "deliver" for e in task.events):
            return
        made = [{"name": a.get("name"), "path": a.get("path")} for e in task.events if e.get("type") == "observation" for a in (e.get("artifacts") or [])]
        picked = auto_deliver.pick_results(answer, made)
        if picked:
            self._emit_step(task)({"type": "deliver", "files": picked, "auto": True})

    def _plan_check(self, task: Task, run_round, answer: str, items: list, steps: int, lane: str, call, model: str, judge_effort: str, work: Path, allow_resend: bool = True) -> tuple:
        """The answer held against the plan the agent made (plan_contract.py): one short model call compares each planned step with the answer and the
        files. A step that is not met sends the task back once; what is still open afterwards is returned for the answer to say. The review is written
        into plan.md. Returns (answer, items, steps, report or None). A check that cannot run never holds the answer back."""
        from biomni_ui.agent import plan_contract

        plan = plan_contract.last_plan(task.events)
        if not plan_contract.needs_review(lane, plan):
            return answer, items, steps, None
        zh = plan_contract.is_zh(task.prompt)

        def review(current: str) -> dict[str, Any] | None:
            files = sorted({str(a.get("name")) for e in task.events if e.get("type") == "observation" for a in (e.get("artifacts") or []) if a.get("name")})
            ask = [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": plan_contract.review_prompt(task.prompt, plan, current, files, plan_contract.work_record(task.events))}]}]
            try:
                out, _ = call(model, judge_effort, plan_contract.REVIEW_SYSTEM, ask, [], None)
            except Exception as e:  # the check is an extra
                print(f"plan check skipped: {type(e).__name__}: {e}")
                return None
            return plan_contract.parse_review("".join(native_agent.message_text(i) for i in out if i.get("type") == "message"), plan)

        report = review(answer)
        if report is None:
            return answer, items, steps, None
        task.emit({"type": "notice", "kind": "plan_check", "text": plan_contract.summary_text(report, zh), "plan_check": {"met": plan_contract.counts(report)[0], "total": plan_contract.counts(report)[1], "open": plan_contract.unmet(report)}})
        open_items = plan_contract.must_resend(report)  # only a step not done at all sends the task back; a partly done one is said under the answer
        # A simple task's plan is checked once and sent back once. A medium or complex task is finished by its plan: it is sent back again for as long as each
        # round closes at least one more step (a round that closes none ends it, and what is still open is said in the answer), up to REVIEW_ROUNDS.
        rounds = (plan_contract.REVIEW_ROUNDS if lane in ("medium", "deep") else 1) if allow_resend else 0
        met_before = plan_contract.counts(report)[0]
        for n in range(rounds):
            if not open_items or task.cancel_requested:
                break
            answer, items, more = run_round(plan_contract.request_text(open_items, zh), items)
            steps += more
            plan = plan_contract.last_plan(task.events) or plan
            again = review(answer) if not task.cancel_requested else None
            if again is None:
                break
            report = again
            task.emit({"type": "notice", "kind": "plan_check", "text": plan_contract.summary_text(report, zh), "plan_check": {"met": plan_contract.counts(report)[0], "total": plan_contract.counts(report)[1], "open": plan_contract.unmet(report)}})
            open_items = plan_contract.must_resend(report)
            met_now = plan_contract.counts(report)[0]
            if met_now <= met_before:
                break  # no step closed in that round: more rounds of the same would not help
            met_before = met_now
        plan_contract.write(work, task.prompt, plan, report)
        return answer, items, steps, report

    def _roles(self) -> dict[str, Any]:
        """The Settings the loop reads (sub-agent count and effort, image model, memory switches). Missing values read as their defaults."""
        fn = getattr(self, "role_settings", None)
        try:
            return dict(fn()) if fn else {}
        except Exception:  # Settings that cannot be read fall back to the defaults, not to a failed task
            return {}

    def _image_call(self):
        """(path, question) -> the image model's answer, when Settings sets an image model; None otherwise. Paths are limited to the
        workspace and uploads, like every other file the agent opens."""
        fn = getattr(self, "image_target", None)
        try:
            target = fn() if fn else None
        except Exception:
            target = None
        if not target:
            # No image model in Settings: the account model looks at pictures when the ChatGPT login is there (T8 fallback).
            from biomni_ui.models import chatgpt_api, codex_llm, vision_chatgpt

            if not chatgpt_api.is_logged_in():
                return None
            model = codex_llm.resolve_model(None)

            def account_call(path: str, question: str) -> str:
                real = files.resolve(path, self.roots)
                if not real:
                    return "That file is not in the workspace or uploads, so it cannot be opened."
                try:
                    return vision_chatgpt.describe(Path(real), question, model)
                except RuntimeError as e:
                    return f"The picture could not be checked: {e}"

            return account_call
        from biomni_ui.models import vision

        base, key, name = target

        def call(path: str, question: str) -> str:
            real = files.resolve(path, self.roots)
            if not real:
                return "That file is not in the workspace or uploads, so it cannot be opened."
            return vision.describe(base, key, name, Path(real), question)

        return call

    def _keep_recipe(self, task: Task, work: Path, *, model: str, eff: str, ceiling: str, chat: Any, roles: dict[str, Any], instructions: str, style: str) -> None:
        """P0-3: write the task's recipe (settings and environment) once, as it starts. Never stops a task."""
        try:
            from biomni_ui.store import recipes

            if chat:
                provider = {"kind": "chat endpoint", "host": turn.host_of(chat[0]), "protocol": turn.protocol_for(chat[0])}
            else:
                provider = {"kind": "ChatGPT account", "host": "chatgpt.com", "protocol": "responses (account backend)"}
            recipes.write(work, recipes.build(task, model=str(model), effort=str(eff), ceiling=str(ceiling), provider=provider, roles=roles,
                                              instructions=instructions, style=style))
        except Exception as e:  # a recipe that cannot be kept must not stop the task
            print(f"recipe not kept: {type(e).__name__}: {e}")

    def _finish_recipe(self, task: Task, work: Path, answer: str, steps: int, receipt_start: int, verify_report: Any, failover: Any) -> None:
        """P0-3: what is known when the task ends, kept beside its recipe. Never stops a task."""
        try:
            from biomni_ui.store import recipes

            made = list(dict.fromkeys(f for ev in task.events if ev.get("type") == "observation" for f in (ev.get("files") or [])))
            recipes.finish(work, task.id, {
                "steps": steps, "answer": recipes.fingerprint(answer), "receipts": max(_receipt_count(work) - receipt_start, 0), "files": made[:100],
                "verification_problems": list((verify_report or {}).get("problems") or []),
                "model_switches": [list(s) for s in getattr(failover, "switches", [])] if failover is not None else [],
            })
        except Exception as e:
            print(f"recipe end not kept: {type(e).__name__}: {e}")

    def _delivery_problems(self, task: Task, answer: str | None = None) -> list[dict[str, object]]:
        """Files this task made that are empty or unreadable (for example a Word report with headings and no text). With the answer, also
        the Word files that are much shorter than the answer says (P0-1). When the task said which files it hands over (its last
        hand-over), only those are checked: a draft it left behind is working material, not an unfinished result. The check is an extra:
        if it fails, the answer is not blocked, and no problems are reported."""
        from biomni_ui.store import delivery

        handed = next((ev for ev in reversed(task.events) if ev.get("type") == "deliver"), None)
        names: list[str] = []
        for ev in [handed] if handed is not None else [ev for ev in task.events if ev.get("type") == "observation"]:
            names.extend(ev.get("files") or [])
        try:
            real = [p for p in (files.resolve(n, self.roots) for n in dict.fromkeys(names)) if p]
            # An error page saved under a file's name is debris, not a deliverable to finish. Whether it is deleted is the user's choice
            # (Settings → Memory → Files from tasks); either way it does not send the task back to "make the file".
            failed = [Path(r) for r in real if delivery.is_failed_download(Path(r))]
            if failed:
                if delivery.remove_failed_downloads_chosen():
                    delivery.discard_failed_downloads(failed)
                    task.emit({"type": "notice", "text": "Removed failed downloads (they held an error message, not the file): " + ", ".join(g.name for g in failed)})
                else:
                    task.emit({"type": "notice", "text": "Kept " + ", ".join(g.name for g in failed) + ": the download saved an error message, not the file. "
                               "Delete it in Files, or turn on \"Remove failed downloads\" in Settings → Memory."})
                real = [r for r in real if Path(r) not in failed]
            found = delivery.check_all(real)
            if answer:
                seen = {str(p["file"]) for p in found}
                found += [p for p in delivery.claim_problems(answer, [Path(r) for r in real]) if str(p["file"]) not in seen]  # one problem per file: the emptier one is said first
            return found
        except Exception as e:
            print(f"delivery check skipped: {type(e).__name__}: {e}")
            return []

    MAX_CHECK_ROUNDS = 2  # the result check sends the task back at most this many times

    def _result_check(self, task: Task, run_round: Any, answer: str, items: list, steps: int, roles: dict[str, Any]) -> tuple:
        """Check the answer against the task with the reviewer model (Settings). When a requirement is not met, the agent does the missing
        work and answers again, up to MAX_CHECK_ROUNDS times; the last answer is shown, with the last verdict. A failed check keeps the
        answer as it is: the check never stops an answer on its own failure."""
        from biomni_ui.agent import assist

        try:
            llm = self.result_llm_factory()
        except Exception as e:
            task.emit({"type": "notice", "text": f"Result check skipped: {type(e).__name__}: {str(e)[:120]}"})
            return answer, items, steps
        for round_no in range(1, self.MAX_CHECK_ROUNDS + 2):
            try:
                verdict = assist.check_result(llm, task.prompt, answer, task.events)
            except Exception as e:
                task.emit({"type": "notice", "text": f"Result check skipped: {type(e).__name__}: {str(e)[:120]}"})
                return answer, items, steps
            task.emit({"type": "review", "text": self._check_text(verdict, round_no)})
            if verdict["meets"] or not verdict["readable"] or round_no > self.MAX_CHECK_ROUNDS or task.cancel_requested:
                return answer, items, steps
            fix = ("A reviewer checked your answer against the task. These requirements are not met yet:\n- " + "\n- ".join(verdict["unmet"])
                   + "\nWhat to do: " + (verdict["fix"] or "do the missing work") + "\nDo that work with your tools now, then give the complete answer again. Keep what was right.")
            answer, items, more = run_round(fix, items)
            steps += more
        return answer, items, steps

    @staticmethod
    def _check_text(verdict: dict[str, Any], round_no: int) -> str:
        head = f"**Result check (round {round_no}):** " + ("the answer meets the task." if verdict["meets"] else "the answer does not yet meet the task.")
        if not verdict["readable"]:
            return f"**Result check (round {round_no}):** the reviewer's reply could not be read, so the answer is shown as it is."
        lines = [head]
        if verdict["unmet"]:
            lines += ["", "Not met yet:"] + [f"- {u}" for u in verdict["unmet"]]
        if verdict["fix"] and not verdict["meets"]:
            lines += ["", f"Next: {verdict['fix']}"]
        return "\n".join(lines)

    def _recall_for(self, task: Task, project_id: str | None, memory_on: bool, roles: dict[str, Any]) -> str:
        """The approved notes this task is given, and a record of which ones (so a later rating can judge them)."""
        from biomni_ui.store import notes as user_notes

        chosen = user_notes.pick(task.prompt, project_id, enabled=memory_on, budget=roles.get("memory_recall_chars"))
        profile = user_notes.profile_items(project_id, enabled=memory_on, budget=roles.get("memory_profile_chars"))
        try:
            user_notes.record_use(task.id, [i["id"] for i in profile + chosen])
        except Exception as e:  # the record is for learning; a failure to write it must not stop the task
            print(f"note usage not recorded: {type(e).__name__}: {e}")
        from biomni_ui.agent import learning

        failures = ""  # other sessions' failed tasks are not shown to a task: each conversation keeps to its own context
        from biomni_ui.core import profile as user_profile  # the CV the user kept (profile page), if any
        from biomni_ui.store import world_model as project_wm

        wm_block = project_wm.render_prompt_brief(project_id) if (memory_on and project_id) else ""

        kb_block = ""
        if memory_on and task.prompt and project_id:  # only items the user linked to THIS project; the whole library and other projects are never injected
            try:
                from biomni_ui.store import hybrid_memory

                kb_hits = hybrid_memory.project_kb_hits(task.prompt, project_id, limit=3)
                if kb_hits:
                    lines = ["## Items linked to this project that match the question (use library_read with the id if you need full text; ignore them if they do not help)"]
                    used = len(lines[0])
                    for h in kb_hits:
                        snippet = " ".join(str(h.get("snippet") or "").split())[:180]
                        entry = f"- [{h.get('id')}] {h.get('title')}" + (f": {snippet}" if snippet else "")
                        if used + 1 + len(entry) > 1200:
                            break
                        lines.append(entry)
                        used += 1 + len(entry)
                    if len(lines) > 1:
                        kb_block = "\n".join(lines)
            except Exception:
                kb_block = ""

        return "\n\n".join(x for x in (user_notes.profile_block(profile), user_profile.cv_block(task.prompt), wm_block, user_notes.format_block(chosen), kb_block, failures) if x)

    def _learn_later(self, question: str, answer: str, project_id: str | None, llm: Any, task_id: str | None = None) -> None:
        """Suggest lasting facts from a finished answer for the user's memory, in the background. Suggestions wait for approval in
        Settings, so nothing here changes what a task uses; any failure is logged and the answer already shown is not affected."""
        if llm is None:
            return

        def run() -> None:
            try:
                from biomni_ui.agent import assist
                from biomni_ui.store import notes as user_notes

                user_notes.learn(question, answer, project_id, lambda system, user: assist._ask(llm, system, user), task_id=task_id)
            except Exception as e:  # memory is an extra; a failed suggestion is not an error for the user
                print(f"memory suggestions skipped: {type(e).__name__}: {e}")

        threading.Thread(target=run, name="memory-suggest", daemon=True).start()

    def _drive(self, agent, task: Task) -> None:
        """Run one task with the native loop, the only agent path. A model that cannot call tools cannot run it: the task says so."""
        agent.critic_count = 0
        agent.user_task = task.agent_prompt
        llm_calls.set_draft_sink(task.emit_draft)
        from biomni_ui.papers import papers as _papers  # save_paper / list_papers link to the conversation and project this task runs in
        _papers.set_context(task.conversation_id, (self.store.conversation_project(task.conversation_id) or "") if self.store else "")
        from biomni_ui.store import notes  # a message that is only a remember command is kept for later tasks and answered without a model call
        remembered = notes.parse(task.prompt)
        if remembered:
            notes.add(remembered)
            task.emit({"type": "answer", "text": f"Remembered: {remembered}\n\nLater tasks will take it into account; you can view or delete it in Settings."})
            task.emit({"type": "done"})
            return
        if self._external_lane(task):
            return
        if self._native_lane(agent, task):
            return
        task.emit({"type": "error", "message": "This model does not support the function calls the agent needs, so it cannot run tasks. Pick a model that supports function calls under \"Models and connections\" (for example ChatGPT membership, or a model on an OpenAI-compatible API)."})
