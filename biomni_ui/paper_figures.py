"""Original figures of an open-access paper, with their labels and captions (for presentations and journal clubs).

Route (checked live on 2026-11-13; no model is involved):
1. PMID or DOI -> PMCID through the Europe PMC search API.
2. PMCID -> the PMC open-access store on S3: a JSON record (licence, article XML address, figure files) and the article XML.
3. The XML gives each figure's label ("Fig. 2"), caption and file name; the figure files are downloaded from the same folder
   and converted to PNG (python-pptx does not accept WebP).

A paper without an open-access full text returns an explanation and no figures; nothing is invented.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import httpx

EUROPEPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
S3_HOST = "https://pmc-oa-opendata.s3.amazonaws.com/"
USER_AGENT = "biomni-desk/1.0"
MAX_BYTES = 15_000_000  # a figure larger than this is skipped and reported
TIMEOUT = 30
CAPTION_CHARS = 600
_PMCID = re.compile(r"^PMC\d+$", re.I)
_PMID = re.compile(r"^\d{4,9}$")


def _get(url: str, params: dict[str, Any] | None = None, retries: int = 1) -> httpx.Response | None:
    for attempt in range(retries + 1):
        try:
            r = httpx.get(url, params=params, headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT, follow_redirects=True)
            if r.status_code == 200:
                return r
            if r.status_code < 500:
                return None
        except httpx.HTTPError:
            pass
        if attempt == retries:
            return None
    return None


def resolve_pmcid(paper: str) -> str | None:
    """PMCID for a PMCID, PMID or DOI string, or None when Europe PMC does not know it."""
    p = (paper or "").strip()
    if _PMCID.match(p):
        return p.upper()
    if _PMID.match(p):
        query = f"EXT_ID:{p} AND SRC:MED"
    elif "/" in p:
        query = f'DOI:"{p}"'
    else:
        return None
    r = _get(EUROPEPMC, {"query": query, "format": "json", "resultType": "core"})
    if r is None:
        return None
    try:
        results = r.json()["resultList"]["result"]
    except (ValueError, KeyError, TypeError):
        return None
    for item in results:
        if item.get("pmcid"):
            return str(item["pmcid"]).upper()
    return None


def s3_url(value: str) -> str:
    """s3://pmc-oa-opendata/... -> https address, without the checksum query string."""
    v = value.split("?")[0]
    if v.startswith("s3://pmc-oa-opendata/"):
        return S3_HOST + v[len("s3://pmc-oa-opendata/"):]
    return v


def metadata(pmcid: str) -> dict[str, Any] | None:
    """The open-access record of the newest version found (versions 1 to 3 are tried)."""
    for version in (1, 2, 3):
        r = _get(f"{S3_HOST}{pmcid}.{version}/{pmcid}.{version}.json")
        if r is None:
            continue
        try:
            data = r.json()
        except ValueError:
            continue
        if isinstance(data, dict):
            data["_version"] = version
            return data
    return None


def parse_figures(xml_bytes: bytes) -> list[dict[str, Any]]:
    """Figures of a JATS article: id, label, caption text, the graphic's file name, and whether it is a graphical abstract."""
    from lxml import etree

    parser = etree.XMLParser(recover=True, huge_tree=True, resolve_entities=False, no_network=True)
    root = etree.fromstring(xml_bytes, parser)
    if root is None:
        return []
    xlink = "{http://www.w3.org/1999/xlink}href"
    figs: list[dict[str, Any]] = []
    for fig in root.iter("fig"):
        label_el = fig.find("label")
        caption_el = fig.find("caption")
        graphic = fig.find(".//graphic")
        href = (graphic.get(xlink) or "") if graphic is not None else ""
        caption = " ".join(" ".join(caption_el.itertext()).split()) if caption_el is not None else ""
        label = " ".join(" ".join(label_el.itertext()).split()) if label_el is not None else ""
        fig_id = fig.get("id") or ""
        if not href:
            continue
        figs.append({
            "id": fig_id,
            "label": label,
            "caption": caption[:CAPTION_CHARS],
            "href": href,
            "graphical_abstract": fig_id.startswith("undfig") or not label,
        })
    return figs


def _stem(name: str) -> str:
    return Path(name.split("?")[0]).stem


def match_media(href: str, media_urls: list[str]) -> str | None:
    """The media address whose file name matches the XML's graphic reference (with or without an extension)."""
    want = _stem(href)
    for url in media_urls:
        if _stem(url.split("/")[-1]) == want:
            return s3_url(url)
    return None


def _to_png(data: bytes, path: Path) -> tuple[int, int]:
    from PIL import Image
    import io

    with Image.open(io.BytesIO(data)) as im:
        im.load()
        if im.mode not in ("RGB", "RGBA", "L"):
            im = im.convert("RGBA")
        path.parent.mkdir(parents=True, exist_ok=True)
        im.save(path, format="PNG")
        return im.size


def paper_figures(paper: str, out_dir: str = "figures", max_figures: int = 12) -> str:
    """Download the original figures of an open-access paper as PNG files and describe them (JSON text).

    `paper` is a PMCID (PMC...), a PMID (digits) or a DOI. Figures are written to `out_dir` (relative to the working folder),
    named fig<number>.png, in the order of the paper; the graphical abstract, if any, comes last.
    The result lists label, caption, file and size of each figure, the licence, and notes on what could not be done."""
    notes: list[str] = []
    result: dict[str, Any] = {"paper": paper, "pmcid": None, "title": None, "license": None, "figures": [], "notes": notes}
    pmcid = resolve_pmcid(paper)
    if not pmcid:
        notes.append("Europe PMC does not know this paper's full text; ask the user for a PDF or another paper.")
        return json.dumps(result, ensure_ascii=False, indent=2)
    result["pmcid"] = pmcid
    meta = metadata(pmcid)
    if meta is None:
        notes.append("This paper has no open-access full text in the PMC store, so its figures cannot be fetched. Say so to the user; do not draw substitute figures.")
        return json.dumps(result, ensure_ascii=False, indent=2)
    result["title"] = meta.get("title")
    result["license"] = meta.get("license_code")
    if not meta.get("is_pmc_openaccess", True):
        notes.append("The PMC record is not marked open access; check the licence before any use.")
    xml_url = s3_url(str(meta.get("xml_url") or ""))
    xr = _get(xml_url, retries=1) if xml_url else None
    if xr is None:
        notes.append("The article XML could not be read; figures are not available.")
        return json.dumps(result, ensure_ascii=False, indent=2)
    figures = parse_figures(xr.content)
    if not figures:
        notes.append("The article XML has no figures with image references.")
    media = [str(u) for u in (meta.get("media_urls") or [])]
    ordered = sorted(figures, key=lambda f: f["graphical_abstract"])  # graphical abstract last
    target = Path(out_dir)
    selected: list[tuple[dict[str, Any], str]] = []
    for fig in ordered:
        if len(selected) >= max_figures:
            notes.append(f"Stopped after {max_figures} figures (the limit); call again with a larger max_figures if needed.")
            break
        url = match_media(fig["href"], media)
        if url is None:
            notes.append(f"No image file found for {fig['label'] or fig['id']} ({fig['href']}).")
            continue
        selected.append((fig, url))

    # Download figure binaries concurrently (order is preserved when saving fig1.png..figN.png)
    from concurrent.futures import ThreadPoolExecutor

    def _fetch_one(item: tuple[dict[str, Any], str]) -> tuple[dict[str, Any], Any]:
        fig, url = item
        return fig, _get(url, retries=1)

    downloaded: list[tuple[dict[str, Any], Any]]
    if len(selected) > 1:
        with ThreadPoolExecutor(max_workers=min(4, len(selected)), thread_name_prefix="pmc-fig") as pool:
            downloaded = list(pool.map(_fetch_one, selected))
    else:
        downloaded = [_fetch_one(it) for it in selected]

    number = 0
    for fig, r in downloaded:
        if r is None:
            notes.append(f"The image for {fig['label'] or fig['id']} could not be downloaded.")
            continue
        if len(r.content) > MAX_BYTES:
            notes.append(f"The image for {fig['label'] or fig['id']} is larger than {MAX_BYTES // 1_000_000} MB and was skipped.")
            continue
        number += 1
        path = target / f"fig{number}.png"
        try:
            width, height = _to_png(r.content, path)
        except (OSError, ValueError) as e:
            number -= 1
            notes.append(f"The image for {fig['label'] or fig['id']} could not be read ({type(e).__name__}).")
            continue
        result["figures"].append({
            "label": fig["label"], "caption": fig["caption"], "file": str(path), "width": width, "height": height,
            "graphical_abstract": fig["graphical_abstract"],
        })
    notes.append("For internal use in a group meeting. Check the licence before any public use.")
    return json.dumps(result, ensure_ascii=False, indent=2)
