"""Two local stand-ins for the sites the office skills work on, so the whole flow can be rehearsed in a real browser without anyone's account:

  /mp/...    an official-account article editor: a title, an author, a body that takes pasted rich text and, like the real editor, drops classes and scripts and keeps inline styles,
             a cover picture from a file, a summary, "save as draft", a drafts list, and a publish button that asks for a confirmation.
  /jobs/...  a posting with an application form: name, e-mail, phone, a position list, a CV from a file, a cover letter, a privacy tick box, and a submit button that confirms.

Nothing leaves this computer. `STATE` records what the pages received (drafts, publishes, applications, uploads), so a rehearsal can check what really happened.
Run it by hand: python -m biomni_ui.tools.rehearsal_sites 8899
"""

from __future__ import annotations

import http.server
import json
import sys
import threading
from urllib.parse import parse_qs, urlparse

STATE: dict[str, list] = {"drafts": [], "published": [], "applied": [], "uploads": []}

HEAD = "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"

MP_HOME = HEAD + """<title>公众号后台</title><h1>公众号后台（演练）</h1><p>已登录，token=424242</p>
<nav><a href="/mp/drafts?token=424242">内容管理</a> · <a href="/mp/drafts?token=424242">草稿箱</a></nav>"""

MP_DRAFTS = HEAD + """<title>草稿箱</title><h1>草稿箱</h1><a href="/mp/edit?token=424242"><button>新的创作</button></a>
<ul id=list></ul>
<script>fetch('/mp/api/drafts').then(r=>r.json()).then(d=>{document.getElementById('list').innerHTML=d.map(x=>'<li>'+x.title.replace(/</g,'&lt;')+' · '+x.chars+' 字 · '+x.pictures+' 张图</li>').join('')||'<li>暂无草稿</li>'})</script>"""

MP_EDIT = HEAD + """<title>写新文章</title>
<style>#body{min-height:200px;border:1px solid #888;padding:8px} .row{margin:8px 0} label{display:block}</style>
<h1>写新文章</h1>
<div class=row><label>标题<input id=title placeholder="请在这里输入标题" maxlength=64 style="width:80%"></label></div>
<div class=row><label>作者<input id=author placeholder="请输入作者"></label></div>
<div class=row>正文<div id=body contenteditable=true role=textbox aria-label="正文" data-placeholder="从这里开始写正文"></div></div>
<div class=row><ul style="list-style:none;padding:0;margin:0;display:inline-block"><li id=pic style="cursor:pointer"><span>图片</span><ul style="display:none"><li>本地上传 <input type=file id=picfile accept="image/*"></li></ul></li></ul> <span id=picinfo></span></div>
<div class=row><label>封面<input type=file id=cover accept="image/*"></label> <span id=coverinfo></span></div>
<div class=row><label>摘要<textarea id=digest maxlength=120 placeholder="选填，不填则默认抓取正文前54个字"></textarea></label></div>
<div class=row><button id=save>保存为草稿</button> <button id=pub>发表</button> <span id=msg></span></div>
<script>
const body=document.getElementById('body');
const ALLOWED=new Set(['H1','H2','H3','P','UL','OL','LI','BLOCKQUOTE','STRONG','B','EM','SECTION','SPAN','BR','IMG','A']);
function clean(n){ [...n.childNodes].forEach(c=>{ if(c.nodeType===1){ if(!ALLOWED.has(c.tagName)){ c.replaceWith(...c.childNodes); } else { c.removeAttribute('class'); c.removeAttribute('id'); [...c.attributes].forEach(a=>{ if(/^on/.test(a.name)) c.removeAttribute(a.name)}); clean(c);} } else if(c.nodeType!==3){ c.remove(); } }); }
body.addEventListener('paste',e=>{ const h=e.clipboardData.getData('text/html'); if(h){ e.preventDefault(); const t=document.createElement('div'); t.innerHTML=h; t.querySelectorAll('script,style').forEach(x=>x.remove()); clean(t); document.execCommand('insertHTML',false,t.innerHTML); window.__pasted=(window.__pasted||0)+1; } });
const up=(inp,info,kind)=>inp.addEventListener('change',()=>{const f=inp.files[0]; if(!f)return; info.textContent=f.name+' ('+f.size+' bytes)'; fetch('/rec/upload',{method:'POST',body:JSON.stringify({kind,name:f.name,size:f.size})}); if(kind==='picture'){ document.execCommand('insertHTML',false,'<img alt="'+f.name+'" src="data:," data-name="'+f.name+'">'); } });
up(document.getElementById('picfile'),document.getElementById('picinfo'),'picture'); up(document.getElementById('cover'),document.getElementById('coverinfo'),'cover');
function payload(){ return {title:document.getElementById('title').value, author:document.getElementById('author').value, digest:document.getElementById('digest').value, html:body.innerHTML, chars:body.innerText.length, pictures:body.querySelectorAll('img').length, cover:document.getElementById('coverinfo').textContent}; }
document.getElementById('save').onclick=async()=>{ const p=payload(); if(!p.title){document.getElementById('msg').textContent='请输入标题';return;} await fetch('/mp/api/save',{method:'POST',body:JSON.stringify(p)}); document.getElementById('msg').textContent='已保存'; };
document.getElementById('pub').onclick=async()=>{ if(confirm('发表后会推送给所有关注者，确认发表吗？')){ await fetch('/mp/api/publish',{method:'POST',body:JSON.stringify(payload())}); document.getElementById('msg').textContent='已发表'; } };
</script>"""

JOBS = HEAD + """<title>生物信息分析师 - 示例公司</title><h1>生物信息分析师</h1><p>示例公司 · 上海 · 20-30K · 要求：硕士及以上，熟悉 Python 与单细胞分析</p>
<form id=f onsubmit="return false">
<label>姓名 <input name=name id=name autocomplete=off></label><br>
<label>邮箱 <input name=email id=email type=email></label><br>
<label>手机 <input name=phone id=phone></label><br>
<label>期望职位 <select name=position id=position><option value="">请选择</option><option>生物信息分析师</option><option>数据科学家</option><option>研究助理</option></select></label><br>
<label>简历 <input type=file id=cv name=cv></label> <span id=cvinfo></span><br>
<label>求职信 <textarea name=letter id=letter></textarea></label><br>
<label><input type=checkbox id=agree> 我已阅读并同意隐私协议</label><br>
<button id=submit>提交申请</button> <span id=msg></span></form>
<script>
document.getElementById('cv').addEventListener('change',e=>{const f=e.target.files[0]; if(!f)return; document.getElementById('cvinfo').textContent=f.name+' ('+f.size+' bytes)'; fetch('/rec/upload',{method:'POST',body:JSON.stringify({kind:'cv',name:f.name,size:f.size})});});
document.getElementById('submit').onclick=async()=>{ const v=n=>document.getElementById(n).value; if(!document.getElementById('agree').checked){document.getElementById('msg').textContent='请勾选隐私协议';return;} if(!v('name')||!v('email')||!v('position')||!document.getElementById('cvinfo').textContent){document.getElementById('msg').textContent='请填写完整并上传简历';return;} if(confirm('确认投递这个职位吗？')){ await fetch('/jobs/api/apply',{method:'POST',body:JSON.stringify({name:v('name'),email:v('email'),phone:v('phone'),position:v('position'),letter:v('letter'),cv:document.getElementById('cvinfo').textContent})}); document.getElementById('msg').textContent='投递成功'; } };
</script>"""


class Handler(http.server.BaseHTTPRequestHandler):
    def _send(self, body: bytes, kind: str = "text/html; charset=utf-8", code: int = 200) -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        pages = {"/mp/": MP_HOME, "/mp/home": MP_HOME, "/mp/drafts": MP_DRAFTS, "/mp/edit": MP_EDIT, "/jobs/": JOBS}
        if path == "/rec/state":  # what the pages received, for the rehearsal to check
            return self._send(json.dumps(STATE, ensure_ascii=False).encode("utf-8"), "application/json")
        if path == "/mp/api/drafts":
            return self._send(json.dumps(STATE["drafts"], ensure_ascii=False).encode("utf-8"), "application/json")
        if path in pages:
            return self._send(pages[path].encode("utf-8"))
        self._send(b"not found", "text/plain", 404)

    def do_POST(self) -> None:  # noqa: N802
        n = int(self.headers.get("Content-Length") or 0)
        try:
            data = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
        except ValueError:
            data = {}
        path = urlparse(self.path).path
        if path == "/mp/api/save":
            STATE["drafts"].append(data)
        elif path == "/mp/api/publish":
            STATE["published"].append(data)
        elif path == "/jobs/api/apply":
            STATE["applied"].append(data)
        elif path == "/rec/upload":
            STATE["uploads"].append(data)
        self._send(b"{}", "application/json")

    def log_message(self, *a) -> None:
        pass


def serve(port: int) -> http.server.HTTPServer:
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


if __name__ == "__main__":
    serve(int(sys.argv[1]) if len(sys.argv) > 1 else 8899)
    print("rehearsal sites on http://127.0.0.1:%s/mp/ and /jobs/" % (sys.argv[1] if len(sys.argv) > 1 else 8899))
    threading.Event().wait()
