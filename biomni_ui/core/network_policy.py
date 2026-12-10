"""P1-4: a network allowlist for the Python session.

Three modes, saved in ui_data/network_policy.json:
- off        nothing is checked (the default, so nothing changes for existing users);
- allowlist  the host must be on the built-in list of research data sources and package sites, on the researcher's own list, or be a
             model provider;
- strict     only the researcher's own list and the model providers (and this computer).

A host matches itself and its subdomains (crossref.org covers api.crossref.org). This computer (localhost, 127.0.0.1, ::1) is always
allowed, and so are the model providers, because the `query_*` tools call the model from inside the session.

How it works: the Python session (pykernel_server.py) checks the host a program is about to reach, in two places. socket.getaddrinfo is
replaced (every direct connection finds its host through it), and the HTTP libraries are guarded where the target host is known: urllib3
(so requests and the Biomni database tools), urllib and httpx. The second part matters when a proxy is set: the program then connects to the
proxy and the proxy looks the target up, so getaddrinfo never sees it. A host that does not match raises PermissionError with the reason,
so the agent sees it in the step's output and can tell the researcher which host to add. Blocked hosts are appended to ui_data/network_blocked.jsonl.

Limits, stated plainly: this guards the Python session only (the shell's curl and wget are not covered), a library other than those named
that talks through a proxy is not covered, and a program that connects to a numeric address it already knows does not resolve a name.
It is a guard against mistakes and surprises, not a sandbox.
"""

from __future__ import annotations

import json
import os
import re
import socket
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent.parent
POLICY = ROOT / "ui_data" / "network_policy.json"
BLOCKED = ROOT / "ui_data" / "network_blocked.jsonl"
MODES = ("off", "allowlist", "strict")
LOCAL = ("localhost", "127.0.0.1", "::1")

# Research data sources and package sites the Biomni tools and ordinary analysis scripts use.
BUILTIN = (
    "ncbi.nlm.nih.gov", "nih.gov", "ebi.ac.uk", "uniprot.org", "europepmc.org", "crossref.org", "openalex.org", "doi.org",
    "clinicaltrials.gov", "ensembl.org", "string-db.org", "reactome.org", "genome.ucsc.edu", "rcsb.org", "alphafold.ebi.ac.uk",
    "biorxiv.org", "medrxiv.org", "arxiv.org", "zenodo.org", "figshare.com", "gdc.cancer.gov", "cancer.gov", "kegg.jp",
    "genome.jp", "opentargets.org", "platform.opentargets.org", "gnomad.broadinstitute.org", "broadinstitute.org", "proteinatlas.org",
    "disgenet.org", "drugbank.com", "pharmgkb.org", "chembl.org", "pubchem.ncbi.nlm.nih.gov", "wikipathways.org", "gtexportal.org",
    "pypi.org", "pythonhosted.org", "github.com", "githubusercontent.com", "huggingface.co", "bioconductor.org", "cran.r-project.org",
    "anaconda.org", "conda.io",
)
# Model services; the session calls the model itself.
MODEL_HOSTS = ("chatgpt.com", "openai.com", "openrouter.ai")


def _clean_host(value: str) -> str:
    text = value.strip().lower()
    if "://" in text:
        text = urlparse(text).hostname or ""
    if text.startswith("["):
        return text.split("]")[0].strip("[]")
    if text.count(":") > 1:  # an IPv6 address written without brackets
        return text
    return text.split("/")[0].split(":")[0].strip(".")


def load() -> dict[str, Any]:
    """{"mode", "hosts"} as saved; off with no hosts when nothing valid is saved."""
    try:
        data = json.loads(POLICY.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        data = {}
    mode = data.get("mode") if data.get("mode") in MODES else "off"
    hosts = [h for h in (_clean_host(str(x)) for x in data.get("hosts") or []) if re.fullmatch(r"[a-z0-9._-]+|[0-9a-f:]+", h or "")]
    return {"mode": mode, "hosts": list(dict.fromkeys(hosts))}


def save(mode: str, hosts: list[str]) -> dict[str, Any]:
    if mode not in MODES:
        raise ValueError("mode must be off, allowlist or strict")
    cleaned = []
    for raw in hosts:
        host = _clean_host(str(raw))
        if not host:
            continue
        if not re.fullmatch(r"[a-z0-9._-]+", host):
            raise ValueError(f"not a host name: {raw}")
        cleaned.append(host)
    data = {"mode": mode, "hosts": list(dict.fromkeys(cleaned))}
    POLICY.parent.mkdir(parents=True, exist_ok=True)
    tmp = POLICY.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(POLICY)
    return data


def provider_hosts() -> list[str]:
    """Model service hosts: the known ones, the providers the researcher added, and the address in .env (best effort)."""
    hosts = list(MODEL_HOSTS)
    try:
        from biomni_ui.models import providers

        hosts += [urlparse(p["base_url"]).hostname or "" for p in providers.PRESETS if p.get("base_url")]
    except Exception:
        pass
    try:
        rows = json.loads((ROOT / "ui_data" / "providers.json").read_text(encoding="utf-8-sig"))
        rows = rows.get("providers", rows) if isinstance(rows, dict) else rows
        hosts += [urlparse(str(r.get("base_url") or "")).hostname or "" for r in rows if isinstance(r, dict)]
    except (OSError, ValueError):
        pass
    for key in ("OPENROUTER_BASE_URL", "OPENAI_BASE_URL"):
        url = os.environ.get(key)
        if url:
            hosts.append(urlparse(url).hostname or "")
    return [h.lower() for h in dict.fromkeys(hosts) if h]


def effective(policy: dict[str, Any] | None = None) -> dict[str, Any]:
    """What the session enforces: the mode and the final list of allowed hosts."""
    policy = policy or load()
    mode = policy["mode"]
    if mode == "off":
        return {"mode": "off", "hosts": []}
    hosts = [*policy["hosts"], *provider_hosts(), *LOCAL]
    if mode == "allowlist":
        hosts += list(BUILTIN)
    return {"mode": mode, "hosts": list(dict.fromkeys(hosts))}


def host_allowed(host: str, enforced: dict[str, Any]) -> bool:
    """True when the host matches an entry exactly or as a subdomain (the match is on whole labels: evilcrossref.org is not crossref.org)."""
    if enforced.get("mode") in (None, "off"):
        return True
    name = _clean_host(host)
    if not name or name in LOCAL:
        return True
    return any(name == h or name.endswith("." + h) for h in enforced.get("hosts", []))


def block_message(host: str, mode: str) -> str:
    return (f"Blocked by the network allowlist ({mode} mode): {host} is not on the list. Do not retry. Tell the researcher this host was "
            "refused and that it can be added in Settings → Permissions → Network, or use another source.")


def signature(enforced: dict[str, Any] | None = None) -> str:
    """A short text that changes when the enforced policy changes: a running session started under another one is restarted."""
    enforced = enforced or effective()
    return json.dumps([enforced["mode"], sorted(enforced["hosts"])], sort_keys=True)


def env_for_session() -> dict[str, str]:
    """The environment entry the Python session reads at start."""
    return {"BIOMNI_NET_POLICY": json.dumps(effective(), ensure_ascii=False), "BIOMNI_NET_BLOCKED": str(BLOCKED)}


def install(env_value: str | None = None) -> bool:
    """Runs inside the Python session: enforce the policy handed over at start. True when something is being enforced."""
    try:
        enforced = json.loads(env_value if env_value is not None else os.environ.get("BIOMNI_NET_POLICY", ""))
    except ValueError:
        return False
    if enforced.get("mode") in (None, "off"):
        return False
    real = socket.getaddrinfo

    def guarded(host, *args, **kwargs):  # type: ignore[no-untyped-def]
        name = host.decode("ascii", "ignore") if isinstance(host, bytes) else host
        if isinstance(name, str) and name and not host_allowed(name, enforced):
            _log_block(name, enforced["mode"])
            raise PermissionError(block_message(name, enforced["mode"]))
        return real(host, *args, **kwargs)

    socket.getaddrinfo = guarded  # type: ignore[assignment]
    _guard_libraries(enforced)
    return True


def _guard_libraries(enforced: dict[str, Any]) -> None:
    """Check the target host in the HTTP libraries too. Through a proxy the program connects to the proxy and the proxy looks the target
    up, so getaddrinfo never sees the target and the guard above would let it through. Each library is guarded where the target host
    is known: urllib3 (requests) when a connection pool is made for a host, urllib when a request is opened, httpx when a request is sent.
    A library that is not installed is skipped."""
    def check(host: Any) -> None:
        name = host.decode("ascii", "ignore") if isinstance(host, bytes) else host
        if isinstance(name, str) and name and not host_allowed(name, enforced):
            _log_block(name, enforced["mode"])
            raise PermissionError(block_message(name, enforced["mode"]))

    try:
        from urllib3 import connectionpool

        original_init = connectionpool.HTTPConnectionPool.__init__

        def pool_init(self, host, *args, **kwargs):  # type: ignore[no-untyped-def]
            check(host)
            original_init(self, host, *args, **kwargs)

        connectionpool.HTTPConnectionPool.__init__ = pool_init  # type: ignore[method-assign]
    except Exception:
        pass
    try:
        import urllib.request as urlrequest

        original_open = urlrequest.AbstractHTTPHandler.do_open

        def do_open(self, http_class, req, **kwargs):  # type: ignore[no-untyped-def]
            check(getattr(req, "origin_req_host", None) or req.host)  # the host asked for, not the proxy the request was redirected to
            return original_open(self, http_class, req, **kwargs)

        urlrequest.AbstractHTTPHandler.do_open = do_open  # type: ignore[method-assign]
    except Exception:
        pass
    try:
        import httpx

        original_send = httpx.Client.send

        def send(self, request, *args, **kwargs):  # type: ignore[no-untyped-def]
            check(request.url.host)
            return original_send(self, request, *args, **kwargs)

        httpx.Client.send = send  # type: ignore[method-assign]
        original_async = httpx.AsyncClient.send

        async def send_async(self, request, *args, **kwargs):  # type: ignore[no-untyped-def]
            check(request.url.host)
            return await original_async(self, request, *args, **kwargs)

        httpx.AsyncClient.send = send_async  # type: ignore[method-assign]
    except Exception:
        pass


def _log_block(host: str, mode: str) -> None:
    path = Path(os.environ.get("BIOMNI_NET_BLOCKED") or BLOCKED)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": time.time(), "host": host, "mode": mode}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def recent_blocks(limit: int = 20) -> list[dict[str, Any]]:
    """The hosts refused lately, newest first, one entry per host (for the settings page: add it with one click)."""
    try:
        lines = BLOCKED.read_text(encoding="utf-8").splitlines()[-500:]
    except OSError:
        return []
    seen: dict[str, dict[str, Any]] = {}
    for line in reversed(lines):
        try:
            row = json.loads(line)
        except ValueError:
            continue
        seen.setdefault(row.get("host", ""), row)
    return [r for r in seen.values() if r.get("host")][:limit]
