/** The pieces of an answer that name a source (a PMID, a DOI, an address), found by pattern, and which of them name the same work. Pure (no imports from the app), so that
 *  `web/tests/` can run it: see cite-tokens.test.mts. citations.ts numbers the sources with these. */

// What ends an address or a DOI: a space, a bracket or quote (ASCII or full-width), CJK punctuation, a vertical bar used as a separator (| or ｜, which the model writes
// between sources in one line), a backslash, or the ** that closes bold text. A ";" or "," ends it too when what follows is a space, the end, or the next address or DOI:
// "https://a.org/x;https://b.org/y" is two addresses, not one that cannot be opened.
const STOP = "\\s\"'<>)\\]}，。；、（）【】《》［］“”‘’：*|｜\\\\";
const NEXT = "(?:\\s|$|https?:\\/\\/|10\\.\\d{4,9}\\/)";
const URL_CHAR = `(?:(?![;,]${NEXT})(?!https?:\\/\\/)[^${STOP}])`;
const DOI_CHAR = `(?:(?![;,]${NEXT})(?!10\\.\\d{4,9}\\/)[^${STOP}])`;

const DOI_SEG = `(?:(?![;,]${NEXT})(?!10\\.\\d{4,9}\\/)[^(${STOP}])`;

export const URL_RE = new RegExp(`https?:\\/\\/${URL_CHAR}+`, "g");
export const DOI_RE = new RegExp(`\\b10\\.\\d{4,9}\\/(?:${DOI_SEG}+|\\(${DOI_SEG}+\\))+`, "g");
export const PMID_RE = /PMID[:\s]*(\d{6,9})/g;

export const trimEnd = (s: string) => s.replace(/[.,;:]+$/, "");

// A model often dresses an identifier up: "PMID **41602161**", "**PMID**: 41602161", "PMID：41602161", "PMID `41602161`", "PMIDs 41602161、38164158". The patterns above
// need the label and the number side by side, so such a mention got no chip, no entry in the reference list and no check. normalizeIds writes each of them plainly.
const SP = "[ \\t\\u00a0\\u3000]";
const MARKS = "(?:\\*\\*|__|\\*|_|`)";
const DRESSED = new RegExp(
  `((?:${MARKS})*)(?<![A-Za-z0-9])(PMIDs?|DOI)((?:${SP}|${MARKS}|[:：#]|(?:ID|编?号)(?![A-Za-z]))*?)(\\d{6,9}(?!\\d)|10\\.\\d{4,9}\\/(?:(?!\`|__)${DOI_CHAR})+)((?:${MARKS})*)`,
  "gi",
);
// More numbers after the first one ("PMID 1, 2 and 3"). Seven or eight digits only, so a year or a sample size that follows is not read as a paper.
const MORE = new RegExp(`(PMID \\d{6,9})${SP}*(,|，|、|;|；|和|及|与|and(?![A-Za-z])|&)${SP}*((?:\\*\\*|__|\`)?)(\\d{7,8})(?![\\d.%]|${SP}*(?:例|个|名|人|条|次))\\3`, "gi");

function plainOne(whole: string, lead: string, label: string, gap: string, id: string, trail: string): string {
  // A plain gap ("PMID 123", "PMID: 123", also with bold around the whole mention) is already readable.
  if (!/[*_`：#]|ID|号/i.test(gap) && label.toUpperCase() !== "PMIDS") return whole;
  // Emphasis marks are only taken away in pairs: one left over belongs to a longer span, which must stay closed.
  const marks = [lead, gap, trail].flatMap((s) => s.match(/\*\*|__|\*|_|`/g) ?? []); // each part on its own: two single stars on either side are not one "**"
  let before = "";
  let after = "";
  for (const kind of new Set(marks)) {
    if (marks.filter((m) => m === kind).length % 2 === 0) continue;
    const opening = lead.includes(kind) || /(?:^|[ \t 　:：])(?:\*\*|__|\*|_|`)$/.test(gap);
    if (opening) before += kind;
    else after += kind;
  }
  const name = label.toUpperCase().startsWith("PMID") ? "PMID" : "DOI";
  return `${before}${name} ${id}${after}`;
}

/** The answer with every dressed-up PMID / DOI mention written plainly ("PMID 123"). Fenced code blocks are left as they are. */
export function normalizeIds(text: string): string {
  return text
    .split(/(```[\s\S]*?```)/g)
    .map((part, i) => {
      if (i % 2 === 1) return part;
      let out = part.replace(DRESSED, plainOne);
      for (let n = 0; n < 8; n++) {
        const next = out.replace(MORE, (_all, first: string, sep: string, _mark: string, id: string) => `${first}${/^[a-z&]/i.test(sep) ? ` ${sep} ` : /^[,;]$/.test(sep) ? `${sep} ` : sep}PMID ${id}`);
        if (next === out) break;
        out = next;
      }
      return out;
    })
    .join("");
}

/** The search tool appends ?utm_source=openai to the links it hands over; the same page without it is the same source. */
export const nu = (u: string) => u.replace(/\?utm_source=openai&/g, "?").replace(/[?&]utm_source=openai(?=&|#|$)/g, "");

// "DOI:" in front of a DOI is swallowed too, so the marker replaces the whole mention.
export const TOKEN_RE = new RegExp(`${PMID_RE.source}|(?:DOI[:：\\s]*)?(${DOI_RE.source})|(${URL_RE.source})`, "g");

/** The key of a mention (pmid:123, doi:10.x/y or url:https://…): a PubMed or doi.org address is the PMID or DOI it carries. */
export function mentionKey(pmid: string | undefined, doi: string | undefined, url: string | undefined): string | null {
  if (pmid) return `pmid:${pmid}`;
  if (doi) return `doi:${trimEnd(doi)}`;
  if (url) {
    const u = nu(trimEnd(url));
    const pm = /pubmed\.ncbi\.nlm\.nih\.gov\/(\d{4,9})/.exec(u);
    if (pm) return `pmid:${pm[1]}`;
    const dm = /(?:dx\.)?doi\.org\/(10\.\d{4,9}\/\S+)/.exec(u);
    if (dm) return `doi:${dm[1]}`;
    return `url:${u}`;
  }
  return null;
}

/** Only these lie between two mentions of one work: spaces, separators, emphasis marks, brackets and a dash. */
const BETWEEN = /^[\s;；,，、/·|*_()（）[\]—–-]*$/;

/**
 * A PMID and a DOI written next to each other ("PubMed 43034827; doi.org/10.1016/j.omton.2026.01.001") name the same paper: the DOI is an alias of the PMID, so the
 * paper is one reference (one chip), with the DOI kept to show beside it. Pairs are taken from the left, and each mention is in one pair at most.
 * Returns doi key -> pmid key, and pmid key -> the DOI itself.
 */
export function pairIds(text: string): { alias: Map<string, string>; doiOf: Map<string, string> } {
  const alias = new Map<string, string>();
  const doiOf = new Map<string, string>();
  const found = [...text.matchAll(TOKEN_RE)]
    .map((m) => ({ key: mentionKey(m[1], m[2], m[3]), start: m.index ?? 0, end: (m.index ?? 0) + m[0].length }))
    .filter((x): x is { key: string; start: number; end: number } => x.key !== null);
  for (let i = 0; i + 1 < found.length; i++) {
    const a = found[i];
    const b = found[i + 1];
    const kinds = [a.key.slice(0, 4), b.key.slice(0, 4)].sort().join("+");
    if (kinds !== "doi:+pmid" || !BETWEEN.test(text.slice(a.end, b.start))) continue;
    const pmid = a.key.startsWith("pmid:") ? a.key : b.key;
    const doi = a.key.startsWith("doi:") ? a.key : b.key;
    if (alias.has(doi.toLowerCase()) || doiOf.has(pmid)) continue;
    alias.set(doi.toLowerCase(), pmid);
    doiOf.set(pmid, doi.slice(4));
    i++; // both are used
  }
  return { alias, doiOf };
}
