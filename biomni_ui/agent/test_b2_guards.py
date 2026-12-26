"""Focused unit tests for B2 runtime guards (placeholder tool call suppression)."""

from __future__ import annotations

from biomni_ui.agent.native_agent import _fetch_one, _is_placeholder_tool_call


def test_placeholder_title_skipped():
    assert _is_placeholder_tool_call("pdf_section_read", {"title": "skip x", "path": "paper.pdf"})
    assert _is_placeholder_tool_call("paper_abstracts", {"title": "(ignore) noop", "pmids": "12345678"})
    assert _is_placeholder_tool_call("web_search", {"title": "ignore", "query": "EGFR"})


def test_placeholder_pdf_section_read_skipped():
    for bad in ("", "x", "X", "none", "null", "skip", "n/a"):
        reason = _is_placeholder_tool_call("pdf_section_read", {"path": bad, "section": "x"})
        assert reason is not None, f"expected skip for path={bad!r}"


def test_placeholder_paper_abstracts_skipped():
    for bad in ("00000000", "0", "0000, 00000000", ["00000000", ""], ""):
        reason = _is_placeholder_tool_call("paper_abstracts", {"pmids": bad})
        assert reason is not None, f"expected skip for pmids={bad!r}"


def test_valid_calls_not_skipped():
    assert _is_placeholder_tool_call("pdf_section_read", {"title": "Read results", "path": "study.pdf", "section": "2"}) is None
    assert _is_placeholder_tool_call("paper_abstracts", {"title": "Fetch abstracts", "pmids": "35964548, 35320644"}) is None
    assert _is_placeholder_tool_call("web_search", {"title": "Search EGFR trials", "query": "osimertinib FLAURA"}) is None


def test_fetch_one_short_circuits_placeholder():
    out = _fetch_one({
        "name": "paper_abstracts",
        "arguments": '{"title": "(ignore) dummy", "pmids": "00000000"}',
    })
    assert isinstance(out, str) and "skipped placeholder call" in out
