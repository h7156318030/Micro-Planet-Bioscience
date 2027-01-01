"""Modular mounts, connectors, MCP, plugins, compute hosts/notebooks, software/packages, evalbench, and extractor routes."""

from __future__ import annotations

import os
import time
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field

router = APIRouter(tags=["tools_routes"])


def _srv() -> Any:
    import biomni_ui.server as srv

    return srv


def _slurm_call(fn, *args, **kwargs):
    from biomni_ui.automation import jobs, slurm

    try:
        return fn(*args, **kwargs)
    except jobs.Refused as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except slurm.SlurmError as e:
        raise HTTPException(status_code=502, detail=str(e))


def _kernel_titles() -> dict[str, tuple[str, str]]:
    srv = _srv()
    rows = srv.store._run("SELECT id, title, project_id FROM conversations ORDER BY updated DESC LIMIT 400")
    return {r["id"]: (r["title"] or "", r["project_id"] or "quick") for r in rows}


def _tool_descriptions() -> dict[str, str]:
    from biomni_ui.agent import native_agent

    out: dict[str, str] = {}
    try:
        from biomni_ui.tools import biomni_tools

        for t in biomni_tools.catalog():
            out[str(t.get("name") or "")] = " ".join(str(t.get("description") or "").split())
    except Exception:
        pass
    for t in [*native_agent.ALL_TOOLS, *native_agent.SEARCH_FUNCS]:
        out[str(t.get("name") or "")] = " ".join(str(t.get("description") or "").split())
    return out


class SiteIn(BaseModel):
    url: str = Field(min_length=1, max_length=600)
    title: str = Field(default="", max_length=200)
    note: str = Field(default="", max_length=1200)
    tags: str = Field(default="", max_length=200)
    kind: str = Field(default="", max_length=20)
    source_task: str = Field(default="", max_length=40)
    source_prompt: str = Field(default="", max_length=300)


class SitePatch(BaseModel):
    url: str | None = Field(default=None, max_length=600)
    title: str | None = Field(default=None, max_length=200)
    note: str | None = Field(default=None, max_length=1200)
    tags: str | None = Field(default=None, max_length=200)
    kind: str | None = Field(default=None, max_length=20)


class LocalAppIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    path: str = Field(min_length=1, max_length=500)
    args: str = Field(default="", max_length=300)


class LocalAppMount(BaseModel):
    project_id: str = Field(default="quick", max_length=40)
    on: bool = True


class LocalAppCommand(BaseModel):
    text: str = Field(min_length=1, max_length=400)
    project_id: str = Field(default="quick", max_length=40)


class JobIn(BaseModel):
    command: str
    title: str = ""
    conversation_id: str
    host_id: str = ""  # a remote host set up in the Compute panel; empty runs on this computer


class RemoteHostIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    host: str = Field(min_length=1, max_length=253)
    user: str = Field(min_length=1, max_length=64)
    port: int = Field(default=22, ge=1, le=65535)
    key_file: str = Field(default="", max_length=500)
    base_dir: str = Field(default="~", max_length=200)


class SlurmJobIn(BaseModel):
    command: str
    conversation_id: str
    host_id: str
    title: str = ""
    name: str = "biomni"
    partition: str = ""
    time: str = ""
    cpus: int = 1
    mem: str = ""
    gpus: int = 0


class ConnectorIn(BaseModel):
    enabled: bool


class ConnectorAlwaysIn(BaseModel):
    allowed: bool


class ComputeHostIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    host: str = Field(min_length=1, max_length=253)
    user: str = Field(min_length=1, max_length=64)
    port: int = Field(default=22, ge=1, le=65535)


class SoftwareIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class SoftwareBatchIn(BaseModel):
    names: list[str] = Field(..., min_length=1, max_length=30)
    mirror: str = Field(default="official", max_length=32)


class QuickInstallIn(BaseModel):
    package: str = Field(..., min_length=1, max_length=64)
    mirror: str = Field(default="official", max_length=32)


class PipelineSetupIn(BaseModel):
    confirm: bool = False
    second_confirm: bool = False
    folder: str = Field(default="", max_length=260)


class OptionalIds(BaseModel):
    ids: list[str] = Field(default_factory=list, max_length=40)
    confirm: bool = False
    mirror: str = Field(default="official", max_length=30)


class OptionalPackIn(BaseModel):
    pack_id: str = Field(max_length=40)
    confirm: bool = False
    mirror: str = Field(default="official", max_length=30)


class OptionalFolder(BaseModel):
    path: str = Field(max_length=260)
    add: bool = True


class OptionalBootstrapIn(BaseModel):
    enabled: bool


class OptionalCliInstallIn(BaseModel):
    tool_id: str
    confirm: bool = True


class PipelineProfileIn(BaseModel):
    profile: str = Field(pattern="^(conda|singularity|docker|local)$")


class MountIn(BaseModel):
    kind: str
    ref: str
    project_id: str = ""
    mounted: bool | None = None
    base: bool | None = None


class OrganiseIn(BaseModel):
    kind: str
    project_id: str = ""


class McpServerIn(BaseModel):
    name: str = Field(default="", max_length=80)
    url: str = Field(min_length=8, max_length=400)
    key: str = Field(default="", max_length=600)  # kept on this computer only; never returned in full
    header: str = Field(default="Authorization", max_length=60)
    note: str = Field(default="", max_length=300)
    preset_id: str | None = Field(default=None, max_length=40)


class McpEnabledIn(BaseModel):
    enabled: bool


class PluginSwitchIn(BaseModel):
    enabled: bool


class PluginSettingsIn(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)


class CommunityKeyIn(BaseModel):
    key: str = Field(default="", max_length=400)


class DetectMissingIn(BaseModel):
    text: str = Field(default="", max_length=20000)


class ExtractorRunIn(BaseModel):
    paper_ids: list[str] = Field(default_factory=list, max_length=100)
    documents: list[dict[str, Any]] = Field(default_factory=list, max_length=100)
    columns: list[dict[str, str]] = Field(default_factory=list, max_length=25)
    use_llm: bool = False


class ExtractorExportIn(BaseModel):
    format: str = Field(default="xlsx", pattern="^(csv|xlsx)$")
    columns: list[dict[str, str]] = Field(default_factory=list)
    rows: list[dict[str, Any]] = Field(default_factory=list)


class EvalBenchRunIn(BaseModel):
    item_ids: list[str] = Field(default_factory=list, max_length=20)


class Eval1StartIn(BaseModel):
    preset: str = Field(default="quick10", max_length=32)
    categories: list[str] = Field(default_factory=list, max_length=20)
    max_per_category: int | None = Field(default=None, ge=1, le=50)
    limit: int | None = Field(default=None, ge=1, le=433)
    instance_ids: list[int] = Field(default_factory=list, max_length=433)
    execution_mode: str = Field(default="direct", max_length=16)
    concurrency: int = Field(default=3, ge=1, le=12)
    resume_run_id: str = Field(default="", max_length=40)


class ConnectorCallIn(BaseModel):
    params: dict[str, Any] = Field(default_factory=dict)


class ConnectorRouteIn(BaseModel):
    query: str = ""


@router.get("/api/sites")
def list_sites(q: str = "", kind: str = ""):
    """The directory of important websites with how much each is used, and the sites the agent keeps using that are not in it yet."""
    from biomni_ui.store import sites

    return {"sites": sites.listing(q, kind), "suggestions": sites.suggestions() if not q and not kind else [], "kinds": list(sites.KINDS)}


@router.post("/api/sites")
def add_site(body: SiteIn):
    from biomni_ui.store import sites

    try:
        return sites.add(body.url, body.title, body.note, body.tags, body.kind, body.source_task, body.source_prompt, added_by="user")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.put("/api/sites/{site_id}")
def update_site(site_id: str, body: SitePatch):
    from biomni_ui.store import sites

    try:
        found = sites.update(site_id, **body.model_dump())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if found is None:
        raise HTTPException(status_code=404, detail="No such site")
    return found


@router.delete("/api/sites/{site_id}")
def delete_site(site_id: str):
    from biomni_ui.store import sites, trash

    site = sites.get(site_id)
    if site is None or not sites.delete(site_id):
        raise HTTPException(status_code=404, detail="No such site")
    trash.put("site", site.get("title") or site["host"], site["url"], {k: site.get(k) for k in ("url", "title", "note", "tags", "kind", "source_task", "source_prompt", "added_by")})
    from biomni_ui.store import project_links

    project_links.forget("site", site_id)
    return {"ok": True}


@router.post("/api/sites/{site_id}/open")
def open_site(site_id: str):
    """The user opened a site from the directory: counted as a use of it."""
    from biomni_ui.store import capabilities as _use, kb as _kb, sites

    s = sites.get(site_id)
    if s is None:
        raise HTTPException(status_code=404, detail="No such site")
    _use.record_user_open(_kb.site_item(site_id))
    return {"url": s["url"]}


@router.get("/api/local-apps")
def list_local_apps(project_id: str = "quick", scan: bool = False):
    """The apps on this computer, with whether each is mounted on the project. `scan` looks at the computer again first."""
    from biomni_ui.store import local_apps

    found = local_apps.refresh() if scan else None
    return {"apps": local_apps.listing(project_id), "scan": found, "supported": os.name == "nt"}


@router.post("/api/local-apps")
def add_local_app(body: LocalAppIn):
    from biomni_ui.store import local_apps

    try:
        return local_apps.add(body.name, body.path, body.args)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.delete("/api/local-apps/{app_id}")
def delete_local_app(app_id: str):
    from biomni_ui.store import local_apps

    if not local_apps.delete(app_id):
        raise HTTPException(status_code=404, detail="No such app")
    return {"ok": True}


@router.put("/api/local-apps/{app_id}/mount")
def mount_local_app(app_id: str, body: LocalAppMount):
    from biomni_ui.store import local_apps

    if not local_apps.mount(body.project_id, app_id, body.on):
        raise HTTPException(status_code=404, detail="No such app")
    return {"ok": True, "apps": local_apps.listing(body.project_id)}


@router.post("/api/local-apps/command")
def local_app_command(body: LocalAppCommand):
    """Carry out a command in words on the apps mounted on the project, for real: for example “打开酷我音乐放首周杰伦的歌”."""
    from biomni_ui.store import capabilities, local_apps

    result = local_apps.command(body.text, body.project_id)
    if result.get("app"):
        capabilities.record_call("user-" + time.strftime("%Y%m%d"), f"local_app:{result['app']}", {}, "" if result["ok"] else "Error", 0.0, failed=not result["ok"])
    return {**result, "apps": local_apps.listing(body.project_id)}


@router.get("/api/jobs")
def list_jobs(conversation_id: str | None = None):
    from biomni_ui.automation import jobs  # background jobs: one shell command in a conversation's folder, behind the action rules

    return {"jobs": jobs.listing(conversation_id)}


@router.post("/api/jobs")
def start_job(body: JobIn):
    srv = _srv()
    from biomni_ui.automation import jobs, remote

    folder = srv._session_folder(body.conversation_id)
    host = None
    if body.host_id:
        host = remote.get_host(body.host_id)
        if host is None:
            raise HTTPException(status_code=404, detail="No such remote host")
    try:
        return jobs.start(body.command, folder, title=body.title, conversation_id=body.conversation_id, host=host)
    except jobs.Refused as e:
        raise HTTPException(status_code=403, detail=str(e))
    except (ValueError, RuntimeError) as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/api/remote-hosts")
def list_remote_hosts():
    from biomni_ui.automation import remote

    return {"hosts": remote.list_hosts()}


@router.post("/api/remote-hosts")
def add_remote_host(body: RemoteHostIn):
    from biomni_ui.automation import remote

    try:
        remote.save_host(body.model_dump())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"hosts": remote.list_hosts()}


@router.delete("/api/remote-hosts/{host_id}")
def delete_remote_host(host_id: str):
    from biomni_ui.automation import remote

    if not remote.delete_host(host_id):
        raise HTTPException(status_code=404, detail="No such remote host")
    return {"hosts": remote.list_hosts()}


@router.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    from biomni_ui.automation import jobs

    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="No such job")
    return job


@router.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: str):
    from biomni_ui.automation import jobs

    job = jobs.cancel(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="No such job")
    return job


@router.post("/api/slurm/jobs")
def submit_slurm_job(body: SlurmJobIn):
    """P2-5: hand a command to Slurm on a remote host and let go; follow it with /refresh, bring the results back with /fetch."""
    srv = _srv()
    from biomni_ui.automation import remote, slurm

    host = remote.get_host(body.host_id)
    if host is None:
        raise HTTPException(status_code=404, detail="No such remote host")
    return _slurm_call(slurm.submit, host, body.command, srv._session_folder(body.conversation_id), body.title, body.conversation_id, name=body.name,
                       partition=body.partition, time_limit=body.time, cpus=body.cpus, mem=body.mem, gpus=body.gpus)


@router.post("/api/jobs/{job_id}/refresh")
def refresh_slurm_job(job_id: str, force: bool = False):
    srv = _srv()
    from biomni_ui.automation import slurm

    return _slurm_call(slurm.refresh, job_id, force)


@router.get("/api/jobs/{job_id}/remote-log")
def slurm_job_log(job_id: str, lines: int = 200):
    srv = _srv()
    from biomni_ui.automation import slurm

    return {"log": _slurm_call(slurm.tail_log, job_id, lines)}


@router.post("/api/jobs/{job_id}/fetch")
def fetch_slurm_results(job_id: str):
    srv = _srv()
    from biomni_ui.automation import slurm

    return _slurm_call(slurm.fetch_results, job_id)


@router.get("/api/remote-hosts/{host_id}/slurm")
def probe_slurm_host(host_id: str):
    """Does the host have Slurm, and which partitions does it offer."""
    from biomni_ui.automation import remote, slurm

    host = remote.get_host(host_id)
    if host is None:
        raise HTTPException(status_code=404, detail="No such remote host")
    return slurm.probe(host)


@router.get("/api/connectors")
def get_connectors():
    from biomni_ui.store import connectors

    return {"connectors": connectors.listing()}


@router.put("/api/connectors/{group_id}")
def put_connector(group_id: str, body: ConnectorIn):
    from biomni_ui.store import connectors

    if not connectors.set_enabled(group_id, body.enabled):
        raise HTTPException(status_code=404, detail="No such database connector")
    return {"connectors": connectors.listing()}


@router.put("/api/connectors/{group_id}/always")
def put_connector_always(group_id: str, body: ConnectorAlwaysIn):
    """Allow one database in every task, automatic ones included (a standing grant, the user's own choice in Settings)."""
    from biomni_ui.store import connectors

    if not connectors.set_always(group_id, body.allowed):
        raise HTTPException(status_code=404, detail="No such database connector")
    return {"connectors": connectors.listing()}


@router.get("/api/compute/notebooks")
def compute_notebooks(project_id: str = ""):
    """The computer's load and the running notebook kernels (the persistent Python and R sessions), for the Compute page."""
    srv = _srv()
    from biomni_ui.tools import compute_status

    return compute_status.summary(project_id, _kernel_titles())


@router.post("/api/compute/notebooks/{pid}/stop")
def compute_notebook_stop(pid: int):
    """Stop one kernel; the conversation's next code step starts a fresh one (its variables are lost)."""
    from biomni_ui.tools import compute_status

    if not compute_status.stop(pid):
        raise HTTPException(status_code=404, detail="No such kernel")
    return {"ok": True}


@router.get("/api/compute/hosts")
def compute_hosts_list():
    from biomni_ui.core import compute_hosts

    return {"items": compute_hosts.list_hosts()}


@router.post("/api/compute/hosts")
def compute_hosts_add(body: ComputeHostIn):
    from biomni_ui.core import compute_hosts

    try:
        return compute_hosts.add_host(body.name, body.host, body.user, body.port)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.delete("/api/compute/hosts/{host_id}")
def compute_hosts_remove(host_id: str):
    from biomni_ui.core import compute_hosts

    try:
        compute_hosts.remove_host(host_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such host.")
    return {"ok": True}


@router.post("/api/compute/hosts/{host_id}/test")
def compute_hosts_test(host_id: str):
    """Connects with ssh and runs a single echo. Nothing is run on the host otherwise."""
    from biomni_ui.core import compute_hosts

    try:
        return compute_hosts.test_host(host_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such host.")


@router.get("/api/resources")
def resources():
    """Everything the agent can use: tools (by module), datasets in the data lake, and software libraries."""
    srv = _srv()
    if not srv.manager.agent_ready:
        return {"ready": False, "tools": [], "data": [], "libraries": []}
    agent = srv.manager.agent()
    tools = [
        {"name": t.get("name", ""), "description": (t.get("description") or "").strip()[:300], "module": str(t.get("module") or "")}
        for t in srv._agent_tools(agent)
    ]
    if not tools:  # the built-in agent has no tool list of its own: the specialist functions it finds with find_tools and runs with run_tool are the tools to show
        from biomni_ui.tools import biomni_tools

        tools = [{"name": t["name"], "description": " ".join(str(t.get("description") or "").split())[:300], "module": str(t.get("import") or ""), "status": str(t.get("status") or "available")} for t in biomni_tools.catalog()]
    try:  # static check of every stock tool (cached for a day): can it run here, and if not, why
        health = {r["name"]: r for r in srv.tool_health.load(srv.ROOT / "ui_data" / "tool_health.json")}
    except Exception:
        health = {}
    for t in tools:
        h = health.get(t["name"])
        t["status"] = h["status"] if h else (t.get("status") or "available")  # tools we added ourselves were run against the real services
        t["note"] = "; ".join(([f"missing: {', '.join(h['missing'])}"] if h and h["missing"] else []) + (h["needs"] if h else []))
    summary = srv.tool_health.summary([{"status": t["status"]} for t in tools])
    data = [{"name": k, "description": (v or "").strip()[:300]} for k, v in dict(getattr(agent, "data_lake_dict", {}) or {}).items()]
    aliases = {"biopython": "bio", "scikit-learn": "sklearn", "scikit-bio": "skbio", "pyyaml": "yaml", "pillow": "pil", "opencv-python": "cv2", "python-docx": "docx", "python-pptx": "pptx"}

    def package_stats(name: str):
        from biomni_ui.store import capabilities

        low = name.lower()
        try:
            return capabilities.summary("package", names=sorted({low, low.replace("-", "_"), aliases.get(low, low), name}))
        except Exception:  # noqa: BLE001 - the record is an aid
            return None

    libs = [{"name": k, "description": (v or "").strip()[:300], "stats": package_stats(k)} for k, v in dict(getattr(agent, "library_content_dict", {}) or {}).items()]
    from biomni_ui.store import availability

    try:  # whether each is really on this computer: without it a missing program looked like an installed one
        found = {r["name"]: r for r in availability.rows()}
    except Exception as e:  # noqa: BLE001 - the page then says it could not check
        print(f"software check failed: {type(e).__name__}: {e}")
        found = {}
    for row in (*libs, *data):
        got = found.get(row["name"])
        if got:
            row.update({k: got[k] for k in ("kind", "installed", "method", "url", "platform")})
    return {"ready": True, "tools": tools, "data": data, "libraries": libs, "tool_summary": summary, "checked": bool(found)}


@router.post("/api/resources/preview")
def preview_software(body: SoftwareIn):
    """What installing one missing package or data file would do. Nothing is installed."""
    from biomni_ui.store import availability

    try:
        return availability.preview(body.name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"The check did not finish ({type(e).__name__}).") from e


@router.post("/api/resources/install")
def install_software(body: SoftwareIn):
    """Install one missing package or data file, because the researcher pressed the button. One at a time."""
    srv = _srv()
    from biomni_ui.store import availability

    if srv.manager.busy:
        raise HTTPException(status_code=409, detail="A task is running. Install after it finishes.")
    try:
        return availability.install(body.name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e


@router.post("/api/resources/install-batch")
def install_software_batch(body: SoftwareBatchIn):
    """One-click single or multi-select batch install of missing Python/R/data items with mirror & uv acceleration."""
    srv = _srv()
    from biomni_ui.store import availability

    if srv.manager.busy:
        raise HTTPException(status_code=409, detail="A task is running. Install after it finishes.")
    try:
        return availability.install_batch(body.names, mirror=body.mirror)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e


@router.get("/api/resources/install")
def software_install_status():
    from biomni_ui.store import availability

    return availability.status()


@router.get("/api/pipelines/env")
def pipelines_environment():
    """Can a Nextflow pipeline run here and what is missing (WSL on Windows, Java, Nextflow, the ways to get a pipeline's tools), plus the way the person chose."""
    from biomni_ui.tools import pipelines_env, pipelines_setup

    env = pipelines_env.check()
    acts = [{k: v for k, v in a.items() if k != "steps"} for a in pipelines_setup.actions(env)]
    return {**env, "profile": pipelines_env.chosen_profile(), "actions": acts, "setup_jobs": pipelines_setup.status(), "default_folder": pipelines_setup.DEFAULT_FOLDER}


@router.post("/api/pipelines/setup/{action_id}")
def run_pipeline_setup(action_id: str, body: PipelineSetupIn):
    """Run one install step of the Pipelines page in the background (the commands were shown and confirmed in the page)."""
    from biomni_ui.tools import pipelines_env, pipelines_setup

    try:
        return pipelines_setup.start(action_id, pipelines_env.check(), body.confirm, body.second_confirm, body.folder)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/api/optional")
def optional_listing():
    """The optional packages and programs of the open-source Biomni that this Windows version does not ship, for the person to choose from (biomni_ui/store/optional_packages.py)."""
    from biomni_ui.store import optional_packages

    return optional_packages.listing()


@router.post("/api/optional/preview")
def optional_preview(body: OptionalIds):
    from biomni_ui.store import optional_packages

    try:
        return optional_packages.preview(body.ids, mirror=body.mirror)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/api/optional/install")
def optional_install(body: OptionalIds):
    from biomni_ui.store import optional_packages

    try:
        return optional_packages.install(body.ids, body.confirm, mirror=body.mirror)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/api/optional/packs/install")
def optional_pack_install(body: OptionalPackIn):
    from biomni_ui.store import optional_packages

    try:
        return optional_packages.install_pack(body.pack_id, body.confirm, mirror=body.mirror)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/api/optional/folders")
def optional_folder(body: OptionalFolder):
    from biomni_ui.store import optional_packages

    try:
        return {"folders": optional_packages.mount_folder(body.path, body.add)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/api/optional/bootstrap")
def optional_bootstrap_get():
    from biomni_ui.store import optional_packages

    return optional_packages.bootstrap_status()


@router.put("/api/optional/bootstrap")
def optional_bootstrap_put(body: OptionalBootstrapIn):
    from biomni_ui.store import optional_packages

    return optional_packages.set_bootstrap_enabled(body.enabled)


@router.post("/api/optional/cli/install")
def optional_cli_install(body: OptionalCliInstallIn):
    from biomni_ui.store import optional_packages

    try:
        return optional_packages.install_cli_tool(body.tool_id, confirmed=body.confirm)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/api/pipelines/setup")
def pipeline_setup_status():
    from biomni_ui.tools import pipelines_setup

    return pipelines_setup.status()


@router.put("/api/pipelines/profile")
def set_pipeline_profile(body: PipelineProfileIn):
    from biomni_ui.tools import pipelines_env

    pipelines_env.choose_profile(body.profile)
    return {"profile": body.profile}


@router.get("/api/mounts")
def get_mounts(project_id: str = ""):
    """What a project works with, by kind: skills, MCP servers, database connectors, local apps, datasets and the agent's own tools (in groups). Each carries `base` (on every project
    unless it is taken off), `mounted` (on this project), a `category` where there is one, and `stats` (its track record: calls, how often it worked, how fast, its score)."""
    srv = _srv()
    from biomni_ui.agent import tool_groups
    from biomni_ui.store import capabilities, connectors, local_apps, mounts
    from biomni_ui.tools import mcp_client

    pid = project_id or "quick"
    state = mounts.state(pid)

    def flags(kind: str, ref: str) -> dict:
        s = state.get(f"{kind}:{ref}") or {}
        base = bool(s.get("base", mounts.default_base(kind, ref)))
        return {"base": base, "mounted": bool(s.get("mounted", base))}

    def stats(kind: str, **pick) -> dict | None:
        try:
            return capabilities.summary(kind, **pick)
        except Exception:  # noqa: BLE001 - the record is an aid
            return None

    skill_rows = [{"id": s["id"], "title": s.get("title") or s["id"], "description": s.get("description", ""), "source": s.get("source", ""), "enabled": bool(s.get("enabled", True)),
                   "category": s.get("category") or "", "stats": stats("skill", names=[s["id"]]), **flags("skill", s["id"])} for s in srv.skills.list()]
    mcp_kind = {"biorxiv": "Literature", "wiley": "Literature", "notion": "Notes", "clinical-trials": "Database", "chembl": "Database", "patsnap": "Patents"}
    mcp_twin = {"clinical-trials": "clinicaltrials", "chembl": "chembl"}  # a remote server that the app also has as a built-in database connector
    connector_ids = {c["id"] for c in connectors.listing()}
    mcp_rows = [{"id": s["id"], "name": s.get("name", s["id"]),
                 "note": s.get("note", "") + ("（内置数据库连接器里也有，两者可以并存）" if mcp_twin.get(s["id"]) in connector_ids else ""),
                 "enabled": bool(s.get("enabled")), "category": mcp_kind.get(s["id"], ""), "stats": stats("mcp", prefix=f"{s['id']}/"), **flags("mcp", s["id"])} for s in mcp_client.listing()]
    mcp_names = {m["id"]: m["name"] for m in mcp_rows}
    twin_of = {v: k for k, v in mcp_twin.items()}  # the built-in connector -> the MCP server of the same database
    connector_rows = [{"id": c["id"], "title": c["title"], "tools": len(c["tools"]), "enabled": c["enabled"], "category": c.get("kind") or "",
                       "mcp_twin": mcp_names.get(twin_of.get(c["id"], ""), ""),
                       "stats": stats("tool", names=list(c["tools"])) or stats("database", names=list(c["tools"])), **flags("connector", c["id"])} for c in connectors.listing()]
    app_rows = [{"id": a["id"], "name": a["name"], "kind": a.get("kind", ""), "category": a.get("kind", ""), "base": a.get("base", False), "mounted": a["mounted"], "uses": a.get("uses", 0),
                 "stats": stats("app", names=[f"local:{a['id']}"])} for a in local_apps.listing(pid)]
    dataset_rows: list[dict] = []
    from biomni_ui.store import availability

    lake = availability.data_folder()
    lake_catalog: dict[str, Any] = {}
    if srv.manager.agent_ready:  # prefer the live agent catalogue when ready
        lake_catalog = dict(getattr(srv.manager.agent(), "data_lake_dict", {}) or {})
    if not lake_catalog:
        try:
            from biomni.env_desc import data_lake_dict

            lake_catalog = dict(data_lake_dict or {})
        except Exception:  # noqa: BLE001
            lake_catalog = {}
    for name, desc in lake_catalog.items():
        ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        dataset_rows.append({"id": name, "title": name, "description": " ".join(str(desc or "").split())[:300], "category": ext, "missing": not (lake / name).exists(),
                             "stats": stats("dataset", names=[name]), **flags("dataset", name)})
    from biomni_ui.agent import native_agent

    tool_names = [str(t.get("name") or "") for t in [*native_agent.ALL_TOOLS, *native_agent.SEARCH_FUNCS]]
    tool_rows = []
    for g in tool_groups.GROUPS:
        member = sorted(set(tool_groups.members(g["id"], tool_names)) | {t for t in g["tools"] if not t.endswith("*")})
        tool_rows.append({"id": g["id"], "title": g["title"], "description": g["description"], "category": g["category"], "protected": g["protected"], "tools": member,
                          "stats": stats("tool", names=member), **flags("tool", g["id"])})
    return {"project_id": pid, "skills": skill_rows, "mcp": mcp_rows, "connectors": connector_rows, "apps": app_rows, "datasets": dataset_rows, "tools": tool_rows,
            "auto_mount": mounts.auto_enabled()}


@router.put("/api/mounts")
def put_mount(body: MountIn):
    """Change one resource: `base` makes it a base resource (every project) or an optional one; `mounted` mounts it on, or takes it off, the project."""
    srv = _srv()
    from biomni_ui.store import local_apps, mounts

    if body.kind not in mounts.KINDS:
        raise HTTPException(status_code=400, detail="Unknown kind")
    if body.base is not None:
        mounts.set_base(body.kind, body.ref, body.base)
    if body.mounted is not None:
        if body.kind == "app":
            if not local_apps.mount(body.project_id, body.ref, body.mounted):
                raise HTTPException(status_code=404, detail="No such app")
        else:
            mounts.set_mount(body.project_id, body.kind, body.ref, body.mounted)
    return srv.get_mounts(body.project_id)


@router.get("/api/mounts/detail")
def mount_detail(kind: str, ref: str, project_id: str = ""):
    """One resource in full, the same shape for every kind: what it is (`fields`), what is in it (`items`: a group's tools, an MCP server's tools), the long text if it has
    one (`body`: a skill's steps) and whether it can be edited."""
    srv = _srv()
    from biomni_ui.agent import tool_groups
    from biomni_ui.store import connectors, local_apps, mounts
    from biomni_ui.tools import mcp_client

    if kind not in mounts.KINDS:
        raise HTTPException(status_code=400, detail="Unknown kind")
    row = next((r for r in (srv.get_mounts(project_id).get({"skill": "skills", "mcp": "mcp", "connector": "connectors", "app": "apps", "dataset": "datasets", "tool": "tools"}[kind]) or []) if r["id"] == ref), None)
    if row is None:
        raise HTTPException(status_code=404, detail="No such resource")
    title = str(row.get("title") or row.get("name") or ref)
    detail: dict = {"kind": kind, "id": ref, "title": title, "description": str(row.get("description") or row.get("text") or row.get("note") or ""), "category": str(row.get("category") or ""),
                    "source": "", "fields": [], "items": [], "items_note": "", "body": "", "editable": False,
                    "base": bool(row.get("base")), "mounted": bool(row.get("mounted")), "stats": row.get("stats")}
    fields: list[dict] = detail["fields"]
    descriptions = _tool_descriptions() if kind in ("connector", "tool") else {}

    if kind == "skill":
        s = srv.skills.get(ref) or {}
        detail["source"] = str(s.get("source") or "")
        detail["editable"] = s.get("source") == "mine"
        detail["body"] = str(s.get("body") or "")
        for label, key in (("When to use", "when_to_use"), ("Not for", "avoid"), ("Main dependencies", "uses"), ("Upstream / downstream", "chain")):
            if s.get(key):
                fields.append({"label": label, "value": str(s[key])})
    elif kind == "connector":
        group = next((g for g in connectors.GROUPS if g["id"] == ref), None) or {"tools": []}
        detail["items"] = [{"name": n, "text": descriptions.get(n, "")} for n in group["tools"]]
        fields.append({"label": "Switched on", "value": "yes" if row.get("enabled") else "no"})
        if row.get("mcp_twin"):
            fields.append({"label": "Also connected as", "value": f"{row['mcp_twin']} (MCP)"})
    elif kind == "tool":
        detail["items"] = [{"name": n, "text": descriptions.get(n, "")} for n in row.get("tools", [])]
        group = next((g for g in tool_groups.GROUPS if g["id"] == ref), None) or {}
        if group.get("protected"):
            fields.append({"label": "Protected", "value": "the agent cannot work without it"})
    elif kind == "mcp":
        server = next((s for s in mcp_client.listing() if s["id"] == ref), None)
        if server is not None:
            fields.append({"label": "Address", "value": str(server.get("url") or "")})  # the stored address never holds the key
            fields.append({"label": "Switched on", "value": "yes" if server.get("enabled") else "no"})
            if server.get("enabled"):
                full = next((s for s in mcp_client._load() if s.get("id") == ref), server)  # the stored record, with the key a call needs
                try:
                    detail["items"] = [{"name": str(t.get("name") or ""), "text": " ".join(str(t.get("description") or "").split())[:300]} for t in mcp_client.tools_of(full)]
                except Exception as e:  # noqa: BLE001 - the server may be down; the rest of the page still holds
                    detail["items_note"] = f"Could not read the tools: {mcp_client.scrub(str(e), str(full.get('key') or ''))[:160]}"
            else:
                detail["items_note"] = "Switch the connection on to see its tools."
    elif kind == "dataset":
        fields.append({"label": "File type", "value": str(row.get("category") or "")})
        detail["description"] = " ".join(str(dict(getattr(srv.manager.agent(), "data_lake_dict", {}) or {}).get(ref) or "").split()) if srv.manager.agent_ready else detail["description"]
    elif kind == "app":
        app_row = next((a for a in local_apps.listing(project_id or "quick") if a["id"] == ref), None) or {}
        detail["source"] = str(app_row.get("source") or "")
        fields.append({"label": "Path", "value": str(app_row.get("path") or "")})
        fields.append({"label": "Started", "value": f"{app_row.get('uses', 0)}×"})
        if app_row.get("actions"):
            fields.append({"label": "Can do", "value": ", ".join(app_row["actions"])})
    detail["fields"] = [f for f in fields if f["value"]]
    return detail


@router.get("/api/background-jobs")
def list_background_jobs(conversation_id: str = ""):
    """The background jobs of a conversation (or all), newest first, each with the end of its output."""
    srv = _srv()
    rows = srv._jobs_mod.listing(conversation_id or None, 40)
    return {"jobs": [{**{k: j.get(k) for k in ("id", "conversation", "title", "status", "started", "ended", "exit", "log")}, "tail": srv._jobs_mod.tail(j, 600)} for j in rows]}


@router.post("/api/background-jobs/{job_id}/stop")
def stop_background_job(job_id: str):
    srv = _srv()
    if not srv._jobs_mod.stop(job_id):
        raise HTTPException(status_code=404, detail="No such running job")
    return {"ok": True}


@router.post("/api/mounts/organise")
def organise_mounts(body: OrganiseIn):
    """Sort one kind by use: what has been used (and the user's own skills) becomes base, everything else an extension that the agent still reaches on demand. The track record
    decides, so run it when there is one; each flag can be changed back on the mounts page."""
    srv = _srv()
    from biomni_ui.store import mounts

    if body.kind not in ("skill", "dataset", "connector"):
        raise HTTPException(status_code=400, detail="Only skills, datasets and database connectors can be sorted by use")
    rows = srv.get_mounts(body.project_id)[{"skill": "skills", "dataset": "datasets", "connector": "connectors"}[body.kind]]
    used = [r for r in rows if r.get("stats")]
    if not used:
        raise HTTPException(status_code=409, detail="Nothing of this kind has been used yet, so there is nothing to sort by")
    for r in rows:
        keep = bool(r.get("stats")) or r.get("source") == "mine"
        mounts.set_base(body.kind, r["id"], keep)
    return srv.get_mounts(body.project_id)


@router.get("/api/mcp")
def get_mcp_servers():
    """The MCP servers the user has connected (no key in full), and the presets they can add."""
    from biomni_ui.tools import mcp_client

    return {"servers": mcp_client.listing(), "presets": mcp_client.presets()}


@router.get("/api/plugins")
def get_plugins():
    """Every plugin (plugins/<id>/plugin.json) with its switch, its last check and what it offers; the manifests that were skipped with the reason."""
    from biomni_ui.skills import plugins

    return plugins.status()


@router.put("/api/plugins/{plugin_id}/settings")
def set_plugin_settings(plugin_id: str, body: PluginSettingsIn):
    """The user's values for a capability plugin's settings (checked against the manifest; unknown keys are refused)."""
    from biomni_ui.skills import plugins

    try:
        plugins.save_plugin_settings(plugin_id, body.values)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such plugin.")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return plugins.status()


@router.put("/api/plugins/{plugin_id}/enabled")
def set_plugin_enabled(plugin_id: str, body: PluginSwitchIn):
    from biomni_ui.skills import plugins

    try:
        return plugins.set_enabled(plugin_id, body.enabled)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such plugin.")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/api/plugins/{plugin_id}/check")
def check_plugin(plugin_id: str):
    """Run one plugin's check now (a small, known call for a database; a server test for MCP). Only when the user asks."""
    from biomni_ui.skills import plugins

    try:
        return {"check": plugins.check(plugin_id), "plugins": plugins.status()["plugins"]}
    except KeyError:
        raise HTTPException(status_code=404, detail="No such plugin.")


@router.get("/api/community/connectors")
def community_connectors_listing():
    """Remote connectors the vendors publish (community_connectors.json), checked on the vendor's own page."""
    from biomni_ui.skills import community_connectors

    return community_connectors.listing()


@router.post("/api/community/connectors/{entry_id}/add")
def add_community_connector(entry_id: str):
    """One click: add the connector to the MCP list and try it. It is switched on when its server answers; when the server asks for a
    key, the reply says so and the page asks for it once (see the connect route)."""
    from biomni_ui.skills import community_connectors

    try:
        added = community_connectors.add(entry_id)
        return {**added, **community_connectors.connect(entry_id)}
    except KeyError:
        raise HTTPException(status_code=404, detail="No such community connector.")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/api/community/connectors/{entry_id}/connect")
def connect_community_connector(entry_id: str, body: CommunityKeyIn):
    """Connect an added connector, with the key the server asked for (saved encrypted on this computer; never shown again)."""
    from biomni_ui.skills import community_connectors

    try:
        return community_connectors.connect(entry_id, body.key)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such community connector.")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/api/mcp")
def add_mcp_server(body: McpServerIn):
    from biomni_ui.tools import mcp_client

    try:
        return mcp_client.add(body.name, body.url, body.key, body.header, body.note, body.preset_id)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@router.put("/api/mcp/{server_id}/enabled")
def set_mcp_enabled(server_id: str, body: McpEnabledIn):
    from biomni_ui.tools import mcp_client

    if not mcp_client.set_enabled(server_id, body.enabled):
        raise HTTPException(status_code=404, detail="No such server")
    return {"servers": mcp_client.listing()}


@router.delete("/api/mcp/{server_id}")
def delete_mcp_server(server_id: str):
    from biomni_ui.tools import mcp_client

    if not mcp_client.remove(server_id):
        raise HTTPException(status_code=404, detail="No such server")
    return {"servers": mcp_client.listing()}


@router.post("/api/mcp/{server_id}/test")
def test_mcp_server(server_id: str):
    """Connect to the server and list its tools, to check the address and the key."""
    from biomni_ui.tools import mcp_client

    try:
        return mcp_client.test_server(server_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Could not connect: {type(e).__name__}: {str(e)[:200]}") from e


@router.get("/api/code-review/log")
def get_code_review_log(limit: int = Query(default=100, ge=1, le=500)):
    """The recent decisions of the risk review of code before it runs (newest first). Read-only."""
    from biomni_ui.agent import code_review

    return code_review.recent(limit)


@router.get("/api/tools/catalog")
def get_tool_catalog(q: str = Query(default="", max_length=120), status: str = Query(default="", max_length=30), limit: int = Query(default=60, ge=1, le=200),
                     offset: int = Query(default=0, ge=0)):
    """A page of the specialist tool catalogue: name, module, short description, how many arguments, and whether it can run on this machine."""
    from biomni_ui.tools import biomni_tools

    rows = biomni_tools.catalog()
    words = [w for w in q.lower().split() if w]
    counts: dict[str, int] = {}
    for t in rows:
        counts[t["status"]] = counts.get(t["status"], 0) + 1
    picked = [t for t in rows if (not status or t["status"] == status) and all(w in (t["name"] + " " + t["description"]).lower() for w in words)]
    page = [{"name": t["name"], "module": t["import"], "description": t["description"][:240], "status": t["status"],
             "required": len(t["required"]), "optional": len(t["optional"])} for t in picked[offset: offset + limit]]
    return {"total": len(rows), "matched": len(picked), "statuses": counts, "tools": page}


@router.get("/api/tools/schema")
def get_tool_schema(name: str = Query(min_length=1, max_length=200)):
    """One tool's arguments as a JSON Schema, its full description, and what it returns."""
    from biomni_ui.tools import biomni_tools, registry

    entry = next((t for t in biomni_tools.catalog() if t["name"] == name), None)
    if entry is None:
        raise HTTPException(status_code=404, detail="This tool does not exist")
    return {"name": entry["name"], "module": entry["import"], "status": entry["status"], "description": entry["description"],
            "arguments": registry.schema_for(entry), "returns": registry.OUTPUT_SCHEMA}


@router.get("/api/eval/runs")
def list_eval_runs():
    """The saved evaluation runs (newest first) with their summary numbers. Nothing here starts a model call."""
    from biomni_ui.tools import evalbench, regression

    return {"runs": [r for r in (regression.run_summary(p) for p in regression.run_files(evalbench.RESULTS)) if r]}


@router.get("/api/eval/compare")
def compare_eval_runs(before: str = Query(min_length=1, max_length=120), after: str = Query(min_length=1, max_length=120)):
    """Two saved runs side by side: each metric, the questions that got worse, and the list of regressions."""
    from biomni_ui.tools import evalbench, regression

    b, a = regression.load_run(evalbench.RESULTS, before), regression.load_run(evalbench.RESULTS, after)
    if b is None or a is None:
        raise HTTPException(status_code=404, detail="One of these runs does not exist")
    return regression.compare(b, a)


@router.get("/api/tooluniverse")
def get_tooluniverse_status():
    """The ToolUniverse collection this app uses: installed version, number of tools, and the largest families."""
    from biomni_ui.tools import tooluniverse_gateway

    try:
        return tooluniverse_gateway.status()
    except Exception as e:  # shown as a message on the page, not as a failure of the page
        return {"version": "unknown", "count": 0, "families": [], "error": f"{type(e).__name__}: {str(e)[:160]}"}


@router.get("/api/tooluniverse/tools")
def list_tooluniverse_tools(q: str = Query(default="", max_length=200), offset: int = Query(default=0, ge=0), limit: int = Query(default=50, ge=1, le=100)):
    """A page of the ToolUniverse tools (name, short description, required arguments), filtered by the keywords. Shown on the Resources page."""
    from biomni_ui.tools import tooluniverse_gateway

    try:
        return tooluniverse_gateway.catalogue(q, offset, limit)
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"ToolUniverse could not be read: {type(e).__name__}: {str(e)[:160]}") from e


@router.get("/api/tooluniverse/search")
def search_tooluniverse(q: str = Query(default="", max_length=200), limit: int = Query(default=10, ge=1, le=50)):
    """Find ToolUniverse tools by keywords (the same search the agent uses)."""
    from biomni_ui.tools import tooluniverse_gateway

    return {"text": tooluniverse_gateway.tooluniverse_search(q, limit)}


@router.post("/api/optional/detect-missing")
def detect_missing_pack_api(body: DetectMissingIn):
    from biomni_ui.store import optional_packages

    return {"match": optional_packages.detect_missing_pack(body.text)}


@router.get("/api/extractor/presets")
def get_extractor_presets():
    from biomni_ui.papers import extractor

    return {"presets": extractor.PRESETS}


@router.post("/api/extractor/run")
def run_extractor_api(body: ExtractorRunIn):
    srv = _srv()
    from biomni_ui.papers import extractor

    docs: list[dict[str, Any]] = list(body.documents or [])
    if body.paper_ids:
        from biomni_ui.papers import papers as paper_store

        for pid in body.paper_ids:
            try:
                p = paper_store.get(pid)
            except Exception:
                p = None
            if not p:
                continue
            text = str(p.get("full_text") or p.get("abstract") or p.get("notes") or "")
            docs.append(
                {
                    "source_id": p.get("pmid") or p.get("doi") or p.get("id") or pid,
                    "title": p.get("title") or pid,
                    "year": str(p.get("year") or ""),
                    "text": text,
                }
            )
    if not docs:
        raise HTTPException(status_code=400, detail="Select at least one paper or paste source text.")
    llm = None
    if body.use_llm:
        try:
            llm = srv._llm()
        except Exception:
            llm = None
    try:
        return extractor.extract_dataset(docs, body.columns, llm=llm)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/api/extractor/export")
def export_extractor_api(body: ExtractorExportIn):
    from biomni_ui.papers import extractor

    if body.format == "csv":
        data = extractor.export_csv_bytes(body.columns, body.rows)
        return Response(
            content=data,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="extracted_literature_dataset.csv"'},
        )
    data = extractor.export_xlsx_bytes(body.columns, body.rows)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="extracted_literature_dataset.xlsx"'},
    )


@router.post("/api/packages/quick-install")
def quick_install_package_api(body: QuickInstallIn):
    from biomni_ui.core import installer

    try:
        return installer.start_quick_install(body.package, mirror=body.mirror)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/api/packages/quick-install/{job_id}")
def get_quick_install_package_api(job_id: str):
    from biomni_ui.core import installer

    try:
        return installer.get_quick_install(job_id)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.get("/api/custom-tools")
def list_custom_tools_api():
    from biomni_ui.skills import self_author

    return {"tools": self_author.list_custom_tools()}


@router.delete("/api/custom-tools/{name}")
def delete_custom_tool_api(name: str):
    from biomni_ui.skills import self_author

    if not self_author.delete_custom_tool(name):
        raise HTTPException(status_code=404, detail=f"Custom tool not found: {name}")
    return {"ok": True, "deleted": name}


@router.get("/api/evalbench/suite")
def get_evalbench_suite():
    from biomni_ui.eval import evalbench_lite

    return {"suite": evalbench_lite.SUITE}


@router.get("/api/evalbench/runs")
def get_evalbench_runs():
    from biomni_ui.eval import evalbench_lite

    return {"runs": evalbench_lite.load_runs()}


@router.post("/api/evalbench/run")
def run_evalbench_api(body: EvalBenchRunIn):
    srv = _srv()
    from biomni_ui.eval import evalbench_lite

    entry = srv._active_entry() or {}
    model_label = str(entry.get("name") or entry.get("model") or "active-model")
    try:
        llm = srv._llm()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"No ready model: {e}") from e
    try:
        return evalbench_lite.run_benchmark(
            llm,
            model_label=model_label,
            item_ids=body.item_ids or None,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/api/evalbench/eval1/catalog")
def get_eval1_catalog_api():
    from biomni_ui.eval import biomni_eval1

    try:
        return biomni_eval1.catalog()
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Could not load Biomni-Eval1 catalog: {e}") from e


@router.get("/api/evalbench/eval1/runs")
def list_eval1_runs_api():
    from biomni_ui.eval import biomni_eval1

    return {"runs": biomni_eval1.list_runs()}


@router.get("/api/evalbench/eval1/runs/{run_id}")
def get_eval1_run_api(run_id: str):
    from biomni_ui.eval import biomni_eval1

    try:
        return biomni_eval1.get_run(run_id)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.post("/api/evalbench/eval1/runs/{run_id}/stop")
def stop_eval1_run_api(run_id: str):
    from biomni_ui.eval import biomni_eval1

    return {"ok": biomni_eval1.stop_run(run_id), "run_id": run_id}


@router.post("/api/evalbench/eval1/start")
def start_eval1_api(body: Eval1StartIn):
    srv = _srv()
    from biomni_ui.eval import biomni_eval1

    entry = srv._active_entry() or {}
    model_label = str(entry.get("name") or entry.get("model") or "active-model")
    try:
        srv._llm()  # fail fast if no model configured
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"No ready model: {e}") from e

    mode = "agent" if body.execution_mode == "agent" else "direct"
    eval1_project_id = "quick"
    if mode == "agent":
        proj_name = "Biomni-Eval1 官方评测"
        try:
            existing = next((p for p in srv.store.list_projects() if p.get("name") == proj_name), None)
            if existing:
                eval1_project_id = str(existing["id"])
            else:
                eval1_project_id = str(srv.store.create_project(proj_name)["id"])
        except Exception:
            eval1_project_id = "quick"

    def _eval_one(item: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        run_id = str(ctx.get("run_id") or "")
        stop_ev = ctx.get("stop_ev")
        if mode == "agent":
            import uuid as _uuid

            conv_id = f"e1_{item['instance_id']}_{_uuid.uuid4().hex[:6]}"
            title = f"[Eval1 #{item['instance_id']}] {item['task_name']}"
            srv.store.create_conversation(conv_id, eval1_project_id, title)
            prompt_txt = biomni_eval1._prompt_for_mode(item["prompt"], item["task_name"], "agent")
            task = srv.manager.start(
                prompt=prompt_txt,
                conversation_id=conv_id,
                mode="auto",
                effort_override="medium",
                origin="eval1",
            )
            biomni_eval1.register_active_task(run_id, int(item["instance_id"]), item["task_name"], conv_id, task.id)
            deadline = time.time() + 360.0
            while not task.finished:
                if stop_ev is not None and stop_ev.is_set():
                    srv.manager.cancel(task.id)
                    return {
                        "answer": "",
                        "tool_calls": [],
                        "conversation_id": conv_id,
                        "task_id": task.id,
                        "step_count": 0,
                        "errors": [],
                        "error": "stopped",
                    }
                if time.time() > deadline:
                    srv.manager.cancel(task.id)
                    time.sleep(0.5)
                    break
                time.sleep(0.5)

            events = list(task.events)
            ans = ""
            tool_names: list[str] = []
            errors: list[str] = []
            for ev in events:
                et = ev.get("type")
                if et == "answer" and ev.get("text"):
                    ans = str(ev["text"])
                elif et == "tool" and ev.get("tool"):
                    tool_names.append(str(ev["tool"]))
                elif et == "code" and ev.get("language"):
                    tool_names.append(str(ev["language"]))
                elif et == "error":
                    errors.append(str(ev.get("text") or ev.get("error") or "error")[:200])
                elif et == "observation":
                    otxt = str(ev.get("text") or "")
                    if "Error" in otxt or "Traceback" in otxt or "failed:" in otxt or "timed out" in otxt:
                        errors.append(otxt[:160])
            timed_out = time.time() > deadline and not ans
            return {
                "answer": ans,
                "tool_calls": tool_names,
                "conversation_id": conv_id,
                "task_id": task.id,
                "step_count": len(tool_names),
                "errors": errors[:8],
                "error": "Timeout after 360s" if timed_out else "",
            }

        llm = srv._llm()
        prompt_txt = biomni_eval1._prompt_for_mode(item["prompt"], item["task_name"], "direct")
        resp = llm.invoke(prompt_txt)
        content = getattr(resp, "content", resp)
        if isinstance(content, list):
            content = "".join(str(x.get("text", x) if isinstance(x, dict) else x) for x in content)
        return {"answer": str(content or ""), "tool_calls": []}

    try:
        return biomni_eval1.start_run(
            preset=body.preset,
            categories=body.categories or None,
            max_per_category=body.max_per_category,
            limit=body.limit,
            instance_ids=body.instance_ids or None,
            execution_mode=mode,
            concurrency=min(body.concurrency or 3, 12),
            model_label=model_label,
            eval_fn=_eval_one,
            resume_run_id=body.resume_run_id or None,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/api/fast-connectors")
def list_fast_connectors_api():
    from biomni_ui.core import http_cache
    from biomni_ui.tools import fast_connectors

    items = fast_connectors.list_connectors()
    domains: dict[str, int] = {}
    for c in items:
        d = str(c.get("domain") or "general")
        domains[d] = domains.get(d, 0) + 1
    return {
        "count": len(items),
        "domains": domains,
        "connectors": items,
        "cache": http_cache.cache_stats(),
    }


@router.post("/api/fast-connectors/{connector_id}/call")
def call_fast_connector_api(connector_id: str, body: ConnectorCallIn):
    from biomni_ui.core import http_cache
    from biomni_ui.tools import fast_connectors

    t0 = time.perf_counter()
    try:
        res = fast_connectors.call_connector(connector_id, body.params or {})
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    return {
        "ok": not (isinstance(res, dict) and bool(res.get("error"))),
        "connector_id": connector_id,
        "elapsed_ms": elapsed_ms,
        "result": res,
        "cache": http_cache.cache_stats(),
    }


@router.post("/api/fast-connectors/route")
def route_connectors_api(body: ConnectorRouteIn):
    from biomni_ui.skills import skill_router

    catalog: list[dict[str, Any]] = []
    try:
        from biomni_ui.skills import skill_catalog

        catalog = skill_catalog.list_skills()
    except Exception:
        catalog = []
    return skill_router.render_routed_context(body.query or "", skill_catalog=catalog)


@router.get("/api/provenance")
def get_provenance_api(conversation_id: str = "", path: str = ""):
    from biomni_ui.store import provenance

    if path.strip():
        rows = provenance.get_by_path(path.strip())
    elif conversation_id.strip():
        rows = provenance.list_for_conversation(conversation_id.strip())
    else:
        rows = []
    return {"count": len(rows), "records": rows}


@router.get("/api/execution-ports")
def list_execution_ports_api():
    from biomni_ui.agent import execution_port
    from biomni_ui.papers import screening

    ports = execution_port.list_execution_ports()
    jev = screening.detect_jev_provider()
    return {
        "ports": ports,
        "jev_provider": {
            "available": bool(jev),
            "provider": jev.get("provider") if isinstance(jev, dict) else None,
            "model": jev.get("model") if isinstance(jev, dict) else None,
            "supported_providers": list(screening.JEV_PROVIDERS.keys()),
        },
    }
