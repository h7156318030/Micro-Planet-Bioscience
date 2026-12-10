"""What the film tests share: a small session, and a stand-in for the Node film maker (a script that speaks run.mjs's protocol), so that the tests use no model, no voice and no network."""

from __future__ import annotations

from pathlib import Path

CONVERSATION = {
    "id": "c1", "title": "Quantile versus median normalisation", "project_id": "quick",
    "tasks": [{"id": "t1", "prompt": "Compare quantile and median normalisation on the three cohorts.", "created": 100.0, "events": [
        {"type": "status", "state": "running", "ts": 100.1},
        {"type": "plan", "steps": [{"text": "Load the cohorts", "status": "done"}, {"text": "Fit both methods", "status": "todo"}], "ts": 100.2},
        {"type": "reasoning", "text": "I will load the cohorts first.", "ts": 100.3},
        {"type": "code", "language": "python", "code": "# Load the three cohorts\ndf = load('a')\nprint(df.shape)", "ts": 101.0},
        {"type": "observation", "text": "(1204, 18)", "elapsed": 0.4, "artifacts": [], "ts": 101.5},
        {"type": "code", "language": "python", "code": "# Fit both methods\nres = fit(df)\nprint(res)", "ts": 102.0},
        {"type": "observation", "text": "quantile: R2 0.91\nmedian: R2 0.84", "elapsed": 2.1, "artifacts": [{"name": "fit.png", "path": "ws/fit.png", "kind": "image"}], "ts": 104.1},
        {"type": "answer", "text": "Quantile normalisation fits better: **R2 0.91** against 0.84. It held on all three cohorts.", "ts": 105.0},
        {"type": "done", "ts": 105.1},
    ]}],
}

# A film maker that answers the way run.mjs does, for the tests of aipoch.run: it reads config.json, asks one model question, reports progress and returns a result. The result's
# player and source files are written next to the job so that jobs.py has something to copy.
FAKE_MAKER = r"""
import { createInterface } from 'node:readline'
import { readFile, writeFile, mkdir } from 'node:fs/promises'
import path from 'node:path'
const config = JSON.parse(await readFile(process.argv[2], 'utf8'))
const out = (m) => process.stdout.write(JSON.stringify(m) + '\n')
const lines = createInterface({ input: process.stdin })[Symbol.asyncIterator]()
const mode = process.env.FAKE_MAKER_MODE || 'ok'
out({ type: 'progress', progress: { phase: 'writing' } })
if (mode === 'cancel') { await new Promise((r) => setTimeout(r, 60000)) }
if (mode === 'fail') { out({ type: 'error', message: 'The model refused.' }); process.exit(1) }
out({ type: 'infer', id: 1, system: 'SYSTEM for ' + config.language + '/' + config.package.split(/[\\/]/).pop(), payload: { hello: 'world' } })
const reply = JSON.parse((await lines.next()).value)
out({ type: 'progress', progress: { phase: 'voice', completed: 1, total: 2 } })
const dir = path.join(config.directory, 'output')
await mkdir(dir, { recursive: true })
await writeFile(path.join(dir, 'player.html'), '<!doctype html><html lang="en"><meta charset="utf-8"><title>Operation replay</title><body>player</body></html>')
await writeFile(path.join(dir, 'sources.zip'), 'zip')
out({ type: 'result', result: { playerPath: path.join(dir, 'player.html'), sourcePath: path.join(dir, 'sources.zip'), duration: 12.5, title: 'Said: ' + reply.text } })
process.exit(0)
"""


def write_fake_maker(folder: Path) -> Path:
    path = folder / "fake-maker.mjs"
    path.write_text(FAKE_MAKER, encoding="utf-8")
    return path
