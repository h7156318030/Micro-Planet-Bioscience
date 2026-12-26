/** The number and citation check on an answer (the background reviewer's first check, 2026-11-13). Every number the answer states should
 *  appear in what the tools returned for the same task, and so should every PMID and DOI it cites; a figure or a reference that appears
 *  nowhere in the tool output is listed under the answer, so the reader can see which were not read from a source. This is a text check:
 *  it needs no model call, and it can be wrong in both directions (a number written differently in the source is reported; a
 *  coincidental match is not). */

// A number with optional decimals and a unit or percent sign. Thousands separators are allowed ("1,234").
const NUMBER = /(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?(?:\s?(%|bp|kb|mb|nm|µm|μm|um|kda|da|mg|ml|μl|µl|ms|min|h|x|×))?(?!\w)/gi;

// A PMID ("PMID: 43014307", "PMID 43014307") or a DOI ("10.1038/s41586-020-2649-2"). A DOI ends before punctuation that follows it in prose.
const CITATION = /\bPMID[:\s]*(\d{6,9})(?!\d)|\b(10\.\d{4,9}\/[^\s"'<>)\]}，。；、（）【】《》［］“”‘’：*|｜\\]+)/gi;

// Dates and clock times are not figures taken from a source: the day a search was run is the app's own ("检索日期：2026-11-26"), and was reported as "26 not found".
const DATE = /(?<![\w.])(?:19|20)\d{2}\s?(?:[-/.]|年)\s?\d{1,2}(?:(?:\s?(?:[-/.]|月)\s?\d{1,2}(?:\s?日)?)|\s?月)?|(?<![\d.])\d{1,2}\s?月\s?\d{1,2}\s?日|(?<![\d.])\d{1,2}:\d{2}(?::\d{2})?(?![\d.])|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2}(?:\s*,\s*(?:19|20)\d{2})?\b|\b\d{1,2}\s+(?:january|february|march|april|may|june|july|august|september|october|november|december)\b/gi;

/** Numbers that carry no claim: years, list numbers and small counts. */
function skip(raw: string, intPart: string, dec: string | undefined): boolean {
  if (dec) return false;
  const n = Number(intPart.replace(/,/g, ""));
  if (intPart.length === 4 && n >= 1900 && n <= 2100) return true; // a year
  if (n < 10 && !raw.includes("%")) return true; // one-digit counts and list items
  return false;
}

// Section and step numbers are labels, not claims: "3.2 Design" at the start of a line (also after a list or heading mark, or in bold), and "step 4.5", "section 3.2", "§3.2", "Figure 2.1", "图 2.1" in prose.
const OUTLINE_LINE = /^[ 	]*(?:[#>*+-]+[ 	]*)?(?:\*\*|__)?\d+(?:\.\d+){1,3}[.)、:：]?(?:\*\*|__)?(?=[ 	　])/gm;
const LABELLED = /(?:步骤|阶段|章节|小节|部分|节|章|第|section|sections|step|steps|stage|chapter|part|§|fig\.?|figure|table|图|表)[ 	]*\d+(?:\.\d+){0,3}(?:[-–~、,，][ 	]*\d+(?:\.\d+){0,3})*/gi;
// "3.2, 3.3, 4.2" and the like: a run of dotted numbers with no unit is an outline
const OUTLINE_RUN = /(?<![\w.])\d{1,2}\.\d{1,2}(?:[ 	]*[,，、/][ 	]*\d{1,2}\.\d{1,2}){2,}(?![\w.])/g;

/** The citations an answer makes, as it writes them ("PMID 43014307", "10.1038/..."), each with the key the sources must contain. */
export function citationsIn(text: string): { written: string; key: string; pmid: boolean }[] {
  const found = new Map<string, { written: string; key: string; pmid: boolean }>();
  for (const m of text.matchAll(CITATION)) {
    const written = m[0].trim();
    if (m[1]) {
      found.set(`pmid:${m[1]}`, { written, key: m[1], pmid: true });
    } else if (m[2]) {
      const doi = m[2].replace(/[.,;:]+$/, "").toLowerCase();
      found.set(`doi:${doi}`, { written: written.replace(/[.,;:]+$/, ""), key: doi, pmid: false });
    }
  }
  return [...found.values()];
}

// Scientific notation (e.g. `1.4×10⁻⁴`, `2.6 x 10^-4`, `3.3e-4`) is matched as one whole expression, never split into bare mantissa `1.4`.
const SCI_NOTATION = /(?<![\w.])\d+(?:\.\d+)?\s*(?:[×xX*]\s*10(?:\s*\^?\s*[-−+]?\s*\d+|[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]+)|[eE][-+]?\d+)/g;

/** The distinct numbers an answer states, each as the answer writes it ("1,234", "45 mg", "92.5%"). Two spellings of the same
 *  number and unit count once. Code, links and citations are not claims: their numbers are identifiers, dates or paths. */
export function numbersIn(text: string): string[] {
  const prose = text
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/`[^`]*`/g, " ")
    .replace(/\]\([^)]*\)/g, "] ")
    .replace(/https?:\/\/\S+/g, " ")
    .replace(CITATION, " ")
    .replace(DATE, " ")
    .replace(SCI_NOTATION, " ")
    .replace(OUTLINE_LINE, " ")
    .replace(OUTLINE_RUN, " ")
    .replace(LABELLED, " ");
  const found = new Map<string, string>();
  for (const m of prose.matchAll(NUMBER)) {
    const [raw, intPart, dec, unit] = m;
    if (skip(raw, intPart, dec)) continue;
    const key = intPart.replace(/,/g, "") + (dec ?? "") + (unit ? unit.toLowerCase() : "");
    if (!found.has(key)) found.set(key, raw.trim());
  }
  return [...found.values()];
}

/** The digits of a written number: "1,234 cells" becomes "1234", "92.5%" becomes "92.5". */
export function digitsOf(written: string): string {
  return (written.match(/\d[\d,]*(?:\.\d+)?/)?.[0] ?? "").replace(/,/g, "");
}

/** The numbers and citations of the answer that the sources do not contain. `sources` is the text the tools returned for the task. */
export function untraceable(answer: string, sources: string[]): { checked: number; missing: string[] } {
  const numbers = sources.includes(NOT_KEPT) ? [] : numbersIn(answer); // part of what the model read was not kept: no figure can be called missing
  const citations = citationsIn(answer);
  // "1,234" in a source matches "1234" in the answer
  const corpus = sources.join("\n").replace(/,(?=\d{3}\b)/g, "");
  const lower = corpus.toLowerCase();
  // Collect numeric values from tool outputs so derived differences (e.g. 19.5 - 3.1 = 16.4) and %/decimal conversions (0.674 -> 67.4%) do not false-positive.
  const sourceNums: number[] = [];
  if (corpus.length > 0 && numbers.length > 0) {
    const seenVals = new Set<number>();
    for (const m of corpus.matchAll(/(?<![\w.])\d+(?:\.\d+)?(?![\w.])/g)) {
      const v = Number(m[0]);
      if (Number.isFinite(v) && v >= 0 && v < 10000 && !seenVals.has(v)) {
        seenVals.add(v);
        sourceNums.push(v);
        if (sourceNums.length >= 250) break;
      }
    }
  }
  const isDerived = (written: string): boolean => {
    const d = digitsOf(written);
    if (!d) return false;
    const v = Number(d);
    if (!Number.isFinite(v) || sourceNums.length === 0) return false;
    // Percentage vs decimal equivalent (e.g. 67.4% <-> 0.674)
    if (written.includes("%")) {
      const dec = v / 100;
      if (sourceNums.some((s) => Math.abs(s - dec) <= 0.0015)) return true;
    }
    // Simple arithmetic difference between two source numbers (e.g. treatment vs placebo: 19.5 - 3.1 = 16.4)
    if (sourceNums.length >= 2 && v > 0 && v < 1000) {
      for (let i = 0; i < sourceNums.length; i++) {
        const a = sourceNums[i];
        for (let j = i + 1; j < sourceNums.length; j++) {
          if (Math.abs(Math.abs(a - sourceNums[j]) - v) <= 0.055) return true;
        }
      }
    }
    return false;
  };
  const missingNumbers = numbers.filter((written) => !corpus.includes(digitsOf(written)) && !isDerived(written));
  const missingCitations = citations
    .filter((c) => (c.pmid ? !new RegExp(`(?<!\\d)${c.key}(?!\\d)`).test(corpus) : !lower.includes(c.key)))
    .map((c) => c.written);
  const missing = [...missingCitations, ...missingNumbers];
  return { checked: numbers.length + citations.length, missing: missing.slice(0, 12) };
}

/** Stands among the sources of a task whose search results were shown to the model but not kept in full (tasks run before they were). */
export const NOT_KEPT = "\u0000search-text-not-kept";

type Event = { type: string; text?: string; results?: { title?: string; url?: string; snippet?: string }[] };

/** The text a task's answer can have taken figures from: what its commands printed, what its searches returned, and (once a tool ran) the question itself, whose numbers are the
 *  researcher's own. Empty when no tool ran: then nothing is checked. */
export function observationTexts(events: Event[], question = ""): string[] {
  const out: string[] = [];
  let unkept = false;
  for (const e of events) {
    if (e.type === "observation" && e.text) out.push(e.text);
    else if (e.type === "tool") {
      const listed = (e.results ?? []).map((r) => `${r.title ?? ""} ${r.url ?? ""} ${r.snippet ?? ""}`).join("\n");
      if (e.results?.length && !e.text) unkept = true;
      const text = [e.text ?? "", listed].filter(Boolean).join("\n");
      if (text) out.push(text);
    }
  }
  if (!out.length) return out;
  return [...out, ...(question ? [question] : []), ...(unkept ? [NOT_KEPT] : [])];
}
