"use client";

import { paperExportUrl, type ExportFormat } from "@/lib/api";
import { Card } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

const FORMATS: { id: ExportFormat; name: string; use: string; file: string }[] = [
  { id: "apa", name: "APA 7", use: "Psychology, social science and many life-science journals. Alphabetical: Author, A. B. (year). Title. Journal. https://doi.org/…", file: "references-apa.txt" },
  { id: "ieee", name: "IEEE", use: "Engineering and computing journals. A numbered list: [1] A. B. Author, “Title,” Journal, year, doi: …", file: "references-ieee.txt" },
  { id: "vancouver", name: "Vancouver (NLM)", use: "Medical and biomedical journals. A numbered list: 1. Author AB. Title. Journal. Year. doi:…", file: "references-vancouver.txt" },
  { id: "harvard", name: "Harvard", use: "Alphabetical: Author, A.B. (year) ‘Title’, Journal. Available at: https://doi.org/…", file: "references-harvard.txt" },
  { id: "gbt", name: "GB/T 7714-2015", use: "Chinese journals and theses. A numbered list: [1] Authors. Title[J]. Journal, year.", file: "references-gbt.txt" },
  { id: "bibtex", name: "BibTeX", use: "LaTeX documents and reference managers that read .bib files.", file: "references.bib" },
  { id: "ris", name: "RIS", use: "EndNote, Zotero and Mendeley import files.", file: "references.ris" },
  { id: "csl", name: "CSL-JSON", use: "Citation processors that take CSL data. Pick the style (APA, Vancouver, MLA …) in that software.", file: "references.json" },
];

/** 引文样式: the formats the library exports its papers in. Styles such as APA and MLA are not formatted inside this app; the data
 *  is given in a standard form so a citation manager applies the style. */
export function CitationStyles() {
  const { t } = useI18n();
  return (
    <div className="space-y-6">
      <Card title={t("Citation formats")} hint={t("Download all your papers in one format. Each format opens in the citation manager or document you use.")}>
        <ul className="divide-y divide-line">
          {FORMATS.map((f) => (
            <li key={f.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
              <div className="min-w-0">
                <div className="text-sm font-medium">{f.name}</div>
                <div className="text-xs text-ink-2">{t(f.use)}</div>
              </div>
              <a href={paperExportUrl(f.id)} download={f.file} className="rounded-md border border-line px-3 py-1.5 text-sm hover:border-accent">
                {t("Download")}
              </a>
            </li>
          ))}
        </ul>
      </Card>
      <p className="text-xs text-soft">
        {t("The library keeps no volume, issue or page numbers, so formatted lists leave them out. Check them against the journal's rules. For other styles (MLA, Nature …), use CSL-JSON in a citation manager.")}
      </p>
    </div>
  );
}
