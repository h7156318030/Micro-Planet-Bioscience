// What a Chinese film needs from the model's text. The film maker counts, times and shows captions word by word, and finds the words by splitting on spaces; Chinese has none. So the
// model writes ordinary Chinese, and here the narration and captions are cut into words (with the platform's own segmenter) and joined with spaces, before the film maker reads them.
// The spaces are never heard (speech_worker.py takes them out) and never seen (the player closes the gaps between Chinese words).

const CJK = /[㐀-鿿豈-﫿]/u
const segmenter = new Intl.Segmenter('zh', { granularity: 'word' })

const OPEN = /^[“‘（《「『【〈([]+$/u
const CLOSE_LEAD = /^([，。！？；：、,.!?;:）」』】》”’)\]]*)([\s\S]*)$/u

/** The text with a space between its words: between two Chinese words, and between a Chinese word and a Latin one. Latin text keeps its own spaces and is not cut (CAR-T stays one
 *  word); a mark stays attached to the word before it, and an opening bracket or quote to the word after it. */
export function segmentWords(text) {
  if (typeof text !== 'string' || !CJK.test(text)) return text
  const tokens = []
  let pending = '' // opening marks waiting for the next word
  const push = (word) => {
    tokens.push(pending + word)
    pending = ''
  }
  for (const part of text.split(/([㐀-鿿豈-﫿]+)/u)) {
    if (!part) continue
    if (CJK.test(part)) {
      for (const { segment, isWordLike } of segmenter.segment(part)) if (isWordLike) push(segment)
      continue
    }
    for (const piece of part.split(/(\s+)/u)) {
      if (!piece || /^\s+$/u.test(piece)) continue
      if (/[\p{L}\p{N}]/u.test(piece)) {
        const [, lead, rest] = CLOSE_LEAD.exec(piece)
        if (lead) {
          if (tokens.length) tokens[tokens.length - 1] += lead
          else pending += lead
        }
        push(rest)
      } else if (OPEN.test(piece)) pending += piece
      else if (tokens.length) tokens[tokens.length - 1] += piece
      else tokens.push(piece)
    }
  }
  if (pending) tokens.push(pending)
  return tokens.join(' ')
}

const cutFences = (raw) => raw.trim().replace(/^```(?:json)?\s*\n([\s\S]*?)\n```$/u, '$1')

/** The model's answer when it is a script (a replay's scenes with narration, or an explanation's scenes with caption and say lines): its spoken text segmented. Anything else (the
 *  JavaScript of an animation, a review) is returned as it came. */
export function segmentScript(answer) {
  let data
  try {
    data = JSON.parse(cutFences(answer))
  } catch {
    return answer
  }
  if (!data || !Array.isArray(data.scenes)) return answer
  for (const scene of data.scenes) {
    if (typeof scene.narration === 'string') scene.narration = segmentWords(scene.narration)
    for (const line of Array.isArray(scene.lines) ? scene.lines : []) {
      if (typeof line.caption === 'string') line.caption = segmentWords(line.caption)
      if (typeof line.say === 'string') line.say = segmentWords(line.say)
    }
  }
  return JSON.stringify(data)
}

/** What the model is told in a Chinese film, besides the package's own prompt (which is written for English): the language, how lengths are counted, and what stays as it is. */
export const NOTE = [
  'LANGUAGE OVERRIDE (this film is in Chinese): write every caption, every spoken line, every title and every on-screen sentence in natural Simplified Chinese (简体中文), for a Chinese-speaking scientist.',
  'Keep numbers, units, gene, protein, drug and software names, identifiers and code in their original Latin form. Do not put spaces between Chinese characters.',
  'Every length limit in this prompt that counts words counts Chinese by phrase: about 1.5 characters make one word, so "130–180 words" means about 200–280 Chinese characters in all, and "15–40 words" a line of 25–60 characters.',
  'Sentences must end with a Chinese full stop, question mark or exclamation mark. Name the agent as "the agent" (智能体); do not introduce it by an English brand phrase.',
].join('\n')

/** The package's prompt, told that the film is Chinese. */
export const inChinese = (system) => system.replace(/\bEnglish\b/g, 'Simplified Chinese') + '\n\n' + NOTE
