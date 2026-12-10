"""Looking into, and operating, any Windows app through UI Automation: the way a screen reader sees it. It is for the apps that have no COM interface of their own (Notepad, a PDF viewer,
a music player, a lab program): the agent reads their controls as names, types and values instead of guessing from a screenshot, and clicks or fills a control by its name instead of by pixel.

Nothing is installed: Windows PowerShell 5.1 ships the UI Automation client (System.Windows.Automation), and a step is one short PowerShell run. It sees what the app exposes: ordinary
windows, WinUI and WPF apps do; a few apps that draw everything themselves expose little, and then the screenshot tools are the way. Word, Excel and PowerPoint have their own, better
tools (word_tool.py, office_tool.py).

The rules: look before you act (ui_tree), take the window by part of its title, take a control by its name (and type), and a name that matches more than one control is refused with the
list. Every action reads the control back.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
from typing import Any

from biomni_ui.tools.outcome import Failed

MAX_ITEMS = 300
TIMEOUT = 40.0

SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$a = [Environment]::GetEnvironmentVariable('BIOMNI_UIA') | ConvertFrom-Json
function Out($o) { $o | ConvertTo-Json -Depth 6 -Compress }
$AE = [System.Windows.Automation.AutomationElement]
$root = $AE::RootElement
$win = $null
foreach ($w in $root.FindAll('Children', [System.Windows.Automation.Condition]::TrueCondition)) {
  $n = $w.Current.Name
  if ($n -and $n.ToLower().Contains($a.window.ToLower())) { $win = $w; break }
}
if (-not $win) {
  $titles = @(); foreach ($w in $root.FindAll('Children', [System.Windows.Automation.Condition]::TrueCondition)) { if ($w.Current.Name) { $titles += $w.Current.Name } }
  Out @{ error = "No window has a title containing '$($a.window)'."; windows = $titles }; exit 0
}
$items = New-Object System.Collections.ArrayList
$walker = [System.Windows.Automation.TreeWalker]::ControlViewWalker
$queue = New-Object System.Collections.Queue
$queue.Enqueue(@($win, 0))
while ($queue.Count -gt 0 -and $items.Count -lt $a.max) {
  $pair = $queue.Dequeue(); $el = $pair[0]; $depth = $pair[1]
  if ($depth -gt 0) { [void]$items.Add(@($el, $depth)) }
  if ($depth -ge $a.depth) { continue }
  $c = $walker.GetFirstChild($el)
  while ($c -ne $null) { $queue.Enqueue(@($c, ($depth + 1))); $c = $walker.GetNextSibling($c) }
}
function Describe($el, $i, $depth) {
  $cur = $el.Current
  $type = $cur.ControlType.ProgrammaticName -replace '^ControlType\.', ''
  $value = $null
  $vp = $null
  if ($el.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$vp)) { $value = $vp.Current.Value }
  $r = $cur.BoundingRectangle
  $o = @{ i = $i; depth = $depth; name = $cur.Name; type = $type; id = $cur.AutomationId; enabled = $cur.IsEnabled; value = $value }
  if (-not $r.IsEmpty) { $o.x = [int]($r.X + $r.Width / 2); $o.y = [int]($r.Y + $r.Height / 2) }
  $o
}
if ($a.action -eq 'tree') {
  $list = @(); $i = 0
  foreach ($p in $items) { $i++; $d = Describe $p[0] $i $p[1]; if ($d.name -or $d.value -or $d.id -or $d.type -in @('Button','Edit','CheckBox','ComboBox','MenuItem','Hyperlink','ListItem','TabItem','Document')) { $list += ,$d } }
  Out @{ window = $win.Current.Name; count = $items.Count; items = $list }; exit 0
}
$hits = @(); $i = 0
foreach ($p in $items) {
  $i++; $cur = $p[0].Current
  $type = $cur.ControlType.ProgrammaticName -replace '^ControlType\.', ''
  $okName = (-not $a.name) -or ($cur.Name -and $cur.Name.ToLower().Contains($a.name.ToLower())) -or ($cur.AutomationId -eq $a.name)
  $okType = (-not $a.type) -or ($type -eq $a.type)
  if ($okName -and $okType) { $hits += ,@($p[0], $i, $p[1]) }
}
if ($a.index -gt 0) { $hits = @($hits | Where-Object { $_[1] -eq $a.index }) }
if ($hits.Count -eq 0) { Out @{ error = "No control matches name '$($a.name)'$(if ($a.type) { ' of type ' + $a.type })." }; exit 0 }
if ($hits.Count -gt 1) {
  $many = @(); foreach ($h in $hits | Select-Object -First 10) { $many += ,(Describe $h[0] $h[1] $h[2]) }
  Out @{ error = "More than one control matches ($($hits.Count)). Give the type or the index."; matches = $many }; exit 0
}
$el = $hits[0][0]; $idx = $hits[0][1]; $dep = $hits[0][2]
$before = Describe $el $idx $dep
if ($a.action -eq 'read') {
  $text = $null; $tp = $null
  if ($el.TryGetCurrentPattern([System.Windows.Automation.TextPattern]::Pattern, [ref]$tp)) { $text = $tp.DocumentRange.GetText(20000) }
  elseif ($before.value) { $text = $before.value }
  Out @{ control = $before; text = $text }; exit 0
}
if ($a.action -eq 'click') {
  $ip = $null; $tg = $null; $sl = $null; $ex = $null
  if ($el.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$ip)) { $ip.Invoke(); $how = 'invoked' }
  elseif ($el.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern, [ref]$tg)) { $tg.Toggle(); $how = 'toggled' }
  elseif ($el.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern, [ref]$sl)) { $sl.Select(); $how = 'selected' }
  elseif ($el.TryGetCurrentPattern([System.Windows.Automation.ExpandCollapsePattern]::Pattern, [ref]$ex)) { $ex.Expand(); $how = 'expanded' }
  else { Out @{ error = "This control offers no way to click it by name; click at its position with computer_click."; control = $before }; exit 0 }
  Start-Sleep -Milliseconds 400
  Out @{ done = $how; control = (Describe $el $idx $dep) }; exit 0
}
if ($a.action -eq 'set_text') {
  $vp = $null
  if (-not $el.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$vp) -or $vp.Current.IsReadOnly) {
    Out @{ error = "This control cannot be filled by name (it is read-only or has no value). Focus it and use computer_paste."; control = $before }; exit 0
  }
  $vp.SetValue([string]$a.text)
  Start-Sleep -Milliseconds 300
  Out @{ done = 'set'; before = $before.value; control = (Describe $el $idx $dep) }; exit 0
}
Out @{ error = "Unknown action $($a.action)" }
"""


def _run(args: dict[str, Any]) -> dict[str, Any]:
    if os.name != "nt":
        return {"error": "UI Automation works on Windows only."}
    env = {**os.environ, "BIOMNI_UIA": json.dumps(args, ensure_ascii=False)}
    encoded = base64.b64encode(SCRIPT.encode("utf-16-le")).decode("ascii")
    try:
        done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded], capture_output=True, env=env, timeout=TIMEOUT,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return {"error": f"The app did not answer within {int(TIMEOUT)} seconds. A dialog may be open in it."}
    except OSError as e:
        return {"error": f"PowerShell could not be started: {e}"}
    out = done.stdout.decode("utf-8", errors="replace").strip()
    if not out:
        return {"error": "UI Automation returned nothing: " + (done.stderr.decode("utf-8", errors="replace").strip()[:300] or "no error text")}
    try:
        return json.loads(out.splitlines()[-1])
    except ValueError:
        return {"error": "UI Automation gave an answer that could not be read: " + out[:200]}


def _line(c: dict[str, Any]) -> str:
    bits = [f"[{c.get('i')}]", str(c.get("type") or ""), f"“{c.get('name') or ''}”"]
    if c.get("id"):
        bits.append(f"id={c['id']}")
    if c.get("value"):
        bits.append("value=“" + " ".join(str(c["value"]).split())[:80] + "”")
    if c.get("enabled") is False:
        bits.append("(disabled)")
    if c.get("x") is not None:
        bits.append(f"at {c['x']},{c['y']}")
    return "  " * min(int(c.get("depth") or 1) - 1, 6) + " ".join(bits)


def _failed(got: dict[str, Any]) -> str:
    text = str(got["error"])
    if got.get("windows"):
        text += " Visible windows: " + "; ".join(str(w) for w in got["windows"][:15]) + "."
    if got.get("matches"):
        text += "\n" + "\n".join(_line(m) for m in got["matches"])
    return Failed(text)


def tree(window: str, depth: int = 4) -> str:
    got = _run({"action": "tree", "window": window, "depth": max(1, min(int(depth or 4), 8)), "max": MAX_ITEMS})
    if got.get("error"):
        return _failed(got)
    rows = got.get("items") or []
    rows = rows if isinstance(rows, list) else [rows]
    more = f"\n[Stopped at {MAX_ITEMS} controls; narrow it with a smaller depth, or read one control with ui_read.]" if int(got.get("count") or 0) >= MAX_ITEMS else ""
    return f"Window “{got.get('window')}” ({len(rows)} controls shown):\n" + "\n".join(_line(r) for r in rows) + more


def read(window: str, name: str = "", control_type: str = "", index: int = 0) -> str:
    got = _run({"action": "read", "window": window, "name": name, "type": control_type, "index": int(index or 0), "depth": 8, "max": MAX_ITEMS})
    if got.get("error"):
        return _failed(got)
    text = got.get("text")
    return f"{_line(got['control']).strip()}\n" + (f"Text: {text}" if text else "It holds no readable text.")


def click(window: str, name: str, control_type: str = "", index: int = 0) -> str:
    got = _run({"action": "click", "window": window, "name": name, "type": control_type, "index": int(index or 0), "depth": 8, "max": MAX_ITEMS})
    if got.get("error"):
        return _failed(got) + ("\n" + _line(got["control"]) if got.get("control") else "")
    return f"Clicked (by name; {got.get('done')}): {_line(got['control']).strip()}. Look again with ui_tree to see what changed."


def set_text(window: str, name: str, text: str, control_type: str = "", index: int = 0) -> str:
    got = _run({"action": "set_text", "window": window, "name": name, "text": text, "type": control_type, "index": int(index or 0), "depth": 8, "max": MAX_ITEMS})
    if got.get("error"):
        return _failed(got) + ("\n" + _line(got["control"]) if got.get("control") else "")
    return f"Filled {_line(got['control']).strip()}. It held “{_short(got.get('before'))}” before and now reads “{_short(got['control'].get('value'))}”."


def wait(window: str, name: str, seconds: float = 10, control_type: str = "") -> str:
    """Wait until a control with this name exists in the window (a dialog that opens, a result that appears), up to 30 seconds. Each look is a short run, so a second or so passes between looks."""
    import time

    limit = max(1.0, min(float(seconds or 10), 30.0))
    end = time.time() + limit
    last = ""
    while True:
        got = _run({"action": "read", "window": window, "name": name, "type": control_type, "index": 0, "depth": 8, "max": MAX_ITEMS})
        if not got.get("error") or "More than one" in str(got.get("error")):
            return f"“{name}” is there in “{window}”." + (f" {_line(got['control']).strip()}" if got.get("control") else "")
        last = str(got.get("error"))[:160]
        if time.time() >= end:
            return Failed(f"“{name}” did not appear in “{window}” within {limit:g} seconds ({last}).")
        time.sleep(0.8)


def _short(v: Any, n: int = 80) -> str:
    one = " ".join(str(v or "").split())
    return one if len(one) <= n else one[: n - 1] + "…"
