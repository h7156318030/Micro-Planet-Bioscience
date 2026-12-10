/** Citation chips are written by `numberCitations` as `[\[n\]](href "title")`. Pure, so web/tests can check the repeat removal. */

// One chip: its number is group 2 of the pattern below. The title may hold one level of brackets, e.g. "(not in this run's tool output)".
const SAME_TWICE = /(\[\\\[(\d+)\\\]\]\((?:[^()]|\([^)]*\))*\))([\s*_;；,，、/·|]*)\[\\\[\2\\\]\]\((?:[^()]|\([^)]*\))*\)/g;

/**
 * The same source named twice in a row (**PMID 123**; PubMed 123, or a PMID, its link and its DOI) is one chip, not several.
 * What lies between the two goes, except emphasis marks: they stay so a bold span is never left open, and an emphasis pair
 * that ends up empty is removed.
 */
export function collapseRepeatedChips(markdown: string): string {
  let out = markdown;
  // Each pass removes one repeat in a run; a run of three needs two passes.
  for (let i = 0; i < 8; i++) {
    const next = out.replace(SAME_TWICE, (_all, chip: string, _n: string, between: string) => chip + between.replace(/[^*_]/g, ""));
    if (next === out) break;
    out = next;
  }
  return out.replace(/(\*\*|__)\s*\1/g, "");
}
