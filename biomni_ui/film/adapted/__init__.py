"""The adapted film maker: the research-film package (Apache-2.0, third_party/aipoch/package) with this app's look, name and languages. It is made, not stored: component.py copies the
package and calls `adapt(copy)`, so that the original stays as it was (it is the "standard" film maker) and nothing of it is duplicated in the repository.

What `adapt` changes (each change is a fact in this file, and the package's own LICENSE stays with the copy):

1. The name and the mark. "Open-Science" becomes this app's name everywhere the viewer sees it or the model is told to say it; the original logos are replaced by this app's own mark
   (brand.py: a dotted planet; the company logo of the original is blank); the particle animation that gathers into the logo is given the new dots; the end card's address is dropped.
2. The window. The re-created application window is this app's: its menu bar (instead of a macOS title bar), its left column (New task, Files, Library, Resource center, Schedules,
   Compute), its conversation header (Done, the time, Files), its composer (the placeholder and the tools this app has) and its colours and type (theme.css).
3. Languages. The replay's window labels and the narration prompts can be Chinese (i18n.js translates the window; the prompts and the narration checks are changed below; speech-bridge.mjs
   speaks the Chinese with this app's voices).

The edits are exact text replacements: one that does not find its text raises an error, so that a package that changed is noticed and not half adapted.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from biomni_ui.film.adapted import brand

HERE = Path(__file__).resolve().parent
PRODUCT = brand.PRODUCT
HEADER = "/* Modified by the Micro-Planet Bioscience project (see MODIFICATIONS.md); the original is Apache-2.0, see LICENSE. */\n"

#: Files whose name and brand text are rewritten (relative to the package).
REBRAND = ["dist/index.js", "dist/shared-*.js", "resources/authoring/*.md", "resources/stage/js/*.js", "resources/stage/ui/os-kit.js", "resources/stage/ui/os-session.js",
           "resources/stage/index.html", "resources/replay/*.js", "resources/replay/libs/*.js"]
#: In this order: the longer phrase first.
REBRAND_TEXT = [
    ("An Open-Science agent", f"A {PRODUCT} agent"),
    ("an Open-Science agent", f"a {PRODUCT} agent"),
    ("AIPOCH Open-Science", PRODUCT),
    ("aipoch.com/open-science", ""),
    ("the AI research workbench for reproducible science", "a research workbench for reproducible science"),
    ("The AI research workbench for reproducible science", "A research workbench for reproducible science"),
    ("Open-Science Session (.science)", "Replay (a single HTML file)"),
    ("Open-Science", PRODUCT),
]

#: Exact edits: (file, old text, new text[, how many times]).
PATCHES: list[tuple] = [
    # -- the review of an explanation names the agent: the new name --
    ("dist/index.js", r"/\b(?:an Open[- ]Science agent|(?:the )?Open[- ]Science agent|the agent)\b/i", rf"/\b(?:a {PRODUCT} agent|(?:the )?{PRODUCT} agent|the agent)\b/i"),
    ("dist/index.js", r"/^an Open[- ]Science agent$/i", rf"/^a {PRODUCT} agent$/i"),
    ("dist/index.js", r"const branded = /\bOpen[- ]Science agent\b/i;", rf"const branded = /\b{PRODUCT} agent\b/i;"),
    # -- Chinese narration: sentences end at Chinese marks too, and a sentence is timed by its words' length (a part of a sentence cannot be measured cheaply with this app's voices) --
    ("dist/shared-AXS5Y247.js", "/[.!?;,:][\"’”')]*$/u", "/[.!?;,:。！？；，：、][\"’”')）」』]*$/u", 2),
    ("dist/shared-AXS5Y247.js", """      const boundaries = [0];
      for (let i = 1; i < words.length; i++) {""", """      const boundaries = [0];
      if (synthesizer.estimateOnly) {
        const weight = words.map((w) => Math.max(1, w.replace(/[^一-鿿A-Za-z0-9]/g, "").length) + (/[，。！？；：、,.!?;:]["’”')）」』]*$/u.test(w) ? 1.2 : 0));
        const total = weight.reduce((a, b) => a + b, 0);
        let acc = 0;
        for (let i = 1; i < words.length; i++) {
          acc += weight[i - 1];
          boundaries.push(Math.min(duration, Math.max(boundaries.at(-1), acc / total * duration)));
        }
      } else
      for (let i = 1; i < words.length; i++) {"""),
    ("dist/generation-worker.js", """  const synthesizers = Array.from({ length: generation.speechConcurrency ?? 1 }, (_, lane) => ({
    identity: "kokoro-js-1.2.1/af_heart/q8/speed-1",""", """  const bridged = process.env.FILM_NARRATION === "bridge";
  const synthesizers = Array.from({ length: generation.speechConcurrency ?? 1 }, (_, lane) => ({
    identity: bridged ? "bridge/" + (process.env.FILM_VOICE || "auto") : "kokoro-js-1.2.1/af_heart/q8/speed-1",
    estimateOnly: bridged,"""),
    ("dist/shared-NP3AIOCE.js", r"scene.narration.split(/\s+/).length < 10 * scene.evidenceIds.length",
     r'((scene.narration.match(/[\u4e00-\u9fff]/g) ?? []).length / 2 + scene.narration.replace(/[\u4e00-\u9fff]/g, " ").split(/\s+/).filter(Boolean).length) < 10 * scene.evidenceIds.length'),
    ("dist/index.js", 'lines: [{ caption: "Made with Open-Science." }],', 'lines: [{ caption: process.env.FILM_LANG === "zh" ? "Micro-Planet Bioscience 的研究短片。" : "Made with Open-Science." }],'),
    # -- the window: an icon the sidebar needs --
    ("resources/stage/ui/os-kit.js", "    bot: '<path d=\"M12 8V4H8\"/>",
     "    calendar: '<path d=\"M8 2v4\"/><path d=\"M16 2v4\"/><rect width=\"18\" height=\"18\" x=\"3\" y=\"4\" rx=\"2\"/><path d=\"M3 10h18\"/>',\n    bot: '<path d=\"M12 8V4H8\"/>"),
    # -- the window: this app's left column --
    ("resources/stage/ui/os-kit.js", """          navRow('plus', 'New'),
          navRow('toolbox', 'Customize'),
          navRow('files', 'Files', o.filesOpen),
          navRow('cpu', 'Compute'),
          navRow('bookOpen', 'Library'),
          navRow('store', 'Resource center'),""", """          navRow('plus', 'New task'),
          navRow('files', 'Files', o.filesOpen),
          navRow('bookOpen', 'Library'),
          navRow('store', 'Resource center'),
          navRow('calendar', 'Schedules'),
          navRow('cpu', 'Compute'),"""),
    ("resources/stage/ui/os-kit.js", "              h('span', { class: 'min-w-0 flex-1 truncate' }, o.project),",
     "              h('span', { class: 'min-w-0 flex-1' }, h('span', { class: 'osk-project-label' }, 'Project'), h('span', { class: 'osk-project-name block truncate' }, o.project)),"),
    # -- the window: this app's menu bar instead of a macOS title bar --
    ("resources/stage/ui/os-kit.js", """        { class: 'osk-titlebar' },
        h('span', { class: 'osk-lights' }, h('i'), h('i'), h('i')),
        title ? h('span', { class: 'osk-wintitle' }, title) : null
      ),""", """        { class: 'osk-titlebar' },
        h('b', { class: 'osk-brand' }, 'Micro-Planet Bioscience'),
        ...['File', 'Session', 'View', 'Help'].map((x) => h('span', { class: 'osk-menu' }, x)),
        h('span', { class: 'osk-spacer' }),
        h('span', { class: 'osk-lang' }, h('i', { class: window.FILM_LANG === 'zh' ? 'on' : '' }, '中文'), h('i', { class: window.FILM_LANG === 'zh' ? '' : 'on' }, 'English')),
        h('span', { class: 'osk-ready' }, h('i'), 'Ready'),
        h('span', { class: 'osk-bar-icons' }, icon('search', 'size-3.5'), icon('bell', 'size-3.5'), icon('settings', 'size-3.5'))
      ),"""),
    # -- the conversation header: Done, the time, and the Files button --
    ("resources/stage/ui/os-kit.js", """      o.headerActions !== false && !compact
        ? h(
            'button',
            { type: 'button', 'aria-label': 'Export diagnostics…', class: GHOST8 },
            icon('stethoscope', 'size-4', 1.75)
          )
        : null,""", """      o.headerActions !== false && !compact
        ? h('span', { class: 'osk-done' }, h('span', {}, 'Done'), o.elapsed ? h('span', { class: 'osk-elapsed' }, o.elapsed) : null)
        : null,"""),
    ("resources/stage/ui/os-kit.js", """            icon('ellipsis', 'size-4', 1.75)
          )
        : null
    )
    const comp =""", """            icon('ellipsis', 'size-4', 1.75)
          )
        : null,
      o.headerActions !== false && !compact
        ? h('button', { type: 'button', class: 'osk-files-btn' }, icon('files', 'size-3.5'), 'Files')
        : null
    )
    const comp ="""),
    # -- the composer of the stage kit (explanations) --
    ("resources/stage/ui/os-kit.js", "        : 'Ask anything — / skills · @ files · # sessions · ⌘K search · ↑↓ history')",
     "        : 'Ask a follow-up (Enter to send, @ to cite, / for commands, drop files here)')"),
    # -- the composer of the replay: this app's placeholder, tools and model --
    ("resources/replay/libs/operations-composer-v2.js", "        'Ask anything — / skills · @ files · # sessions · Ctrl+K search · ↑↓ history'",
     "        'Ask a follow-up (Enter to send, @ to cite, / for commands, 1 for the previous question, drop files here)'"),
    ("resources/replay/libs/operations-composer-v2.js", "      const modelName = String(D.agentModel || 'gpt-6.1-sol')", "      const modelName = String(D.agentModel || 'ChatGPT')"),
    ("resources/replay/libs/operations-composer-v2.js", "      const effort = D.agentReasoningEffort || D.reasoningEffort", "      const effort = D.agentReasoningEffort || D.reasoningEffort || 'high'"),
    ("resources/replay/libs/operations-composer-v2.js", """        add,
        controls,
        h('span', { class: 'oc2-flex-space' }),""", """        add,
        controls,
        h('span', { class: 'oc2-tool-label' }, icon('wand-sparkles', 14), 'Optimise the question'),
        h('span', { class: 'oc2-tool-label' }, icon('at-sign', 14), 'Reference files, skills and sessions'),
        h('span', { class: 'oc2-flex-space' }),"""),
    ("resources/replay/generic.js", "      agentModel: C.agent_model || 'gpt-6.1-sol',", "      agentModel: C.agent_model || 'ChatGPT',"),
    # -- the replay window: the project, the session list and the badge --
    ("resources/replay/generic.js", "    project: C.project_title || C.title || 'Research reproduction',", "    project: C.project_title || 'Quick task',"),
    ("resources/replay/generic.js", "        label: 'Active',", "        label: 'Today',"),
    ("resources/replay/generic.js", "    h('span', {}, h('b', {}, 'Open-Science'), ' · Use case')", "    h('span', {}, h('b', {}, 'Open-Science'), ' · Replay')"),
    ("resources/stage/js/stage.js", "      M.profile === 'user' ? ' · Research video' : ' · Use case'", "      M.profile === 'user' ? ' · Research film' : ' · Replay'"),
    # -- the logos: the opening's company mark and separator are gone; the end card keeps its chips, with this app's words --
    ("resources/stage/js/panels.js", "['Open source', 'Model-agnostic', 'Local-first', 'Apache-2.0']", "['Open source', 'Local-first', 'Reproducible']"),
    ("resources/replay/libs/operation-end-card.js", "...['Open source', 'Model-agnostic', 'Local-first', 'Apache-2.0']", "...['Open source', 'Local-first', 'Reproducible']"),
    ("resources/stage/js/panels.js", "alt: 'AIPOCH'", "alt: ''"),
    ("resources/replay/libs/operation-opening.js", "alt: 'AIPOCH'", "alt: ''"),
    ("resources/replay/libs/operation-end-card.js", "alt: 'AIPOCH'", "alt: ''"),
    ("resources/stage/js/panels.js", "user ? 'Made with Open-Science' : 'Science, Open to All'", "user ? 'Made with Open-Science' : 'Research you can replay'"),
    ("resources/replay/libs/operation-end-card.js", "profile === 'user' ? 'Made with Open-Science' : 'Science, Open to All'", "profile === 'user' ? 'Made with Open-Science' : 'Research you can replay'"),
]

#: Appended to a file: (package file, a file of this folder).
APPENDS = [
    ("resources/stage/ui/os-kit.css", "theme.css"),
    ("resources/replay/player.css", "replay.css"),
    ("resources/stage/ui/os-kit.js", "i18n.js"),
]

#: Regular expressions: (file, pattern, replacement function result): the dots of the logo animation.
DOTS_FILES = ["resources/stage/js/panels.js", "resources/replay/libs/operation-end-card.js"]


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _expand(package: Path, patterns: list[str]) -> list[Path]:
    out: list[Path] = []
    for pat in patterns:
        out += [p for p in sorted(package.glob(pat)) if p.is_file()]
    return out


def adapt(package: Path) -> None:
    """Makes the copy of the package at `package` into the adapted film maker. Raises ValueError when an edit's text is not found."""
    # 1. exact edits, before the name is rewritten (some of them look for the original name)
    for patch in PATCHES:
        file, old, new = patch[0], patch[1], patch[2]
        target = package / file
        text = _read(target)
        if old not in text:
            raise ValueError(f"The adapted film maker could not be made: {file} does not contain {old[:70]!r}.")
        target.write_text(text.replace(old, new, patch[3] if len(patch) > 3 else 1), encoding="utf-8")
    # 2. the dots of the logo animation
    for file in DOTS_FILES:
        target = package / file
        text = _read(target)
        new_text, n = re.subn(r"const LOGO_DOTS = \[.*?\n  \]", lambda _m: "const LOGO_DOTS = " + brand.dots_js(), text, count=1, flags=re.S)
        if n != 1:
            raise ValueError(f"The adapted film maker could not be made: {file} has no LOGO_DOTS.")
        target.write_text(new_text, encoding="utf-8")
    # 3. the name, everywhere the viewer or the model meets it
    for target in _expand(package, REBRAND):
        text = _read(target)
        for old, new in REBRAND_TEXT:
            text = text.replace(old, new)
        target.write_text(text, encoding="utf-8")
    # 4. the logos
    logos = package / "resources" / "stage" / "brand" / "logos"
    (logos / "open-science-symbol-black.svg").write_text(brand.symbol_svg(), encoding="utf-8")
    (logos / "open-science-lockup-black.svg").write_text(brand.lockup_svg(), encoding="utf-8")
    (logos / "aipoch-logo-primary.svg").write_text(brand.blank_svg(), encoding="utf-8")
    # 5. the palette and the type
    tokens_path = package / "resources" / "stage" / "tokens.json"
    tokens = json.loads(_read(tokens_path))
    tokens["color"].update({"canvas": "#F4F2EC", "surface": "#FFFFFF", "surfaceSubtle": "#FAF9F6", "ink": "#1E1C17", "text2": "#6A6555", "muted": "#6A6555", "border": "#E6E2D8",
                            "action": "#1E1C17", "gold": "#2B6B5A", "goldSoft": "#9CCBB9", "accentText": "#225646", "accentSoft": "#E0EEE8", "badgeBorder": "#D6D0C1", "paper": "#FFFFFF"})
    tokens["font"].update({"serif": "'Segoe UI Variable Display', 'Segoe UI', 'PingFang SC', 'Microsoft YaHei UI', Inter, sans-serif",
                           "sans": "'Segoe UI Variable Text', 'Segoe UI', 'PingFang SC', 'Microsoft YaHei UI', Inter, sans-serif"})
    if isinstance(tokens.get("brand"), dict):
        tokens["brand"].update({"company": "", "product": PRODUCT})
    tokens_path.write_text(json.dumps(tokens, indent=2, ensure_ascii=False), encoding="utf-8")
    # 6. the styles and the translations
    for file, ours in APPENDS:
        target = package / file
        target.write_text(_read(target) + "\n" + _read(HERE / ours) + "\n", encoding="utf-8")
    # 7. the notice that the files were changed (the package's LICENSE stays with the copy)
    (package / "MODIFICATIONS.md").write_text(_read(HERE / "MODIFICATIONS.md"), encoding="utf-8")
    for target in _expand(package, ["dist/index.js", "resources/stage/js/*.js", "resources/replay/*.js", "resources/replay/libs/*.js", "resources/stage/ui/os-kit.js"]):
        text = _read(target)
        if not text.startswith(HEADER):
            target.write_text(HEADER + text, encoding="utf-8")
