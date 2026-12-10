// The speech process of a Chinese film (forked by speech-bridge.mjs). It answers the film maker's requests, one message each:
//   { kind: 'synthesize' | 'measure-duration', lane, text, input }
// with
//   { kind: 'speech-result', lane, audio: { samples: Float32Array, sampleRate } }   or   { kind: 'speech-duration', lane, duration }   or   { kind: 'error', lane, message }
// The audio comes from the Python worker (biomni_ui.film.speech_worker): one JSON line in ({id, text, language, voice}), one out ({id, wav: base64 WAV} or {id, error}).
import { spawn } from 'node:child_process'
import { createInterface } from 'node:readline'

const python = process.env.FILM_PYTHON
const language = process.env.FILM_LANGUAGE || 'zh'
const voice = process.env.FILM_VOICE || 'auto'

const worker = spawn(python, ['-m', 'biomni_ui.film.speech_worker'], {
  cwd: process.env.FILM_ROOT,
  env: { ...process.env, PYTHONIOENCODING: 'utf-8' },
  stdio: ['pipe', 'pipe', 'ignore'],
  windowsHide: true,
})
const waiting = new Map()
let nextId = 1
createInterface({ input: worker.stdout }).on('line', (line) => {
  let reply
  try {
    reply = JSON.parse(line)
  } catch {
    return
  }
  const w = waiting.get(reply.id)
  if (!w) return
  waiting.delete(reply.id)
  if (reply.error) w.reject(new Error(reply.error))
  else w.resolve(reply.wav)
})
worker.on('exit', () => {
  for (const w of waiting.values()) w.reject(new Error('The voice worker stopped.'))
  waiting.clear()
})

const disconnect = () => {
  try {
    worker.kill()
  } catch {
    // already gone
  }
  process.exit(0)
}
process.once('disconnect', disconnect)

const speak = (text) =>
  new Promise((resolve, reject) => {
    const id = nextId++
    waiting.set(id, { resolve, reject })
    worker.stdin.write(JSON.stringify({ id, text, language, voice }) + '\n')
  })

/** A 16-bit PCM WAV as the samples (-1..1) and the sample rate. */
function decodeWav(base64) {
  const bytes = Buffer.from(base64, 'base64')
  const sampleRate = bytes.readUInt32LE(24)
  const channels = bytes.readUInt16LE(22)
  let at = 12
  while (at + 8 <= bytes.length && bytes.toString('ascii', at, at + 4) !== 'data') at += 8 + bytes.readUInt32LE(at + 4)
  const length = Math.min(bytes.readUInt32LE(at + 4), bytes.length - at - 8)
  const count = Math.floor(length / 2 / channels)
  const samples = new Float32Array(count)
  for (let i = 0; i < count; i++) samples[i] = bytes.readInt16LE(at + 8 + i * 2 * channels) / 32768
  return { samples, sampleRate }
}

process.on('message', async (request) => {
  const { kind, lane, text } = request
  try {
    const audio = decodeWav(await speak(text))
    if (kind === 'measure-duration') process.send({ kind: 'speech-duration', lane, duration: audio.samples.length / audio.sampleRate })
    else process.send({ kind: 'speech-result', lane, audio })
  } catch (error) {
    process.send({ kind: 'error', lane, message: error instanceof Error ? error.message : String(error) })
  }
})
