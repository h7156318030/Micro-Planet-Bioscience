/**
 * Natural, non-mechanical source linking for well-formed biomedical identifiers (NCT, PMC, ChEMBL, UniProt, PDB, arXiv)
 * and clickable inline links for generated deliverable artifact filenames.
 * Skips fenced code blocks, inline code, and existing markdown links so formatting is never broken.
 */

const SPLIT_PROTECTED = /(```[\s\S]*?```|`[^`\n]+`|!\[[^\]]*\]\([^)]*\)|\[[^\]]*\]\([^)]*\))/g;

function transformProse(markdown: string, fn: (segment: string) => string): string {
  return markdown
    .split(SPLIT_PROTECTED)
    .map((part, i) => (i % 2 === 1 ? part : fn(part)))
    .join("");
}

/** Link well-formed biomedical registry/database identifiers to their official reader pages. */
export function linkBioIds(markdown: string): string {
  return transformProse(markdown, (seg) => {
    let out = seg;
    // ClinicalTrials.gov NCT IDs (e.g. NCT04862780, **NCT04862780**)
    out = out.replace(/(?<![A-Za-z0-9/])(NCT\d{8})(?!\d)/g, "[$1](https://clinicaltrials.gov/study/$1)");
    // PubMed Central IDs (e.g. PMC13528838)
    out = out.replace(/(?<![A-Za-z0-9/])(PMC\d{6,9})(?!\d)/g, "[$1](https://pmc.ncbi.nlm.nih.gov/articles/$1/)");
    // ChEMBL compound/target IDs (e.g. CHEMBL25)
    out = out.replace(/(?<![A-Za-z0-9/])(CHEMBL\d{2,9})(?!\d)/gi, (_, id: string) => {
      const up = id.toUpperCase();
      return `[${up}](https://www.ebi.ac.uk/chembl/compound_report_card/${up}/)`;
    });
    // Explicit UniProt accession mentions (e.g. UniProt: P00533, **UniProt P04637**)
    out = out.replace(
      /(?<![A-Za-z0-9/])(UniProt(?:\*\*|\*)?[:：\s]+(?:\*\*|\*)?)([OPQ][0-9][A-Z0-9]{3}[0-9]|[A-NR-Z][0-9](?:[A-Z][A-Z0-9]{2}[0-9]){1,2})(?![A-Za-z0-9])/g,
      (_, prefix: string, acc: string) => `${prefix}[${acc}](https://www.uniprot.org/uniprotkb/${acc}/entry)`,
    );
    // Explicit PDB ID mentions, including comma/Chinese-enumeration lists (e.g. PDB 1TUP、2OCJ、7DHZ、7B4E)
    out = out.replace(
      /(?<![A-Za-z0-9/])(PDB(?:\*\*|\*)?[:：\s]+)((?:(?:\*\*|\*)?[0-9][A-Za-z0-9]{3}(?:\*\*|\*)?(?:\s*[,，、/]\s*)?)+)/g,
      (_, prefix: string, list: string) => {
        const linked = list.replace(/(?<![A-Za-z0-9])([0-9][A-Za-z0-9]{3})(?![A-Za-z0-9])/g, (__, id: string) => {
          const up = id.toUpperCase();
          return `[${up}](https://www.rcsb.org/structure/${up})`;
        });
        return `${prefix}${linked}`;
      },
    );
    // arXiv IDs (e.g. arXiv:2401.12345)
    out = out.replace(
      /(?<![A-Za-z0-9/])arXiv[:：\s]*(\d{4}\.\d{4,5}(?:v\d+)?)(?!\d)/gi,
      (_, id: string) => `[arXiv:${id}](https://arxiv.org/abs/${id})`,
    );
    return out;
  });
}

function escapeRe(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/** Turn plain-text or exact backticked mentions of generated result filenames into clickable `artifact://` links. */
export function linkArtifactsInMarkdown(markdown: string, names: string[]): string {
  const unique = [...new Set(names.filter((n) => n && n.length >= 4))].sort((a, b) => b.length - a.length);
  if (unique.length === 0) return markdown;
  const canonicalByLower = new Map(unique.map((n) => [n.toLowerCase(), n]));
  const re = new RegExp(`(?<![A-Za-z0-9_./\\\\-])(${unique.map(escapeRe).join("|")})(?![A-Za-z0-9_.-])`, "g");
  return markdown
    .split(SPLIT_PROTECTED)
    .map((part, i) => {
      if (i % 2 === 1) {
        // Inline code spans matching a real deliverable filename (with optional ./ or work/ prefix) become clickable file chips.
        if (part.startsWith("`") && part.endsWith("`") && !part.startsWith("```")) {
          const inner = part.slice(1, -1).trim();
          const cleaned = inner.replace(/^(?:\.\/|\.\\|work[\\/])/, "");
          const base = cleaned.split(/[\\/]/).pop() ?? cleaned;
          const matched = canonicalByLower.get(cleaned.toLowerCase()) ?? canonicalByLower.get(base.toLowerCase());
          if (matched) return `[${matched}](artifact://${encodeURIComponent(matched)})`;
        }
        return part;
      }
      return part.replace(re, (_, name: string) => `[${name}](artifact://${encodeURIComponent(name)})`);
    })
    .join("");
}

/** True when `markdown` already embeds `filename` via Markdown image syntax `![...](...filename...)`. */
export function hasMarkdownImage(markdown: string, filename: string): boolean {
  if (!filename) return false;
  const re = new RegExp(`!\\[[^\\]]*\\]\\([^)]*${escapeRe(filename)}[^)]*\\)`);
  return re.test(markdown);
}

const TRAILING_FILE_LABEL =
  /^\s*(?:\*\*|__)?(?:结果|生成|输出|导出|产出|交付)?(?:文件|产出文件|结果文件|附件|Files?|Output\s+files?|Generated\s+files?|Deliverables?)(?:\*\*|__)?\s*[：:]\s*.+$/i;
const TRAILING_BARE_FILE =
  /^\s*(?:[-*•]\s*)?(?:`[^`\n]+`|\[[^\]]+\]\([^)]+\)|[^\s,;；]+(?:\.[a-z0-9]{2,5}))\s*(?:[（(][^）)\n]{1,32}[）)])?\s*[。；;,.，、]?\s*$/i;

/**
 * Strip a redundant trailing plain-text filename list (e.g. `文件：a.png (300 dpi)；b.csv。`)
 * when `DeliverableBar` is already rendering clickable file cards for those artifacts below the answer.
 * Only removes trailing lines/bullets that actually reference at least one delivered artifact filename.
 */
export function stripTrailingFileList(markdown: string, artifactNames: string[]): string {
  const names = artifactNames.filter((n) => n && n.length >= 3);
  if (names.length === 0) return markdown;
  const lowerNames = names.map((n) => n.toLowerCase());
  const mentionsArtifact = (line: string) => {
    const low = line.toLowerCase();
    return lowerNames.some((n) => low.includes(n));
  };

  const lines = markdown.split(/\r?\n/);
  let end = lines.length;
  while (end > 0 && lines[end - 1].trim() === "") end -= 1;

  let removedAny = false;
  let scan = end;
  // Walk backwards across a short trailing file-list block (label line + optional wrapped bare filenames)
  while (scan > 0) {
    const cur = lines[scan - 1];
    if (cur.trim() === "") {
      if (!removedAny) break;
      scan -= 1;
      continue;
    }
    if (TRAILING_FILE_LABEL.test(cur) && (mentionsArtifact(cur) || removedAny)) {
      scan -= 1;
      removedAny = true;
      break;
    }
    if (TRAILING_BARE_FILE.test(cur) && mentionsArtifact(cur)) {
      scan -= 1;
      removedAny = true;
      continue;
    }
    // Wrapped continuation line of a label like `destiny_breast03_efficacy_summary.csv。`
    if (scan >= 2 && TRAILING_FILE_LABEL.test(lines[scan - 2]) && mentionsArtifact(cur) && cur.length < 180) {
      scan -= 1;
      removedAny = true;
      continue;
    }
    break;
  }

  // Never leave a standalone bare-filename bullet block orphaned unless preceded by a label or clearly just filenames
  if (!removedAny) return markdown;
  const kept = lines.slice(0, scan);
  while (kept.length > 0 && kept[kept.length - 1].trim() === "") kept.pop();
  return kept.join("\n");
}
