"""P0-4: does the answer say which statistical methods were really used, and where they differ from the standard ones?

The v4 comparison found two silent differences: one platform fitted a model it had written itself when the standard package was not
installed, and ours dropped 83 genes before testing. Neither was in the answer. A reader sees a p-value and takes it for the standard
method on the whole data. This reads what the task did and what it wrote, and lists what the answer leaves out:

- substitution  a statistical package was missing (ModuleNotFoundError, "there is no package called") and the work went on with another way;
- custom        a statistical routine written in the task's own code (a function named like irls, glm, wald, negbin, cox ...) instead of a package;
- exclusion     rows, genes or samples dropped before the test, with the count the run printed ("removed 83 genes");
- methods       the tests and models the code ran; the answer has to name them (power analysis aside).

The answer is judged by plain word matches, so it can miss a disclosure written in an unusual way (a false alarm costs one correction
round) and cannot tell whether the disclosure is right. It reads the task's code and printed output, never the data. Nothing is added
to the answer by this module: it returns problems, and verify.py sends them back once.
"""

from __future__ import annotations

import re
from typing import Any

# (label, regex on the code, words that name it in an answer)
METHODS: list[tuple[str, str, tuple[str, ...]]] = [
    ("DESeq2 or similar count-model differential expression", r"pydeseq2|DESeq2|DESeqDataSet|edgeR|\blimma\b|voom", ("deseq", "edger", "limma", "voom", "negative binomial", "负二项")),
    ("generalised linear model", r"sm\.GLM|smf\.glm|\bGLM\(|\bglm\(|families\.(?:Poisson|Binomial|NegativeBinomial|Gaussian)", ("glm", "generalized linear", "generalised linear", "广义线性", "poisson", "binomial", "logistic")),
    ("linear regression", r"smf\.ols|sm\.OLS|LinearRegression|\blm\(|linregress", ("regression", "ols", "linear model", "回归")),
    ("logistic regression", r"LogisticRegression|sm\.Logit|smf\.logit|family\s*=\s*binomial", ("logistic", "逻辑回归", "logit")),
    ("Cox proportional hazards", r"CoxPHFitter|coxph\(|PHReg|CoxTimeVaryingFitter", ("cox", "proportional hazard", "比例风险")),
    ("Kaplan-Meier estimate", r"KaplanMeierFitter|survfit\(|kaplan", ("kaplan", "km curve", "survival curve", "生存曲线")),
    ("log-rank test", r"logrank_test|multivariate_logrank|survdiff\(|logrank", ("log-rank", "logrank", "对数秩")),
    ("t-test", r"ttest_ind|ttest_rel|ttest_1samp|\bt\.test\(", ("t-test", "t test", "ttest", "student", "welch", "t检验", "t 检验")),
    ("Mann-Whitney or Wilcoxon test", r"mannwhitneyu|wilcoxon|wilcox\.test|ranksums|kruskal", ("mann-whitney", "mann whitney", "wilcoxon", "kruskal", "rank-sum", "秩和", "非参数")),
    ("chi-square or Fisher test", r"chi2_contingency|chisq\.test|fisher_exact|fisher\.test", ("chi-square", "chi square", "chi2", "fisher", "卡方", "精确检验")),
    ("ANOVA", r"f_oneway|anova_lm|\bANOVA\b|\baov\(|AnovaRM", ("anova", "方差分析")),
    ("correlation", r"pearsonr|spearmanr|kendalltau|cor\.test|\.corr\(", ("correlation", "pearson", "spearman", "相关")),
    ("permutation or bootstrap", r"permutation_test|bootstrap|resample\(", ("permutation", "bootstrap", "置换", "自助")),
    ("multiple-testing correction", r"multipletests|p\.adjust|fdrcorrection|benjamini|\bBH\b|bonferroni|false discovery", ("fdr", "benjamini", "bonferroni", "multiple testing", "multiple-testing", "adjusted p", "q-value", "q value", "多重检验", "校正")),
    ("power analysis", r"TTestIndPower|NormalIndPower|FTestAnovaPower|power\.t\.test|power\.anova|solve_power|pwr\.", ("power", "sample size", "效能", "样本量")),
]
NAMED_ANYWAY = {"power analysis"}  # a method the answer need not name (it is the subject of the question when it is run)

# a package that carries a standard method, by the name an import error gives
PACKAGE_METHODS = {"pydeseq2": "DESeq2", "deseq2": "DESeq2", "edger": "edgeR", "limma": "limma", "lifelines": "Cox / Kaplan-Meier (lifelines)", "survival": "Cox / Kaplan-Meier (survival)",
                   "statsmodels": "statsmodels models and tests", "scipy": "scipy tests", "sklearn": "scikit-learn", "scikit-learn": "scikit-learn", "pingouin": "pingouin tests",
                   "scikit_posthocs": "post-hoc tests", "gseapy": "gene-set enrichment (gseapy)", "clusterprofiler": "clusterProfiler enrichment", "fgsea": "fgsea enrichment",
                   "scanpy": "scanpy", "lme4": "mixed models (lme4)", "nlme": "mixed models (nlme)", "glmnet": "glmnet", "pwr": "power analysis (pwr)"}
_MISSING_PY = re.compile(r"No module named ['\"]([A-Za-z0-9_.]+)['\"]")
_MISSING_R = re.compile(r"there is no package called [‘'\"“]?([A-Za-z0-9_.]+)[’'\"”]?|(?:could not|couldn't) find package [‘'\"“]?([A-Za-z0-9_.]+)", re.IGNORECASE)
_CUSTOM_DEF = re.compile(r"\bdef\s+(\w*(?:irls|glm|nb_?fit|neg_?bin|negbin|wald|logit|cox|likelihood|score_test|deseq|size_?factor|lrt)\w*)\s*\(", re.IGNORECASE)
_CUSTOM_R = re.compile(r"^\s*(\w*(?:irls|glm|nbfit|negbin|wald|logit|cox|likelihood|deseq|sizefactor)\w*)\s*(?:<-|=)\s*function\s*\(", re.IGNORECASE | re.MULTILINE)
_EXCLUDED = re.compile(r"(?:removed|dropped|excluded|filtered out|discarded|omitted|剔除|排除|过滤掉|删除|去除)\D{0,24}?(\d[\d,]*)", re.IGNORECASE)
_EXCLUDED_AFTER = re.compile(r"(\d[\d,]*)\s*(?:genes?|rows?|samples?|patients?|observations?|cells?|records?|基因|样本|行|例|个)?\s*(?:were|was)?\s*(?:removed|dropped|excluded|filtered out|discarded|omitted|被剔除|被排除|被过滤)", re.IGNORECASE)
_EXCLUSION_WORDS = ("exclud", "remov", "drop", "filter", "discard", "omit", "剔除", "排除", "过滤", "删除", "去除", "缺失", "missing")
_SUBSTITUTION_WORDS = ("not installed", "unavailable", "not available", "missing", "instead", "substitut", "fallback", "replaced", "workaround", "approximat", "替代", "改用", "未安装", "不可用", "缺少", "代替", "无法安装", "没有安装")
_CUSTOM_WORDS = ("custom", "self-written", "self written", "hand-written", "handwritten", "own implementation", "implemented", "wrote", "written by", "coded", "自行实现", "自己编写", "手写", "自编", "自定义实现", "自行编写")


def _has(text: str, words: tuple[str, ...]) -> bool:
    low = text.lower()
    return any(w in low for w in words)


def _numbers(text: str) -> set[str]:
    return {m.replace(",", "") for m in re.findall(r"\d[\d,]*", text)}


def used_methods(code: str) -> list[tuple[str, tuple[str, ...]]]:
    return [(label, aliases) for label, pattern, aliases in METHODS if re.search(pattern, code, re.IGNORECASE)]


def analyse(events: list[dict[str, Any]]) -> dict[str, Any]:
    """What the task did: methods used, missing packages followed by other work, routines written in the task, and exclusions with counts."""
    methods: dict[str, tuple[str, ...]] = {}
    custom: list[str] = []
    missing: list[dict[str, Any]] = []
    exclusions: list[dict[str, Any]] = []
    for index, ev in enumerate(events):
        kind = ev.get("type")
        if kind == "code":
            code = str(ev.get("code") or "")
            found_here = used_methods(code)
            names_here = [*_CUSTOM_DEF.findall(code), *_CUSTOM_R.findall(code)]
            for label, aliases in found_here:
                methods.setdefault(label, aliases)
            for name in names_here:
                if name not in custom:
                    custom.append(name)
            for m in missing:  # work done after the failure, other than the method that failed
                if m["after"] >= index:
                    continue
                failed_labels = {label for label, _ in used_methods(m["package"])}
                for label, _ in found_here:
                    if label not in failed_labels and label not in m["then_used"]:
                        m["then_used"].append(label)
                for name in names_here:
                    if f"own routine {name}" not in m["then_used"]:
                        m["then_used"].append(f"own routine {name}")
        elif kind == "observation":
            text = str(ev.get("text") or "")
            for m in _MISSING_PY.finditer(text):
                package = m.group(1).split(".")[0].lower()
                if package in PACKAGE_METHODS and not any(x["package"] == package for x in missing):
                    missing.append({"package": package, "standard": PACKAGE_METHODS[package], "after": index, "then_used": []})
            for m in _MISSING_R.finditer(text):
                package = (m.group(1) or m.group(2) or "").lower()
                if package in PACKAGE_METHODS and not any(x["package"] == package for x in missing):
                    missing.append({"package": package, "standard": PACKAGE_METHODS[package], "after": index, "then_used": []})
            for m in (*_EXCLUDED.finditer(text), *_EXCLUDED_AFTER.finditer(text)):
                count = m.group(1).replace(",", "")
                if count.isdigit() and int(count) >= 1 and count not in {e["count"] for e in exclusions}:
                    exclusions.append({"count": count, "line": " ".join(text[max(0, m.start() - 30): m.end() + 40].split())})
    # a missing package matters only when work went on afterwards by other means; a failure that ended the work is not a silent substitution
    return {"methods": methods, "custom": custom, "missing": [m for m in missing if m["then_used"]], "exclusions": exclusions[:8]}


def review(events: list[dict[str, Any]] | None, answer: str) -> dict[str, Any]:
    """{"found": what the task did, "problems": sentences for the agent}. Nothing is flagged for a task that ran no statistics."""
    found = analyse(events or [])
    problems: list[str] = []
    doing_statistics = bool(found["methods"] or found["custom"])
    if not doing_statistics or not answer:
        return {"found": found, "problems": problems}
    for m in found["missing"]:
        named = m["package"] in answer.lower() or any(w in answer.lower() for w in re.findall(r"[a-z0-9]{4,}", m["standard"].lower()))
        if not (named and _has(answer, _SUBSTITUTION_WORDS)):
            problems.append(f"Methods: {m['standard']} could not be used ({m['package']} is not installed), and the analysis went on another way; say which package was missing, what was used instead, and that results can differ from the standard method.")
    for name in found["custom"]:
        if name.lower() not in answer.lower() and not _has(answer, _CUSTOM_WORDS):
            problems.append(f"Methods: the task wrote its own statistical routine ({name}) instead of using a package; say so, and say how it was checked or that it was not.")
    answer_numbers = _numbers(answer)
    for e in found["exclusions"][:3]:
        if e["count"] not in answer_numbers:
            problems.append(f"Methods: the run reported excluding {e['count']} items before testing (“{e['line']}”); say what was excluded, how many, and why.")
    named = [label for label, aliases in found["methods"].items() if _has(answer, aliases)]
    must_name = [label for label in found["methods"] if label not in NAMED_ANYWAY]
    if must_name and not named:
        problems.append("Methods: the answer does not name the statistical methods used (" + ", ".join(must_name[:4]) + "); list them.")
    if "multiple-testing correction" in found["methods"] and "multiple-testing correction" not in named:
        problems.append("Methods: a multiple-testing correction was applied but the answer does not say which one.")
    return {"found": found, "problems": problems}


def request_text(problems: list[str]) -> str:
    """The paragraph added to the send-back request when the methods are not disclosed."""
    return ("Add a short \"Methods and caveats\" part to the answer. It must state (1) the statistical methods actually used, with the package, "
            "(2) any place where a standard method could not be used and what replaced it, with what that may change, (3) anything excluded before testing, "
            "with the number and the reason. Write only what the work really did.")
