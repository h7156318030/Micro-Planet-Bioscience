// Makes a research film with the research-film package (third_party/aipoch/package, installed with its libraries by the film component). Run by biomni_ui/film/aipoch.py:
//   node run.mjs <config.json>
// config.json: { directory, package, modelRoot, revision, language, voice, python, root }
//   directory  the job directory: it holds session.json (the frozen source) and files/, and receives the film
//   package    the installed package to run: the standard one, or the adapted one (see biomni_ui/film/component.py)
//   modelRoot / revision   where the narration voice (Kokoro, English) is installed
//   language   "en" (the package's own narration) or "zh" (narration made by this app's Chinese voices, see speech-bridge.mjs)
// The model calls are not made here: each one is sent to the parent as a JSON line on stdout ({"type":"infer","id","system","payload"}) and the answer comes back on stdin
// ({"id","text"} or {"id","error"}). Progress and the result go out the same way.
import { createInterface } from 'node:readline'
import { readFile, mkdir } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const config = JSON.parse(await readFile(process.argv[2], 'utf8'))
const film = await import(pathToFileURL(path.join(config.package, 'dist', 'index.js')).href)
const { createResearchFilmAuthor, createResearchVideoGenerator, generateResearchFilm, researchFilmResources } = film

const out = (message) => process.stdout.write(JSON.stringify(message) + '\n')
const chinese = Boolean(config.language && config.language !== 'en')
if (chinese) {
  // read by the film maker's worker threads: the narration is bridged to this app's voices, and the closing line is Chinese
  process.env.FILM_NARRATION = 'bridge'
  process.env.FILM_VOICE = config.voice || 'auto'
  process.env.FILM_LANG = 'zh'
}
const { inChinese, segmentScript } = await import(pathToFileURL(path.join(here, 'chinese.mjs')).href)

const pending = new Map()
let nextId = 1
createInterface({ input: process.stdin }).on('line', (line) => {
  let message
  try {
    message = JSON.parse(line)
  } catch {
    return
  }
  if (message.type === 'cancel') controller.abort()
  const waiting = pending.get(message.id)
  if (!waiting) return
  pending.delete(message.id)
  if (message.error) waiting.reject(new Error(message.error))
  else waiting.resolve(chinese ? segmentScript(String(message.text ?? '')) : String(message.text ?? ''))
})

const controller = new AbortController()
const infer = (_source, system, payload, signal) =>
  new Promise((resolve, reject) => {
    const id = nextId++
    pending.set(id, { resolve, reject })
    signal?.addEventListener('abort', () => {
      pending.delete(id)
      reject(new Error('cancelled'))
    })
    out({ type: 'infer', id, system: chinese ? inChinese(system) : system, payload })
  })

try {
  const source = JSON.parse(await readFile(path.join(config.directory, 'session.json'), 'utf8'))
  const temporaryRoot = path.join(config.directory, 'tmp')
  await mkdir(temporaryRoot, { recursive: true })
  const options = { temporaryRoot }
  if (chinese) {
    // the narration is made by the app's own voices, not by the package's English voice
    const { createSpeechProcess } = await import(pathToFileURL(path.join(here, 'speech-bridge.mjs')).href)
    options.createSpeechProcess = () => createSpeechProcess(config)
  }
  const generate = createResearchVideoGenerator(options)
  const author = createResearchFilmAuthor(infer)
  // the package's review of an English script (the agent's name, the exact closing line) is not for a Chinese one
  if (chinese) delete author.reviewScript
  const result = await generateResearchFilm({
    source,
    directory: config.directory,
    author,
    generate,
    signal: controller.signal,
    modelDirectory: path.join(config.modelRoot, config.revision),
    modelRevision: config.revision,
    engineDirectory: researchFilmResources().stageDirectory,
    onProgress: (progress) => out({ type: 'progress', progress }),
  })
  out({ type: 'result', result })
  process.exit(0)
} catch (error) {
  out({ type: 'error', message: error instanceof Error ? error.message : String(error) })
  process.exit(1)
}
