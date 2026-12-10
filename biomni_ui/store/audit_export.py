"""The audit export of one conversation: one zip that holds the whole record, and what is needed to check it and to repeat its code steps.

What the zip holds:
- replay.html: the steps played back in order, with the code, the output and the answer beside each other (one file, opens in a browser, no
  internet needed). It replays what was recorded; it does not run the code again;
- transcript.md: the questions and answers in order, each with its time and status;
- events.jsonl: every event the conversation recorded, one per line, as it was stored (the model calls, the code, the outputs, the tools);
- steps/ and outputs/: each code step as a file, and the output it printed beside it (same name, .txt);
- files/: the result files the steps produced, copied as they were when the export was made;
- manifest.json: the conversation, each task (model, effort, token counts of each model call, the tools used, its steps, its result files),
  and a SHA-256 for every file in the zip;
- replay.py: runs the Python steps again, in order, in an empty folder you choose, and writes a log. Read the steps before you run it;
- README.md: what is in the zip and what can and cannot be repeated.

What cannot be repeated: a model's answer is not produced again, so the code steps are the part that repeats. The manifest lists the files the
questions name (with @), so the same inputs can be put back before replay.py runs. Files outside the workspace, and the app's own data, are not copied.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import time
import zipfile
from pathlib import Path
from typing import Any

from biomni_ui.store import files

SCHEMA = 2  # 2: replay.html added
MENTION = re.compile(r"@([^\s@]{1,200})")
OUTPUT_SHOWN = 20000  # characters of one output that replay.html shows; the full text is in outputs/ and events.jsonl


def _iso(ts: Any) -> str:
    try:
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(float(ts)))
    except (TypeError, ValueError):
        return ""


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _ext(language: str | None) -> str:
    return {"python": "py", "py": "py", "bash": "sh", "shell": "sh", "sh": "sh", "r": "R"}.get((language or "").lower(), "txt")


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")[:80] or "file"


REPLAY = '''"""Run the Python steps of an audit export again, in order, in a folder of your choice.

Usage: python replay.py <empty folder>
Each step runs in its own process, in that folder. The output and the exit code of every step go to replay_log.txt there.
The steps were written by the agent. Read them before you run this, and put the input files the manifest names in the folder first.
"""

import pathlib
import subprocess
import sys

here = pathlib.Path(__file__).resolve().parent
work = pathlib.Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else None
if work is None or (work.exists() and any(work.iterdir())):
    sys.exit("Give an empty folder: python replay.py <empty folder>")
work.mkdir(parents=True, exist_ok=True)
log = []
for step in sorted((here / "steps").glob("*.py")):
    run = subprocess.run([sys.executable, str(step)], cwd=work, capture_output=True, text=True, encoding="utf-8", errors="replace")
    log.append(f"== {step.name}: exit {run.returncode}\\n{run.stdout}{run.stderr}")
(work / "replay_log.txt").write_text("\\n".join(log), encoding="utf-8")
print(f"{len(log)} steps run; see {work / 'replay_log.txt'}")
'''

# The replay page: one file, no outside scripts or styles. The record is in the <script id="data"> block, written as JSON with <, > and &
# escaped, so no text in it can end the block. Every piece of recorded text is put on the page with textContent, never as HTML.
REPLAY_PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Replay</title>
<style>
  body { margin: 0; font: 14px/1.5 system-ui, "Microsoft YaHei", sans-serif; color: #1f2328; background: #faf9f6; }
  header { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; padding: 10px 16px; background: #fff; border-bottom: 1px solid #e5e2d9; }
  header h1 { margin: 0; font-size: 16px; flex: 1 1 240px; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  header .note { font-size: 12px; color: #57606a; }
  button, select { font: inherit; border: 1px solid #d0cdc4; background: #fff; border-radius: 6px; padding: 4px 10px; cursor: pointer; }
  #bar { height: 4px; background: #e5e2d9; }
  #bar i { display: block; height: 100%; width: 0; background: #2563eb; }
  main { display: grid; grid-template-columns: minmax(200px, 300px) 1fr; min-height: calc(100vh - 90px); }
  @media (max-width: 760px) { main { grid-template-columns: 1fr; } }
  #list { overflow: auto; padding: 8px; background: #fff; border-right: 1px solid #e5e2d9; max-height: 40vh; }
  @media (min-width: 761px) { #list { max-height: none; } }
  .row { padding: 5px 8px; border-radius: 6px; cursor: pointer; color: #57606a; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .row:hover { background: #f3f1ec; }
  .row.on { background: #eef4ff; color: #1f2328; font-weight: 600; }
  #detail { padding: 16px 20px; overflow: auto; }
  #detail h2 { font-size: 15px; margin: 4px 0 8px; }
  .meta { font-size: 12px; color: #57606a; margin-bottom: 8px; }
  .tag { display: inline-block; font-size: 12px; padding: 1px 8px; margin: 0 6px 6px 0; border-radius: 4px; background: #eceae3; color: #3d4248; }
  pre { white-space: pre-wrap; word-break: break-word; background: #f3f1ec; border-radius: 8px; padding: 10px 12px; font: 12px/1.5 Consolas, monospace; }
  .answer { white-space: pre-wrap; word-break: break-word; background: #fff; border: 1px solid #e5e2d9; border-radius: 8px; padding: 12px 14px; }
  .files a { display: block; color: #2563eb; }
  .files span { color: #57606a; }
</style>
</head>
<body>
<header>
  <h1 id="title"></h1>
  <span class="note">Replay of the recorded steps. The code is not run again.</span>
  <button id="prev" type="button" title="Previous (left arrow)">&lsaquo;</button>
  <button id="play" type="button" title="Play or pause (space)">Play</button>
  <button id="next" type="button" title="Next (right arrow)">&rsaquo;</button>
  <select id="speed" aria-label="Speed"><option value="2">2x</option><option value="1" selected>1x</option><option value="0.5">0.5x</option></select>
  <span id="pos"></span>
</header>
<div id="bar"><i></i></div>
<main>
  <nav id="list" aria-label="Steps"></nav>
  <section id="detail" aria-live="polite"></section>
</main>
<script id="data" type="application/json">__DATA__</script>
<script>
(function () {
  var data = JSON.parse(document.getElementById("data").textContent);
  var items = data.items || [];
  var cur = 0;
  var timer = null;
  function $(id) { return document.getElementById(id); }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined && text !== null) e.textContent = String(text);
    return e;
  }
  function label(it) {
    if (it.kind === "question") return "Question " + it.task;
    if (it.kind === "model") return "Model call: " + (it.model || "");
    if (it.kind === "code") return "Step " + it.step + ": code";
    if (it.kind === "output") return "Step " + it.step + ": output";
    return "Answer, question " + it.task;
  }
  function tag(box, text) { box.appendChild(el("span", "tag", text)); }
  function detail(it) {
    var box = $("detail");
    box.textContent = "";
    box.appendChild(el("div", "meta", "Question " + it.task + (it.time ? " · " + it.time : "")));
    if (it.kind === "question") {
      box.appendChild(el("h2", "", "Question"));
      box.appendChild(el("pre", "", it.text));
      if (it.status) box.appendChild(el("div", "meta", "Status: " + it.status));
    } else if (it.kind === "model") {
      box.appendChild(el("h2", "", "Model call"));
      tag(box, "model " + (it.model || "-"));
      tag(box, "effort " + (it.effort || "-"));
      tag(box, "input " + (it.input_tokens != null ? it.input_tokens : "-") + " tokens");
      tag(box, "output " + (it.output_tokens != null ? it.output_tokens : "-") + " tokens");
      if (it.reasoning_tokens) tag(box, "reasoning " + it.reasoning_tokens + " tokens");
      if (it.cached_tokens) tag(box, "cached " + it.cached_tokens + " tokens");
      if (it.seconds != null) tag(box, Math.round(it.seconds * 10) / 10 + " s");
    } else if (it.kind === "code") {
      box.appendChild(el("h2", "", "Step " + it.step + ": code (" + (it.language || "text") + ")"));
      box.appendChild(el("pre", "", it.code));
    } else if (it.kind === "output") {
      box.appendChild(el("h2", "", "Step " + it.step + ": output"));
      box.appendChild(el("pre", "", it.text || "(no output)"));
      if (it.artifacts && it.artifacts.length) {
        var files = el("div", "files");
        files.appendChild(el("h2", "", "Result files"));
        it.artifacts.forEach(function (a) {
          if (a.file) {
            var link = el("a", "", a.name);
            link.href = a.file;
            link.target = "_blank";
            link.rel = "noopener";
            files.appendChild(link);
          } else {
            files.appendChild(el("span", "", a.name + " (not copied: " + (a.reason || "outside the workspace") + ")"));
          }
        });
        box.appendChild(files);
      }
    } else {
      box.appendChild(el("h2", "", "Answer"));
      box.appendChild(el("div", "answer", it.text));
    }
  }
  function highlight() {
    var rows = document.querySelectorAll("#list .row");
    for (var i = 0; i < rows.length; i++) rows[i].classList.toggle("on", i === cur);
    if (rows[cur]) rows[cur].scrollIntoView({ block: "nearest" });
  }
  function show(i) {
    if (!items.length) return;
    cur = Math.max(0, Math.min(items.length - 1, i));
    detail(items[cur]);
    highlight();
    $("pos").textContent = (cur + 1) + " / " + items.length;
    document.querySelector("#bar i").style.width = ((cur + 1) / items.length * 100) + "%";
  }
  function speed() { return parseFloat($("speed").value) || 1; }
  function stop() {
    if (timer) clearTimeout(timer);
    timer = null;
    $("play").textContent = "Play";
  }
  function tick() {
    if (cur >= items.length - 1) { stop(); return; }
    show(cur + 1);
    timer = setTimeout(tick, 1400 / speed());
  }
  function play() {
    if (timer) { stop(); return; }
    if (cur >= items.length - 1) show(0);
    $("play").textContent = "Pause";
    timer = setTimeout(tick, 600 / speed());
  }
  $("title").textContent = data.title || "Conversation";
  var list = $("list");
  items.forEach(function (it, i) {
    var row = el("div", "row", label(it));
    row.title = label(it);
    row.addEventListener("click", function () { stop(); show(i); });
    list.appendChild(row);
  });
  $("prev").addEventListener("click", function () { stop(); show(cur - 1); });
  $("next").addEventListener("click", function () { stop(); show(cur + 1); });
  $("play").addEventListener("click", play);
  document.addEventListener("keydown", function (e) {
    if (e.key === "ArrowLeft") { stop(); show(cur - 1); }
    else if (e.key === "ArrowRight") { stop(); show(cur + 1); }
    else if (e.key === " " && e.target === document.body) { e.preventDefault(); play(); }
  });
  show(0);
})();
</script>
</body>
</html>
"""


def _replay_page(title: str, exported: str, items: list[dict[str, Any]]) -> str:
    data = json.dumps({"title": title, "exported": exported, "items": items}, ensure_ascii=False)
    data = data.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    return REPLAY_PAGE.replace("__DATA__", data)


def build(conv: dict[str, Any], roots: list[Path], exported: float | None = None) -> bytes:
    """The zip of one conversation (conv is store.get_conversation's dict: title, tasks, each with its events)."""
    exported = exported or time.time()
    exported_text = _iso(exported)
    entries: dict[str, bytes] = {}
    events_lines: list[str] = []
    transcript: list[str] = [f"# {conv.get('title') or 'Conversation'}", "", f"Exported {exported_text}", ""]
    tasks_out: list[dict[str, Any]] = []
    replay: list[dict[str, Any]] = []
    step_no = 0
    last_stem: str | None = None
    for ti, task in enumerate(conv.get("tasks") or [], start=1):
        evs = task.get("events") or []
        transcript += [f"## {ti}. {task.get('prompt', '')}", "", f"_{_iso(task.get('created'))} · {task.get('status', '')}_", ""]
        replay.append({"kind": "question", "task": ti, "text": task.get("prompt", ""), "time": _iso(task.get("created")), "status": task.get("status")})
        entry: dict[str, Any] = {
            "index": ti, "id": task.get("id"), "prompt": task.get("prompt", ""), "created": _iso(task.get("created")),
            "status": task.get("status"), "named_files": sorted(set(MENTION.findall(task.get("prompt") or ""))),
            "model_calls": [], "tools": [], "steps": [], "result_files": [],
        }
        for ev in evs:
            events_lines.append(json.dumps({"task": task.get("id"), **ev}, ensure_ascii=False))
            kind = ev.get("type")
            if kind == "answer":
                transcript += [str(ev.get("text", "")), ""]
                replay.append({"kind": "answer", "task": ti, "text": str(ev.get("text", ""))})
            elif kind == "llm":
                call = {
                    "seq": ev.get("seq"), "time": _iso(ev.get("ts")), "model": ev.get("model"), "effort": ev.get("effort"),
                    "input_tokens": ev.get("input_tokens"), "output_tokens": ev.get("output_tokens"),
                    "reasoning_tokens": ev.get("reasoning_tokens"), "cached_tokens": ev.get("cached_tokens"), "seconds": ev.get("seconds"),
                }
                entry["model_calls"].append(call)
                replay.append({"kind": "model", "task": ti, **{k: call[k] for k in ("model", "effort", "input_tokens", "output_tokens", "reasoning_tokens", "cached_tokens", "seconds")}})
            elif kind == "tools":
                entry["tools"] = sorted(set(entry["tools"]) | {str(t) for t in (ev.get("tools") or [])})
            elif kind == "code":
                step_no += 1
                stem = f"{step_no:04d}_task{ti:02d}_event{int(ev.get('seq') or 0):04d}"
                ext = _ext(ev.get("language"))
                body = f"# audit step {step_no}: task {task.get('id')}, event {ev.get('seq')}, language {ev.get('language')}\n" + str(ev.get("code", ""))
                name = f"steps/{stem}.{ext}"
                entries[name] = body.encode("utf-8")
                entry["steps"].append({"step": step_no, "file": name, "seq": ev.get("seq"), "language": ev.get("language"), "sha256": _sha(entries[name])})
                last_stem = stem
                replay.append({"kind": "code", "task": ti, "step": step_no, "language": ev.get("language"), "code": str(ev.get("code", ""))})
            elif kind == "observation":
                text = str(ev.get("text", ""))
                if last_stem is not None:
                    entries[f"outputs/{last_stem}.txt"] = text.encode("utf-8")
                shown: list[dict[str, Any]] = []
                for art in ev.get("artifacts") or []:
                    real = files.resolve(str(art.get("path", "")), roots)
                    if real is None:
                        entry["result_files"].append({"name": art.get("name"), "original": art.get("path"), "copied": False,
                                                      "reason": "not in the workspace, or the app's own data"})
                        shown.append({"name": art.get("name"), "file": None, "reason": "outside the workspace"})
                        continue
                    data = real.read_bytes()
                    digest = _sha(data)
                    name = f"files/{digest[:12]}_{_safe(real.name)}"
                    entries[name] = data
                    entry["result_files"].append({"name": real.name, "original": str(real), "copied": True, "file": name,
                                                  "bytes": len(data), "sha256": digest, "step": step_no or None})
                    shown.append({"name": real.name, "file": name})
                replay.append({"kind": "output", "task": ti, "step": step_no, "text": text[:OUTPUT_SHOWN] + ("\n…" if len(text) > OUTPUT_SHOWN else ""),
                               "artifacts": shown})
        transcript.append("")
        tasks_out.append(entry)

    events_text = "\n".join(events_lines) + ("\n" if events_lines else "")
    entries["events.jsonl"] = events_text.encode("utf-8")
    entries["transcript.md"] = "\n".join(transcript).encode("utf-8")
    entries["replay.py"] = REPLAY.encode("utf-8")
    entries["replay.html"] = _replay_page(str(conv.get("title") or "Conversation"), exported_text, replay).encode("utf-8")
    entries["README.md"] = README.encode("utf-8")

    manifest = {
        "schema": SCHEMA,
        "exported": exported_text,
        "conversation": {"id": conv.get("id"), "title": conv.get("title"), "created": _iso(conv.get("created")), "project_id": conv.get("project_id")},
        "tasks": tasks_out,
        "files": {name: {"sha256": _sha(data), "bytes": len(data)} for name, data in sorted(entries.items())},
    }
    entries["manifest.json"] = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(entries):
            z.writestr(name, entries[name])
    return buf.getvalue()


README = """# Audit export of one conversation

- replay.html: the steps in order, with the code, the output and the answer. Open it in a browser. It replays the record; it does not run the code.
- manifest.json: the record. It lists every task with its model, effort and token counts per model call, the tools used, each code step,
  and each result file with its SHA-256. Every file in this zip is listed there with its SHA-256, so a changed file shows.
- transcript.md: the questions and answers in order.
- events.jsonl: every event as it was stored, one JSON object per line.
- steps/ and outputs/: the code the agent ran and the output each step printed (same file names).
- files/: the result files, named by the first 12 characters of their SHA-256.
- replay.py: runs the Python steps again in an empty folder (python replay.py <folder>). Put the named input files in the folder first.

Check a file: compare its SHA-256 (for example with `certutil -hashfile <file> SHA256`) with the value in manifest.json.
A model's answer is not produced again by a replay; only the code steps are.
"""
