"""The step-by-step replay of a session as one file that plays by itself.

The replay inside the app (web/src/components/conversation/replay-bar.tsx) shows the finished session step by step in the app's own page. This makes the same replay a single HTML file
that can be sent to anyone. It looks like the run screen and not like a log: the request, the plan, the work as one folded group of one-line steps (what each step was for, how long
it took, the pictures it made), the answer. The code and its raw output are left out; they are detail nobody follows in a replay. A small player (play, pause, step, a slider, eight
speeds, the keyboard) is in the file. It needs no film component, no model and no network, and it is small (a few tens of KB, plus the pictures). It is a recording: nothing in it runs.
"""

from __future__ import annotations

import base64
import html
import io
import json
import re
import time
from pathlib import Path
from typing import Any

MAX_STEPS = 800
MAX_TITLE = 90
MAX_ANSWER = 14000
MAX_IMAGES = 12
MAX_IMAGE_BYTES = 260_000  # a picture larger than this after shrinking is listed by name only
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif")
PRODUCT = "Micro-Planet Bioscience"

STRINGS = {
    "en": {"replay": "Replay", "play": "Play", "pause": "Pause", "prev": "Previous step", "next": "Next step", "start": "Back to the start", "end": "To the end", "speed": "Speed", "step": "Step",
           "request": "Request", "thinking": "Thinking", "plan": "Plan", "tool": "Tool", "code": "Code", "output": "Output", "answer": "Answer", "files": "Files", "review": "Review",
           "steps": "{n} steps", "step1": "1 step", "earlier": "… {n} earlier steps", "working": "Working…", "empty": "Press play, or step forward.", "footer": f"A recording of a session in {PRODUCT}. Nothing here runs.", "elapsed": "took {s} s", "cut": "(shortened)",
           "done": "The end.", "keys": "Space: play or pause · ← →: step"},
    "zh": {"replay": "回放", "play": "播放", "pause": "暂停", "prev": "上一步", "next": "下一步", "start": "回到开头", "end": "跳到结尾", "speed": "速度", "step": "步骤",
           "request": "请求", "thinking": "思考", "plan": "计划", "tool": "工具", "code": "代码", "output": "输出", "answer": "回答", "files": "文件", "review": "复核",
           "steps": "{n} 步", "step1": "1 步", "earlier": "… 前面还有 {n} 步", "working": "处理中…", "empty": "点播放，或者逐步前进。", "footer": f"这是 {PRODUCT} 中一次会话的录像，页面里的内容不会运行。", "elapsed": "用时 {s} 秒", "cut": "（已截取）",
           "done": "完。", "keys": "空格：播放或暂停 · ← →：上一步、下一步"},
}


def _cut(text: Any, limit: int) -> tuple[str, bool]:
    text = str(text or "").replace("\r\n", "\n").strip("\n")
    return (text[:limit].rstrip(), True) if len(text) > limit else (text, False)


def language_of(text: str) -> str:
    """"zh" when the text is mostly Chinese, else "en"."""
    letters = [c for c in text or "" if c.isalpha()]
    if not letters:
        return "en"
    return "zh" if sum(1 for c in letters if "一" <= c <= "鿿") / len(letters) >= 0.25 else "en"


def _thumbnail(path: str) -> str | None:
    """A picture as a small JPEG data address, or None (not a picture, not readable, or too big even when shrunk)."""
    p = Path(path)
    if p.suffix.lower() not in IMAGE_EXTS or not p.is_file():
        return None
    try:
        from PIL import Image

        with Image.open(p) as im:
            im = im.convert("RGB")
            im.thumbnail((1000, 1000))
            for quality in (82, 66, 50):
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=quality, optimize=True)
                if buf.tell() <= MAX_IMAGE_BYTES:
                    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:  # noqa: BLE001 - a picture that cannot be read is listed by name
        return None
    return None


def _title_of(code: str, language: str) -> str:
    """What a piece of code was for, in one line: its first comment, else its first line."""
    lines = [l.strip() for l in str(code or "").splitlines() if l.strip()]
    for l in lines:
        if l.startswith("#") or l.startswith("//"):
            text = l.lstrip("#/ ").strip()
            if text:
                return text[:MAX_TITLE]
    return (lines[0] if lines else language)[:MAX_TITLE]


def _files(ev: dict[str, Any], images: int) -> tuple[list[dict[str, Any]], int]:
    files = []
    for a in ev.get("artifacts") or []:
        name = str(a.get("name") or Path(str(a.get("path") or "")).name)[:120]
        picture = None
        if images < MAX_IMAGES and a.get("path"):
            picture = _thumbnail(str(a["path"]))
            images += 1 if picture else 0
        files.append({"name": name, "image": picture})
    return files, images


def _failed(text: str) -> bool:
    return bool(re.search(r"(?m)^(Traceback \(most recent call last\)|\w*Error\b)", str(text or "")[:4000]))


def steps(conversation: dict[str, Any]) -> list[dict[str, Any]]:
    """The session as the steps the player shows, in order: the request, the plan, one "run" step per piece of work (what it was for, how long it took, the pictures it made;
    never its code or its raw output), the answer. A step is {"k": kind, "ts": seconds or None, ...}. The player folds consecutive runs into one group, as the run screen does."""
    out: list[dict[str, Any]] = []
    images = 0
    for task in conversation.get("tasks") or []:
        prompt, cut = _cut(task.get("prompt"), 4000)
        if prompt:
            out.append({"k": "request", "ts": task.get("created"), "text": prompt, "cut": cut})
        pending: dict[str, Any] | None = None  # a piece of code that has not reported its output yet
        for ev in task.get("events") or []:
            kind = ev.get("type")
            ts = ev.get("ts")
            if kind != "observation":
                pending = None
            if kind == "plan" and ev.get("steps"):
                out.append({"k": "plan", "ts": ts, "items": [{"text": str(s.get("text") or "")[:300], "status": s.get("status") or "todo"} for s in ev["steps"][:30]]})
            elif kind == "tool":
                name = str(ev.get("tool") or "")[:80]
                query = str(ev.get("query") or ev.get("text") or "").strip().replace("\n", " ")
                out.append({"k": "run", "ts": ts, "title": (f"{name} · {query}" if name and query else name or query)[:MAX_TITLE], "lang": "", "elapsed": None, "files": [], "failed": False})
            elif kind == "code":
                lang = str(ev.get("language") or "python")[:20]
                pending = {"k": "run", "ts": ts, "title": _title_of(ev.get("code"), lang), "lang": lang, "elapsed": None, "files": [], "failed": False}
                out.append(pending)
            elif kind == "observation":
                files, images = _files(ev, images)
                if pending is None:  # an output with no code in front of it (a tool's): one step of its own, named by its first line
                    first = next((l.strip().lstrip("#").strip() for l in str(ev.get("text") or "").splitlines() if l.strip().lstrip("#").strip()), "")
                    pending = {"k": "run", "ts": ts, "title": first[:MAX_TITLE], "lang": "", "elapsed": None, "files": [], "failed": False}
                    out.append(pending)
                pending["elapsed"] = ev.get("elapsed")
                pending["files"] = files
                pending["failed"] = _failed(ev.get("text"))
                pending = None
            elif kind == "answer" and str(ev.get("text") or "").strip():
                text, cut = _cut(ev["text"], MAX_ANSWER)
                out.append({"k": "answer", "ts": ts, "text": text, "cut": cut})
            elif kind == "review" and str(ev.get("text") or "").strip():
                text, cut = _cut(ev["text"], 3000)
                out.append({"k": "review", "ts": ts, "text": text, "cut": cut})
    return out[:MAX_STEPS]


def build(conversation: dict[str, Any], language: str | None = None) -> str:
    """The replay of the conversation as one HTML page (a string). `language` is "en" or "zh"; None picks the language the session is written in."""
    data = steps(conversation)
    texts = " ".join(s.get("text", "") for s in data if s["k"] in ("request", "answer"))[:2000]
    lang = language if language in STRINGS else language_of(texts)
    title = str(conversation.get("title") or "Session")
    payload = json.dumps({"title": title, "lang": lang, "steps": data, "made": time.strftime("%Y-%m-%d", time.localtime()), "t": STRINGS[lang]}, ensure_ascii=False)
    # no "<" is left in the data (as the JSON escape \u003c), so nothing in it can close the script tag or start a comment or another tag; the line separators are escaped too
    payload = payload.replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    values = {"TITLE": html.escape(f"{title} · {STRINGS[lang]['replay']}"), "LANG": "zh-CN" if lang == "zh" else "en", "PRODUCT": html.escape(PRODUCT), "DATA": payload}
    return re.sub(r"__(TITLE|LANG|PRODUCT|DATA)__", lambda m: values[m.group(1)], TEMPLATE)  # one pass: what a value contains is never substituted again


TEMPLATE = r"""<!doctype html>
<html lang="__LANG__"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'">
<title>__TITLE__</title>
<style>
:root{--paper:#f4f2ec;--panel:#faf9f6;--card:#fff;--line:#e6e2d8;--ink:#1e1c17;--soft:#6a6555;--accent:#2b6b5a;--accent-soft:#e0eee8;--code:#efece4;--warn:#b4552b}
*{box-sizing:border-box}html,body{margin:0;height:100%}
body{background:var(--paper);color:var(--ink);font:15px/1.6 "Segoe UI Variable Text","Segoe UI","PingFang SC","Microsoft YaHei UI","Noto Sans SC",system-ui,sans-serif;display:flex;flex-direction:column}
header{display:flex;align-items:center;gap:12px;padding:10px 18px;border-bottom:1px solid var(--line);background:var(--panel)}
header b{font-weight:650}header .tag{margin-left:auto;font-size:12px;color:var(--soft)}
main{flex:1;overflow:auto;padding:18px 0 40px}.thread{max-width:820px;margin:0 auto;padding:0 18px;display:flex;flex-direction:column;gap:14px}
.empty{color:var(--soft);text-align:center;margin-top:12vh}
.step{animation:in .25s ease both}@keyframes in{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}
.label{font-size:11px;letter-spacing:.04em;text-transform:uppercase;color:var(--soft);margin-bottom:4px}
.user{align-self:flex-end;max-width:88%;background:var(--accent-soft);border-radius:14px;padding:8px 14px;white-space:pre-wrap;overflow-wrap:anywhere}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:10px 14px;overflow-wrap:anywhere}
pre{margin:0;background:var(--code);border-radius:8px;padding:10px 12px;overflow:auto;font:13px/1.5 "Cascadia Code","Cascadia Mono",Consolas,monospace;white-space:pre-wrap;overflow-wrap:anywhere}
.meta{font-size:12px;color:var(--soft);margin-top:4px}
.group{background:var(--card);border:1px solid var(--line);border-radius:12px;overflow:hidden}
.group .head{display:flex;align-items:center;gap:8px;padding:9px 14px;color:var(--soft);font-size:14px}.group .head .n{margin-left:auto;font-size:12.5px;font-variant-numeric:tabular-nums}
.group .head .ok{color:var(--accent)}.group .head .spin{display:inline-block;width:12px;height:12px;border:2px solid var(--line);border-top-color:var(--accent);border-radius:50%;animation:spin .8s linear infinite}@keyframes spin{to{transform:rotate(360deg)}}
.group ul{list-style:none;margin:0;padding:0 14px 8px;border-top:1px solid var(--line)}.group li{display:flex;gap:8px;align-items:baseline;padding:5px 0;font-size:13.5px;overflow-wrap:anywhere}
.group li .ic{flex:none;width:1em;color:var(--accent)}.group li.bad .ic{color:var(--warn)}.group li .tm{margin-left:auto;flex:none;font-size:12px;color:var(--soft);font-variant-numeric:tabular-nums;padding-left:10px}
.group .files{padding:0 0 4px}.group li.more{color:var(--soft);font-size:12.5px}
.plan li{list-style:none;margin:2px 0}.plan li::before{content:"○ ";color:var(--soft)}.plan li.done::before{content:"● ";color:var(--accent)}.plan li.failed::before{content:"✕ ";color:var(--warn)}.plan ul{margin:0;padding:0}
.answer{background:var(--card);border:1px solid var(--line);border-left:3px solid var(--accent);border-radius:12px;padding:6px 16px}
.answer h1,.answer h2,.answer h3{font-size:1.05em;margin:.9em 0 .3em}.answer p{margin:.5em 0}.answer ul,.answer ol{margin:.4em 0;padding-left:1.3em}
.answer code{background:var(--code);border-radius:4px;padding:0 4px;font-size:.92em}.answer a{color:var(--accent)}
.answer table{border-collapse:collapse;margin:.6em 0;font-size:13.5px}.answer th,.answer td{border:1px solid var(--line);padding:3px 8px;text-align:left;vertical-align:top}.answer th{background:var(--panel)}
.files{display:flex;flex-wrap:wrap;gap:10px;margin-top:8px}.file{border:1px solid var(--line);border-radius:10px;background:var(--panel);overflow:hidden;max-width:100%}
.file img{display:block;max-width:100%;max-height:340px}.file span{display:block;padding:4px 10px;font-size:12px;color:var(--soft)}
footer{border-top:1px solid var(--line);background:var(--panel);padding:10px 18px}
.bar{max-width:820px;margin:0 auto;display:flex;flex-wrap:wrap;align-items:center;gap:8px}
button,select{font:inherit;font-size:14px;border:1px solid var(--line);background:var(--card);color:var(--ink);border-radius:8px;height:34px;min-width:34px;padding:0 10px;cursor:pointer}
button:hover:not(:disabled){border-color:var(--accent)}button:disabled{opacity:.4;cursor:default}
button.play{background:var(--ink);color:#fff;border-color:var(--ink);min-width:44px}
input[type=range]{flex:1;min-width:140px;accent-color:var(--accent)}.count{font-size:12px;color:var(--soft);font-variant-numeric:tabular-nums;min-width:60px;text-align:right}
.hint{max-width:820px;margin:6px auto 0;font-size:11.5px;color:var(--soft);display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}
</style></head><body>
<header><b id="title"></b><span class="tag">__PRODUCT__</span></header>
<main id="main"><div class="thread" id="thread"></div></main>
<footer><div class="bar">
<button id="first" title=""></button><button id="prev"></button><button id="play" class="play"></button><button id="next"></button><button id="last"></button>
<input id="seek" type="range" min="0" value="0"><span class="count" id="count"></span>
<select id="speed"><option value="0.5">0.5×</option><option value="1" selected>1×</option><option value="1.5">1.5×</option><option value="2">2×</option><option value="3">3×</option><option value="4">4×</option><option value="8">8×</option><option value="16">16×</option></select></div>
<div class="hint"><span id="keys"></span><span id="foot"></span></div></footer>
<script id="data" type="application/json">__DATA__</script>
<script>
(function(){
"use strict";
var SHOW_STEPS=6,D=JSON.parse(document.getElementById("data").textContent),T=D.t,S=D.steps,shown=0,playing=false,timer=0,speed=1;
var $=function(i){return document.getElementById(i)};
$("title").textContent=D.title;$("keys").textContent=T.keys;$("foot").textContent=T.footer;
$("first").textContent="⏮";$("first").title=T.start;$("prev").textContent="‹";$("prev").title=T.prev;$("next").textContent="›";$("next").title=T.next;$("last").textContent="⏭";$("last").title=T.end;
$("seek").max=S.length;
function el(tag,cls,text){var e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e}
// a small markdown: headings, lists, tables, code, bold, italic, links (only http and https)
function inline(parent,text){
  var re=/(`[^`]+`)|(\*\*[^*]+\*\*)|(\[[^\]]+\]\((https?:[^)\s]+)\))|(\*[^*\s][^*]*\*)/g,last=0,m;
  while((m=re.exec(text))){
    if(m.index>last)parent.appendChild(document.createTextNode(text.slice(last,m.index)));
    if(m[1])parent.appendChild(el("code",null,m[1].slice(1,-1)));
    else if(m[2])parent.appendChild(el("b",null,m[2].slice(2,-2)));
    else if(m[3]){var a=el("a",null,m[3].slice(1,m[3].indexOf("]")));a.href=m[4];a.target="_blank";a.rel="noopener noreferrer";parent.appendChild(a)}
    else parent.appendChild(el("i",null,m[4].slice(1,-1)));
    last=re.lastIndex}
  if(last<text.length)parent.appendChild(document.createTextNode(text.slice(last)))}
function markdown(src){
  var root=el("div"),lines=src.split("\n"),i=0;
  while(i<lines.length){var l=lines[i],m;
    if(/^```/.test(l)){var b=[];for(i++;i<lines.length&&!/^```/.test(lines[i]);i++)b.push(lines[i]);i++;root.appendChild(el("pre",null,b.join("\n")))}
    else if((m=/^(#{1,4})\s+(.*)$/.exec(l))){var h=el("h"+Math.min(3,m[1].length));inline(h,m[2]);root.appendChild(h);i++}
    else if(/^\s*[-*]\s+/.test(l)||/^\s*\d+[.)]\s+/.test(l)){var ord=/^\s*\d+/.test(l),ul=el(ord?"ol":"ul");
      for(;i<lines.length&&(/^\s*[-*]\s+/.test(lines[i])||/^\s*\d+[.)]\s+/.test(lines[i]));i++){var li=el("li");inline(li,lines[i].replace(/^\s*([-*]|\d+[.)])\s+/,""));ul.appendChild(li)}root.appendChild(ul)}
    else if(l.trim().charAt(0)==="|"){var rows=[];for(;i<lines.length&&lines[i].trim().charAt(0)==="|";i++)rows.push(lines[i]);
      var cells=function(r){return r.trim().replace(/^\||\|$/g,"").split("|").map(function(c){return c.trim()})};
      var tb=el("table"),head=cells(rows[0]),tr=el("tr");head.forEach(function(c){var th=el("th");inline(th,c);tr.appendChild(th)});tb.appendChild(tr);
      rows.slice(/^[\s|:-]+$/.test(rows[1]||"")?2:1).forEach(function(r){var row=el("tr");cells(r).forEach(function(c){var td=el("td");inline(td,c);row.appendChild(td)});tb.appendChild(row)});root.appendChild(tb)}
    else if(!l.trim())i++;
    else{var p=[];for(;i<lines.length&&lines[i].trim()&&!/^(#{1,4}\s|```|\s*[-*]\s|\s*\d+[.)]\s|\s*\|)/.test(lines[i]);i++)p.push(lines[i]);var pe=el("p");inline(pe,p.join(" "));root.appendChild(pe)}}
  return root}
function render(s){
  var box=el("div","step"),cut=s.cut?" "+T.cut:"";
  if(s.k==="request"){box=el("div","step user",s.text+cut)}
  else if(s.k==="answer"){box.className="step answer";box.appendChild(el("div","label",T.answer));box.appendChild(markdown(s.text));if(s.cut)box.appendChild(el("div","meta",T.cut))}
  else if(s.k==="review"){box.className="step card";box.appendChild(el("div","label",T.review));box.appendChild(markdown(s.text))}
  else if(s.k==="plan"){box.className="step card plan";box.appendChild(el("div","label",T.plan));var ul=el("ul");s.items.forEach(function(it){ul.appendChild(el("li",it.status,it.text))});box.appendChild(ul)}
  return box}
function seconds(x){return x<1?"<1 s":(x<10?Math.round(x*10)/10:Math.round(x))+" s"}
// consecutive pieces of work are one folded group, as on the run screen: a header with the count and the time, then one line per step (what it was for, how long it took)
function group(list,working){
  var box=el("div","step group"),head=el("div","head"),total=0;list.forEach(function(r){if(typeof r.elapsed==="number")total+=r.elapsed});
  head.appendChild(working?el("span","spin"):el("span","ok","✓"));
  head.appendChild(el("span",null,working?T.working:(list.length===1?T.step1:T.steps.replace("{n}",list.length))));
  head.appendChild(el("span","n",total?seconds(total):""));box.appendChild(head);
  var ul=el("ul"),hide=list.length>SHOW_STEPS?list.length-SHOW_STEPS:0;
  if(hide)ul.appendChild(el("li","more",T.earlier.replace("{n}",hide)));
  list.slice(hide).forEach(function(r){var li=el("li",r.failed?"bad":null);li.appendChild(el("span","ic",r.failed?"✕":"✓"));li.appendChild(el("span",null,r.title||T.step));
    if(typeof r.elapsed==="number")li.appendChild(el("span","tm",seconds(r.elapsed)));ul.appendChild(li)});box.appendChild(ul);
  list.forEach(function(r){if(r.files&&r.files.length){var fs=el("div","files");r.files.forEach(function(f){if(!f.image)return;var d=el("div","file");var im=el("img");im.src=f.image;im.alt=f.name;d.appendChild(im);d.appendChild(el("span",null,f.name));fs.appendChild(d)});
    if(fs.childNodes.length){var wrap=el("div",null);wrap.style.padding="0 14px 10px";wrap.appendChild(fs);box.appendChild(wrap)}}});
  return box}
var thread=$("thread");
function draw(){
  thread.textContent="";
  if(!shown){thread.appendChild(el("div","empty",T.empty))}
  else for(var i=0;i<shown;){
    if(S[i].k==="run"){var j=i;while(j<shown&&S[j].k==="run")j++;var g=group(S.slice(i,j),j>=shown&&playing&&shown<S.length);if(j<shown)g.style.animation="none";thread.appendChild(g);i=j}
    else{var n=render(S[i]);if(i<shown-1)n.style.animation="none";thread.appendChild(n);i++}}
  if(shown>=S.length&&S.length){thread.appendChild(el("div","empty",T.done))}
  $("seek").value=shown;$("count").textContent=shown+" / "+S.length;
  $("first").disabled=$("prev").disabled=shown<=0;$("next").disabled=$("last").disabled=shown>=S.length;
  $("play").textContent=playing?"❚❚":"▶";$("play").title=playing?T.pause:T.play;
  var m=$("main");m.scrollTop=m.scrollHeight}
function delay(){var a=S[shown-1]&&S[shown-1].ts,b=S[shown]&&S[shown].ts,g=(typeof a==="number"&&typeof b==="number")?Math.max(0,b-a):NaN;
  return Math.round((isFinite(g)?Math.min(2500,Math.max(250,g*1000)):700)/speed)}
function tick(){clearTimeout(timer);if(!playing)return;if(shown>=S.length){playing=false;draw();return}
  timer=setTimeout(function(){shown++;draw();tick()},delay())}
function go(n){shown=Math.max(0,Math.min(S.length,n));playing=false;clearTimeout(timer);draw()}
function toggle(){if(shown>=S.length)shown=0;playing=!playing;draw();tick()}
$("first").onclick=function(){go(0)};$("prev").onclick=function(){go(shown-1)};$("next").onclick=function(){go(shown+1)};$("last").onclick=function(){go(S.length)};
$("play").onclick=toggle;$("seek").oninput=function(){go(+this.value)};$("speed").onchange=function(){speed=+this.value;if(playing)tick()};
document.addEventListener("keydown",function(e){if(e.target&&/^(INPUT|SELECT)$/.test(e.target.tagName)&&e.key!==" ")return;
  if(e.key===" "){e.preventDefault();toggle()}else if(e.key==="ArrowRight"){go(shown+1)}else if(e.key==="ArrowLeft"){go(shown-1)}else if(e.key==="Home"){go(0)}else if(e.key==="End"){go(S.length)}});
draw();
})();
</script></body></html>
"""
