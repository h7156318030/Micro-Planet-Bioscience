"""A short fact question (one entity, one database answer) gets a hint to go straight to the database and answer (T12).

This changes no tool and no flow: it adds one sentence to the instructions of such a task, and only when the question is
short, names no document-type work, and matches one or two of the direct database tools. Anything unclear takes the
full path. Switch off with BIOMNI_UI_FAST_PATH=0.
"""

from __future__ import annotations

import os
import re

MAX_CHARS = 60
# Words of work that are never a fact lookup: documents, slides, figures, analysis, companies and literature.
_WORK = re.compile(
    r"报告|汇报|幻灯|PPT|ppt|文档|文件|表格|图表|作图|画图|分析|比较|对比|综述|设计|计划|调研|论文|文献|公司|临床|管线|"
    r"report|slides|deck|figure|plot|analy[sz]|compare|review|design|paper|literature|company|trial|pipeline",
    re.IGNORECASE,
)
HINT = (
    "This is a short fact question: call the matching database function directly, in one round, and answer from its result "
    "with the source named. Only search further if that result does not answer the question."
)


def enabled() -> bool:
    return os.environ.get("BIOMNI_UI_FAST_PATH", "1") != "0"


def is_simple(question: str) -> bool:
    """True for a short question that names one or two direct database tools and asks for no document, figure or analysis."""
    from biomni_ui.agent import native_agent

    q = (question or "").strip()
    if not q or len(q) > MAX_CHARS or _WORK.search(q):
        return False
    return len(native_agent.direct_specs(q)) in (1, 2)
