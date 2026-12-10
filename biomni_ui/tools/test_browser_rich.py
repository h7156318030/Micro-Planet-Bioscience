"""The browser tool against a local page that has what real sites have: a frame, a web component, check boxes and a switch, hover menus, double and right clicks, dragging, a dialog, a link that opens
a tab, console errors, and text that appears later. It drives a real browser window, so it runs only when asked: set BIOMNI_UI_BROWSER_TESTS=1."""

import http.server
import os
import re
import threading
import unittest

from biomni_ui.tools import browser_tool as bt

PAGE = """<!doctype html><meta charset=utf-8><title>Rich page</title>
<style>#menu .item{display:none} #menu:hover .item{display:block} #a,#b{display:inline-block;width:80px;height:40px;border:1px solid #444;margin:6px}</style>
<h1>Rich page</h1>
<iframe id=f srcdoc="<label>Frame name <input id=fi aria-label='Frame name'></label><button onclick=&quot;parent.window.__frame=document.getElementById('fi').value&quot;>Frame go</button>" style="width:420px;height:70px"></iframe>
<my-widget></my-widget>
<script>customElements.define('my-widget', class extends HTMLElement{connectedCallback(){const r=this.attachShadow({mode:'open'});r.innerHTML='<button id=sb>Shadow button</button>';r.getElementById('sb').onclick=()=>{window.__shadow=1}}})</script>
<div><label><input type=checkbox id=c1> Newsletter</label> <label><input type=radio name=r id=r1> Option one</label>
<div role=switch aria-checked=false tabindex=0 id=sw onclick="this.setAttribute('aria-checked', this.getAttribute('aria-checked')==='true'?'false':'true')">Dark mode</div></div>
<div id=menu><button>Menu</button><div class=item><button onclick="window.__menu=1">Menu item</button></div></div>
<button id=dbl ondblclick="window.__dbl=(window.__dbl||0)+1">Double me</button>
<button id=ctx oncontextmenu="window.__ctx=1;return false">Right click me</button>
<div id=a onmousedown="window.__drag='down'">Drag A</div><div id=b onmouseup="if(window.__drag==='down')window.__drag='dropped'">Target B</div>
<button onclick="alert('Saved!');window.__alert=1">Alert button</button>
<a href="/second" target=_blank>Open second tab</a>
<button onclick="console.error('boom from page');fetch('/missing').catch(()=>0)">Cause errors</button>
<button onclick="setTimeout(()=>{document.getElementById('late').textContent='Result ready'},1200)">Search</button><p id=late></p>
<table aria-label=Results><tr><th>Gene</th><th>Score</th></tr><tr><td>TP53</td><td>0.98</td></tr><tr><td>EGFR</td><td>0.91</td></tr></table>"""


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/missing":
            self.send_response(404)
            self.end_headers()
            return
        body = (PAGE if self.path == "/" else "<!doctype html><title>Second tab</title><h1>Second tab</h1>").encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def refs(text):
    return {m.group(2).strip(): int(m.group(1)) for m in re.finditer(r"\[(\d+)\] [a-z]+: (.+)", text)}


def js(expr):
    return bt._run(lambda page: page.evaluate(expr))


def ref_of(listing, start):
    return next(v for k, v in listing.items() if k.startswith(start))


@unittest.skipUnless(os.environ.get("BIOMNI_UI_BROWSER_TESTS") == "1", "drives a real browser window: BIOMNI_UI_BROWSER_TESTS=1")
class RichPage(unittest.TestCase):
    def test_every_step_works_on_a_page_like_a_real_site(self):
        srv = http.server.HTTPServer(("127.0.0.1", 8898), Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        failed: list[str] = []

        def check(label, cond):
            if not cond:
                failed.append(label)

        bt.open_page("http://127.0.0.1:8898/")
        r = refs(bt.read_page())
        check("frame controls listed", any("Frame name" in k for k in r) and any("Frame go" in k for k in r))
        check("web component control listed", any("Shadow button" in k for k in r))
        check("check box and radio state", any("Newsletter [not checked]" in k for k in r) and any("Option one [not checked]" in k for k in r))
        check("switch state", any("Dark mode [checked: false]" in k for k in r))
        bt.type_text(ref_of(r, "Frame name"), "typed in frame")
        bt.click(ref_of(r, "Frame go"))
        check("typing and clicking in the frame", js("window.__frame") == "typed in frame")
        bt.click(ref_of(r, "Shadow button"))
        check("click in the web component", js("window.__shadow") == 1)
        for label in ("Newsletter", "Option one", "Dark mode"):
            bt.check(ref_of(r, label), True)
        check("check, radio, switch set", js("[c1.checked, r1.checked, sw.getAttribute('aria-checked')]") == [True, True, "true"])
        r2 = refs(bt.read_page())
        check("and read back", any("Newsletter [checked]" in k for k in r2) and any("Dark mode [checked: true]" in k for k in r2))
        bt.hover(r2["Menu"])
        r3 = refs(bt.read_page())
        check("hover opens a menu", "Menu item" in r3)
        bt.click(r3["Menu item"])
        check("menu item clicked", js("window.__menu") == 1)
        bt.click(ref_of(r3, "Double me"), double=True)
        check("double click", js("window.__dbl") == 1)
        bt.click(ref_of(r3, "Right click me"), button="right")
        check("right click", js("window.__ctx") == 1)
        bt.drag(ref_of(r3, "Drag A"), ref_of(r3, "Target B"))
        check("drag", js("window.__drag") == "dropped")
        res = bt.click(ref_of(r3, "Alert button"))
        check("dialog handled and reported", "dialog appeared" in res and "Saved!" in res and js("window.__alert") == 1)
        res = bt.click(ref_of(r3, "Open second tab"))
        check("new tab reported", "new tab opened" in res)
        listing = bt.tabs("list")
        check("tabs listed", listing.count("[") >= 2 and "Second tab" in listing)
        check("select the new tab", "Second tab" in bt.tabs("select", index=1) and "Second tab" in bt.read_page())
        check("back to the first", "Rich page" in bt.tabs("select", index=0))
        check("close the second", "Closed tab 1" in bt.tabs("close", index=1))
        check("only the agent's tabs are listed", bt.tabs("list").count("[") == 1)
        bt.tabs("select", index=0)
        bt.click(ref_of(refs(bt.read_page()), "Cause errors"))
        bt._run(lambda page: page.wait_for_timeout(600))
        log = bt.console()
        check("console and network errors reported", "boom from page" in log and "404" in log)
        bt.click(ref_of(refs(bt.read_page()), "Search"))
        check("wait_for sees the text", "is on the page" in bt.wait_for("Result ready", seconds=5))
        check("wait_for times out politely", "did not appear" in bt.wait_for("Never shown", seconds=1))
        tree = bt.read_page(mode="tree")
        check("tree mode", "heading" in tree and "table" in tree and "TP53" in tree)
        one = bt.read_page(ref=refs(bt.read_page())["Menu"])
        check("one element only", "Menu" in one and "Rich page" not in one)
        check("full page picture", "Screenshot saved" in bt.screenshot(full_page=True))
        self.assertEqual(failed, [])


class Specs(unittest.TestCase):
    def test_the_new_steps_are_offered_and_a_consent_check_box_is_a_sensitive_step(self):
        from biomni_ui.tools import device_agent as dev

        for name in ("browser_hover", "browser_drag", "browser_check", "browser_wait_for", "browser_tabs", "browser_console"):
            self.assertIn(name, dev.BROWSER_NAMES)
        self.assertEqual(bt.sensitive("I agree to the terms"), True)
        asked = []
        with unittest.mock.patch.object(bt, "element_name", return_value="I agree to the terms"), unittest.mock.patch.object(bt, "current_host", return_value="x.example"), unittest.mock.patch.object(bt, "waiting", return_value=""):
            got = dev.gate("browser_check", {"ref": 3}, lambda tool, cid: asked.append(tool) or "deny", "c1")
        self.assertIn("Refused", got or "")
        self.assertIn("may submit", asked[0])


import unittest.mock  # noqa: E402

if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(os.environ.get("BIOMNI_UI_BROWSER_TESTS") == "1", "drives a real browser window: BIOMNI_UI_BROWSER_TESTS=1")
class PasteHtml(unittest.TestCase):
    """Formatted text goes into an editor as a paste event, with no use of the computer's clipboard (the screen may be locked)."""

    def test_the_editor_gets_the_formatted_text_and_drops_what_it_drops(self):
        from pathlib import Path

        from biomni_ui.tools import rehearsal_sites as rs

        srv = rs.serve(8897)
        self.addCleanup(srv.shutdown)
        folder = Path(__file__).resolve().parents[2] / "ui_data" / "rehearsal"
        folder.mkdir(exist_ok=True)
        html = folder / "paste_test.html"
        html.write_text('<section class="x" style="color:#07c160"><h2 style="color:#07c160">Section one</h2><p class="y" style="margin:0 0 1em">First paragraph.</p></section>', encoding="utf-8")
        bt.open_page("http://127.0.0.1:8897/mp/edit")
        r = refs(bt.read_page())
        editor = next(v for k, v in r.items() if "rich text editor" in k or "正文" in k or k.startswith("正文"))
        out = bt.paste_html(editor, str(html))
        self.assertIn("Pasted", out)
        got = js("({h: document.getElementById('body').innerHTML, pasted: window.__pasted})")
        self.assertEqual(got["pasted"], 1)  # the editor's own paste handler ran
        self.assertIn("Section one", got["h"])
        self.assertIn("style=", got["h"])  # inline styles kept
        self.assertNotIn('class="x"', got["h"])  # the editor drops classes, as the real one does
