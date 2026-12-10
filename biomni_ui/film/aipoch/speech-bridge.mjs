// The narration of a Chinese film: the film maker asks its speech process for the audio of a text (synthesize, or measure-duration), and the process here answers it with this app's
// voices instead of the package's English voice. The voices are in Python (biomni_ui/film/speech.py): this file forks the process the film maker expects (speech-child.mjs), and
// that process talks to a Python worker (biomni_ui/film/speech_worker.py) over standard input and output.
import { fork } from 'node:child_process'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))

/** The ChildProcess the film maker uses for narration (it speaks the same messages as the package's own speech process). */
export function createSpeechProcess(config) {
  return fork(path.join(here, 'speech-child.mjs'), [], {
    env: { ...process.env, FILM_PYTHON: config.python, FILM_ROOT: config.root, FILM_LANGUAGE: config.language, FILM_VOICE: config.voice || 'auto', NODE_OPTIONS: undefined },
    execArgv: [],
    serialization: 'advanced',
    stdio: ['ignore', 'ignore', 'ignore', 'ipc'],
  })
}
