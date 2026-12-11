"""Batch Structured Literature Dataset Extractor with Provenance Quotes.

Extracts structured tabular rows from selected library papers or supplied
abstracts/full texts according to a preset or custom column schema. Every
non-empty cell carries a provenance quote and source identifier; supports CSV
(UTF-8 BOM for Excel) and native .xlsx export via openpyxl.
"""

from __future__ import annotations

import csv
import io
import json
import re
from typing import Any

PRESETS: list[dict[str, Any]] = [
    {
        "id": "drug_target",
        "title": "Drug & Target Bioactivity Table",
        "description": "Extract compound/drug, molecular target, assay/model system, potency (IC50/EC50/Ki), and key finding.",
        "columns": [
            {"key": "target", "label": "Target / Gene", "hint": "Primary protein, gene, or pathway target"},
            {"key": "compound", "label": "Drug / Compound", "hint": "Drug name, antibody, or small molecule"},
            {"key": "model", "label": "Model / Cell Line", "hint": "Cell line, organoid, mouse model, or cohort"},
            {"key": "potency", "label": "Potency / Effect Size", "hint": "IC50, EC50, Ki, HR, OR, or fold-change"},
            {"key": "finding", "label": "Main Finding", "hint": "One-sentence evidence-grounded conclusion"},
        ],
    },
    {
        "id": "clinical_trial",
        "title": "Clinical Trial & Cohort Summary",
        "description": "Extract indication, phase/NCT ID, sample size (n), primary endpoint result, and safety/adverse events.",
        "columns": [
            {"key": "indication", "label": "Indication / Disease", "hint": "Tumor type or clinical condition"},
            {"key": "trial_id", "label": "Phase / NCT ID", "hint": "Trial phase and NCT identifier"},
            {"key": "sample_size", "label": "Sample Size (n)", "hint": "Number of patients enrolled or analyzed"},
            {"key": "endpoint", "label": "Primary Endpoint", "hint": "ORR, PFS, OS, HR, or p-value"},
            {"key": "safety", "label": "Key Safety / AEs", "hint": "Grade 3+ adverse events or tolerability"},
        ],
    },
    {
        "id": "biomarker",
        "title": "Biomarker & Diagnostic Evidence Table",
        "description": "Extract biomarker, assay platform, cohort size, AUC/sensitivity/specificity, and clinical utility.",
        "columns": [
            {"key": "biomarker", "label": "Biomarker", "hint": "Gene, protein, metabolite, or signature"},
            {"key": "platform", "label": "Assay / Platform", "hint": "RNA-seq, IHC, ctDNA, ELISA, mass spec"},
            {"key": "sample_size", "label": "Cohort Size (n)", "hint": "Discovery and validation cohort sizes"},
            {"key": "performance", "label": "Performance (AUC / p)", "hint": "AUC, sensitivity, specificity, or p-value"},
            {"key": "finding", "label": "Clinical Utility", "hint": "Prognostic or predictive takeaway"},
        ],
    },
]

_FIELD_PATTERNS: dict[str, list[re.Pattern[str]]] = {
    "trial_id": [re.compile(r"\b(?:NCT\d{8}|Phase\s*(?:I{1,3}|[1-4])(?:/(?:I{1,3}|[1-4]))?)\b", re.I)],
    "sample_size": [re.compile(r"\b(?:n\s*=\s*\d[\d,]*|\d[\d,]*\s+(?:patients|subjects|samples|participants|mice))\b", re.I)],
    "potency": [re.compile(r"\b(?:(?:IC|EC|GI)50|Ki|Kd|HR|OR)\s*[=:~<>≤≥]?\s*\d+(?:\.\d+)?\s*(?:nM|µM|uM|pM|mM|%|mg/kg)?\b", re.I)],
    "endpoint": [re.compile(r"\b(?:ORR|PFS|OS|DFS|HR|p\s*[<=>]\s*0\.\d+)\s*[=:~]?\s*[\d.%–-]+\b", re.I)],
    "performance": [re.compile(r"\b(?:AUC|AUROC|sensitivity|specificity|C-index)\s*[=:~]?\s*0?\.\d+%?\b", re.I)],
    "platform": [re.compile(r"\b(?:scRNA-seq|RNA-seq|WES|WGS|IHC|ELISA|LC-MS/MS|ctDNA|CyTOF|ATAC-seq|CRISPR)\b", re.I)],
    "target": [re.compile(r"\b(?:KRAS(?:\s*G12[CDV])?|EGFR|TP53|PD-?1|PD-?L1|HER2|MET|ALK|BRAF|YAP1|TEAD\d?|NRF2|KEAP1|GPX4|SLC7A11|BRCA[12]|CDK4/6|BTK|BCL-?2|VEGF|IL-?\d+)\b")],
    "biomarker": [re.compile(r"\b(?:KRAS|EGFR|TP53|PD-?L1|TMB|MSI-H|ctDNA|CXCL9|HER2|BRCA[12]|CA19-9|CEA|AFP|PSA)\b")],
    "model": [re.compile(r"\b(?:organoids?|PDX|xenografts?|mouse\s+model|mice|HEK293T?|HeLa|A549|MCF-?7|K562|PANC-?1|primary\s+T\s+cells?|patient\s+cohort)\b", re.I)],
    "indication": [re.compile(r"\b(?:PDAC|NSCLC|LUAD|TNBC|HCC|CRC|AML|melanoma|glioblastoma|pancreatic\s+cancer|lung\s+cancer|breast\s+cancer|colorectal\s+cancer|Alzheimer['’]s|Parkinson['’]s)\b", re.I)],
    "safety": [re.compile(r"\b(?:Grade\s*[3-5][^.;]{0,80}|adverse\s+events?[^.;]{0,80}|DLT[^.;]{0,60}|well[- ]tolerated)\b", re.I)],
}


def _sentences(text: str) -> list[str]:
    clean = re.sub(r"\s+", " ", (text or "").strip())
    if not clean:
        return []
    return [s.strip() for s in re.split(r"(?<=[.!?。！？])\s+", clean) if s.strip()]


def _extract_cell_rule(text: str, col: dict[str, str], source_id: str) -> dict[str, str]:
    key = str(col.get("key") or "").strip().lower()
    sents = _sentences(text)
    patterns = _FIELD_PATTERNS.get(key, [])

    # 1. Domain regex hit with exact supporting sentence as provenance quote
    for pat in patterns:
        for sent in sents:
            m = pat.search(sent)
            if m:
                matches = []
                for mm in pat.finditer(sent):
                    v = mm.group(0).strip()
                    if v not in matches:
                        matches.append(v)
                return {
                    "value": "; ".join(matches[:3])[:220],
                    "quote": sent[:320],
                    "source_id": source_id,
                }

    # 2. Main finding fallback: prefer conclusion/result sentence
    if key in ("finding", "conclusion", "summary"):
        for sent in reversed(sents):
            if re.search(r"\b(?:conclud|demonstrat|show(?:ed|s)?|predict|improv|inhibit|reduc|increas|associat|significan)\w*", sent, re.I):
                return {"value": sent[:260], "quote": sent[:320], "source_id": source_id}
        if sents:
            return {"value": sents[-1][:260], "quote": sents[-1][:320], "source_id": source_id}

    # 3. Keyword overlap with custom column label/hint
    tokens = [w.lower() for w in re.findall(r"[A-Za-z0-9_-]{3,}|[\u4e00-\u9fff]{2,}", f"{col.get('label','')} {col.get('hint','')}")]
    stop = {"the", "and", "for", "with", "from", "primary", "main", "key", "value", "result"}
    kws = [w for w in tokens if w not in stop]
    if kws:
        for sent in sents:
            low = sent.lower()
            if any(k in low for k in kws):
                return {"value": sent[:220], "quote": sent[:320], "source_id": source_id}

    return {"value": "—", "quote": "", "source_id": source_id}


def _try_llm_extract(doc: dict[str, Any], columns: list[dict[str, str]], llm: Any) -> dict[str, dict[str, str]] | None:
    if llm is None:
        return None
    col_spec = "\n".join(f"- {c['key']} ({c.get('label', c['key'])}): {c.get('hint', '')}" for c in columns)
    prompt = (
        "Extract the requested fields strictly from the source text below. "
        "Return ONLY valid JSON mapping each column key to {\"value\": \"...\", \"quote\": \"exact verbatim quote from text\"}. "
        "If a field is not explicitly present in the text, set value to \"—\" and quote to \"\". Never fabricate.\n\n"
        f"Fields:\n{col_spec}\n\n"
        f"Title: {doc.get('title', '')}\nSource ID: {doc.get('source_id', '')}\nText:\n{(doc.get('text') or '')[:6000]}"
    )
    try:
        resp = llm.invoke(prompt)
        raw = getattr(resp, "content", resp)
        if isinstance(raw, list):
            raw = "".join(str(x.get("text", x) if isinstance(x, dict) else x) for x in raw)
        m = re.search(r"\{[\s\S]*\}", str(raw))
        if not m:
            return None
        parsed = json.loads(m.group(0))
        if not isinstance(parsed, dict):
            return None
        out: dict[str, dict[str, str]] = {}
        src_id = str(doc.get("source_id") or doc.get("id") or "")
        for c in columns:
            entry = parsed.get(c["key"])
            if isinstance(entry, dict):
                val = str(entry.get("value") or "—").strip()[:300] or "—"
                quote = str(entry.get("quote") or "").strip()[:360]
                out[c["key"]] = {"value": val, "quote": quote, "source_id": src_id}
        return out if out else None
    except Exception:
        return None


def extract_dataset(
    documents: list[dict[str, Any]],
    columns: list[dict[str, str]],
    *,
    llm: Any = None,
) -> dict[str, Any]:
    """Extract a provenance-backed structured dataset from one or more documents."""
    norm_cols: list[dict[str, str]] = []
    for c in columns or []:
        key = re.sub(r"[^A-Za-z0-9_]+", "_", str(c.get("key") or c.get("label") or "").strip().lower()).strip("_")
        if not key:
            continue
        norm_cols.append(
            {
                "key": key,
                "label": str(c.get("label") or key).strip()[:80],
                "hint": str(c.get("hint") or "").strip()[:200],
            }
        )
    if not norm_cols:
        raise ValueError("At least one column is required.")

    rows: list[dict[str, Any]] = []
    for idx, doc in enumerate(documents or []):
        title = str(doc.get("title") or f"Document {idx + 1}").strip()[:240]
        source_id = str(doc.get("source_id") or doc.get("pmid") or doc.get("doi") or doc.get("id") or f"doc_{idx + 1}").strip()[:120]
        year = str(doc.get("year") or "").strip()[:10]
        text = str(doc.get("text") or doc.get("abstract") or "").strip()

        llm_cells = _try_llm_extract({"title": title, "source_id": source_id, "text": text}, norm_cols, llm)
        cells: dict[str, dict[str, str]] = {}
        for col in norm_cols:
            if llm_cells and col["key"] in llm_cells and llm_cells[col["key"]]["value"] != "—":
                cells[col["key"]] = llm_cells[col["key"]]
            else:
                cells[col["key"]] = _extract_cell_rule(text, col, source_id)

        rows.append(
            {
                "source_id": source_id,
                "title": title,
                "year": year,
                "cells": cells,
            }
        )

    return {
        "columns": norm_cols,
        "rows": rows,
        "count": len(rows),
    }


def export_csv_bytes(columns: list[dict[str, str]], rows: list[dict[str, Any]]) -> bytes:
    """Export extracted dataset with inline provenance quote columns as UTF-8 BOM CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    header = ["Source ID", "Title", "Year"]
    for c in columns:
        header.append(c["label"])
        header.append(f"{c['label']} (Evidence Quote)")
    writer.writerow(header)
    for row in rows:
        cells = row.get("cells") or {}
        line = [row.get("source_id", ""), row.get("title", ""), row.get("year", "")]
        for c in columns:
            cell = cells.get(c["key"]) or {}
            line.append(cell.get("value", ""))
            line.append(cell.get("quote", ""))
        writer.writerow(line)
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def export_xlsx_bytes(columns: list[dict[str, str]], rows: list[dict[str, Any]]) -> bytes:
    """Export extracted dataset to a formatted Excel workbook with Data + Evidence Quotes sheets."""
    import openpyxl
    from openpyxl.styles import Font

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Extracted Data"
    bold = Font(bold=True)

    headers = ["Source ID", "Title", "Year"] + [c["label"] for c in columns]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = bold
    for row in rows:
        cells = row.get("cells") or {}
        ws.append(
            [row.get("source_id", ""), row.get("title", ""), row.get("year", "")]
            + [(cells.get(c["key"]) or {}).get("value", "") for c in columns]
        )

    ws_q = wb.create_sheet("Evidence Quotes")
    ws_q.append(["Source ID", "Title", "Field", "Extracted Value", "Verbatim Evidence Quote"])
    for cell in ws_q[1]:
        cell.font = bold
    for row in rows:
        cells = row.get("cells") or {}
        for c in columns:
            cell = cells.get(c["key"]) or {}
            if cell.get("quote"):
                ws_q.append([row.get("source_id", ""), row.get("title", ""), c["label"], cell.get("value", ""), cell.get("quote", "")])

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
