"use client";

import { useState, type FormEvent } from "react";
import { useI18n } from "@/lib/i18n";
import { ArtifactDetail } from "@/components/results/artifact-detail";
import { FilePreview } from "@/components/results/file-preview";
import { ResultsPanel } from "@/components/results/results-panel";
import { SourceList } from "@/components/shell/side-panel";
import { useLeaveFull, type Size } from "@/components/ui/expandable";
import type { Artifact } from "@/lib/api";
import type { ArtifactGroup } from "@/lib/artifact-groups";
import type { Source } from "@/lib/citations";
import type { PanelId } from "@/components/shell/layout-menu";

/** "files" is the list of results; a result file opened is "file:<path>"; Sources, Skills and tools and the Browser are tabs that the View menu switches on. */
type Tab = string;
const FILE = "file:";

/** The right panel, as in AIPOCH Open-Science and most agents: a row of tabs. Files (the list of results) is always there; every result file that is opened gets its own closable
 *  tab, and several can be open at once. Sources, Skills and tools and the Browser are tabs only when the View menu switches them on (they are off to begin with). The header's
 *  侧栏 button shows or hides the whole panel. */
export function RightColumn({
  visible,
  activeId,
  artifacts,
  artifactGroups,

  ledger,
  answerText,
  knowHow,
  hasToolsEvent,
  tools,
  openFiles,
  activeTab,
  onActiveTab,
  onOpenArtifact,
  onViewSource,
  onDetails,
  onRefresh,
  onCloseFile,
  className = "",
  panels,
}: {
  visible: boolean;
  activeId: string | null;
  artifacts: Artifact[];
  /** The same files grouped by the task that made them (the Files tab's default view). */
  artifactGroups?: ArtifactGroup[];
  running: boolean;
  ledger: Source[];
  answerText: string;
  knowHow: string[];
  hasToolsEvent: boolean;
  tools: string[] | null;
  /** The result files opened as tabs, in the order they were opened. */
  openFiles: Artifact[];
  activeTab: Tab;
  onActiveTab: (tab: Tab) => void;
  onOpenArtifact: (a: Artifact) => void;
  onViewSource: (a: Artifact) => void;
  /** Open a file's versions, provenance and comments (in its own tab, under the file). */
  onDetails: (a: Artifact) => void;
  onRefresh?: () => void;
  onCloseFile: (path: string) => void;
  className?: string;
  /** The switches of the layout menu: which tabs of this panel are shown. */
  panels: Record<PanelId, boolean>;
}) {
  const { t } = useI18n();
  const tab = activeTab;
  const setTab = onActiveTab;
  const [detailsOf, setDetailsOf] = useState<string | null>(null); // the open file whose versions, provenance and comments are shown under its tab

  const [size, setSize] = useState<Size>("normal");
  useLeaveFull(size === "full" && visible && Boolean(activeId), () => setSize("normal")); // a hidden panel takes no keys

  if (!visible || !activeId) return null;

  const base: [Tab, string][] = [
    ...(panels.results ? [["files", `${t("Files")}${artifacts.filter((a) => a.role !== "intermediate").length ? ` ${artifacts.filter((a) => a.role !== "intermediate").length}` : ""}`] as [Tab, string]] : []),
    ...(panels.browser ? [["browser", t("Browser")] as [Tab, string]] : []),
    ...(panels.sources ? [["sources", `${t("Sources")}${ledger.filter((x) => x.reader).length ? ` ${ledger.filter((x) => x.reader).length}` : ""}`] as [Tab, string]] : []),
    ...(panels.skills ? [["skills", t("Skills and tools")] as [Tab, string]] : []),
  ];
  const tabs: [Tab, string][] = [...base, ...openFiles.map((f) => [FILE + f.path, f.name] as [Tab, string])];
  // A tab that is not there (switched off in the View menu, or a file closed) falls back to the first one still shown.
  const current: Tab | null = tabs.some(([id]) => id === tab) ? tab : (tabs[0]?.[0] ?? null);
  const noTabs = tabs.length === 0;
  const currentFile = current?.startsWith(FILE) ? (openFiles.find((f) => FILE + f.path === current) ?? null) : null;
  const close = (id: Tab) => {
    if (!id.startsWith(FILE)) return;
    onCloseFile(id.slice(FILE.length));
    if (detailsOf === id.slice(FILE.length)) setDetailsOf(null);
  };

  return (
    <>
    {size !== "normal" && <div aria-hidden="true" className={`hidden lg:block ${className}`} />/* keeps the panel's column while it floats over the page */}
    <aside
      className={
        size === "full"
          ? "fixed inset-0 z-[60] flex min-h-0 flex-col overflow-hidden bg-panel"
          : size === "wide"
            ? `fixed inset-y-0 right-0 z-40 flex w-[min(100vw,max(66vw,40rem))] min-h-0 flex-col overflow-hidden border-l border-line bg-panel shadow-2xl ${className}`
            : `hidden min-h-0 flex-col overflow-hidden border-l border-line bg-panel lg:flex ${className}`
      }
      aria-label={t("Side panel")}
    >
      <div className="flex shrink-0 items-center border-b border-line">
      <div role="tablist" aria-label={t("Side panel")} className="flex min-w-0 flex-1 items-center gap-1 overflow-x-auto px-2 py-1.5 text-xs">
        {tabs.map(([id, label]) => (
          <span key={id} className={`flex shrink-0 items-center gap-1 rounded-md px-2 py-1 ${current === id ? "bg-card text-ink shadow-sm" : "text-soft hover:text-ink"}`}>
            <button type="button" role="tab" aria-selected={current === id} onClick={() => setTab(id)} title={label} className="max-w-[12rem] truncate">
              {label}
            </button>
            {id.startsWith(FILE) && (
              <button type="button" onClick={() => close(id)} aria-label={t("Close {name}", { name: label })} className="leading-none text-soft hover:text-ink">
                ×
              </button>
            )}
          </span>
        ))}
      </div>
      <div className="flex shrink-0 items-center gap-1 px-2 text-xs">
        {size !== "full" && (
          <button type="button" aria-pressed={size === "wide"} onClick={() => setSize(size === "wide" ? "normal" : "wide")} className="rounded-md border border-line px-2 py-1 text-soft hover:border-accent hover:text-ink">
            {size === "wide" ? t("Narrow") : `⤢ ${t("Widen")}`}
          </button>
        )}
        <button type="button" aria-pressed={size === "full"} onClick={() => setSize(size === "full" ? "normal" : "full")} className="rounded-md border border-line px-2 py-1 text-soft hover:border-accent hover:text-ink">
          {size === "full" ? t("Leave full screen") : `⛶ ${t("Full screen")}`}
        </button>
      </div>
      </div>
      <div className={`min-h-0 flex-1 ${currentFile ? "overflow-hidden" : "overflow-y-auto p-3"} ${current === "browser" ? "flex flex-col overflow-hidden" : ""}`}>
        {noTabs && <p className="text-sm text-soft">{t("Every tab of this panel is switched off in the layout menu.")}</p>}
        {current === "files" && <ResultsPanel artifacts={artifacts} groups={artifactGroups} onOpen={onOpenArtifact} onViewSource={onViewSource} onDetails={(a) => { onDetails(a); setDetailsOf(a.path); }} onRefresh={onRefresh} />}
        {current === "browser" && <BrowserTab />}
        {current === "sources" && <SourceList ledger={ledger} answer={answerText} />}
        {current === "skills" && (
          <div className="space-y-4 text-sm">
            <div>
              <div className="mb-1 text-xs text-soft">{t("Skills and know-how used")}</div>
              {hasToolsEvent ? (
                knowHow.length ? (
                  <ul className="space-y-1">
                    {knowHow.map((k) => (
                      <li key={k}>· {k}</li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-soft">{t("No matching skills this time.")}</p>
                )
              ) : (
                <p className="text-soft">{t("Shown once the task starts.")}</p>
              )}
            </div>
            <div>
              <div className="mb-1 text-xs text-soft">{t("Tools selected")}</div>
              {tools ? (
                <ul className="flex flex-wrap gap-1.5">
                  {tools.map((x) => (
                    <li key={x} className="rounded-md bg-codebg px-2 py-0.5 font-mono text-xs">
                      {x}
                    </li>
                  ))}
                  {tools.length === 0 && <li className="text-soft">{t("No specialised tools selected")}</li>}
                </ul>
              ) : (
                <p className="text-soft">{t("Shown once the task starts.")}</p>
              )}
            </div>
          </div>
        )}
        {currentFile &&
          (detailsOf === currentFile.path ? (
            <div className="h-full overflow-y-auto p-3">
              <ArtifactDetail conversationId={activeId} path={currentFile.path} name={currentFile.name} onClose={() => setDetailsOf(null)} />
            </div>
          ) : (
            <FilePreview
              key={currentFile.path}
              inline
              conversationId={activeId}
              files={[currentFile]}
              index={0}
              onIndex={() => undefined}
              onClose={() => close(FILE + currentFile.path)}
              onDetails={() => setDetailsOf(currentFile.path)}
            />
          ))}
      </div>
    </aside>
    </>
  );
}

/** A page shown inside the panel. Only HTTPS addresses are loaded; sites that refuse embedding can still be opened in a new tab. */
function BrowserTab() {
  const { t } = useI18n();
  const [draft, setDraft] = useState("");
  const [current, setCurrent] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const go = (event: FormEvent) => {
    event.preventDefault();
    const value = draft.trim();
    let parsed: URL | null = null;
    try {
      parsed = new URL(value.includes("://") ? value : `https://${value}`);
    } catch {
      parsed = null;
    }
    if (!parsed || parsed.protocol !== "https:") {
      setCurrent(null);
      setError(t("Only HTTPS pages can be previewed here."));
      return;
    }
    setError(null);
    setCurrent(parsed.href);
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-2">
      <form onSubmit={go} className="flex items-center gap-2">
        <input
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          placeholder="https://"
          aria-label={t("Address")}
          className="min-w-0 flex-1 rounded-lg border border-line bg-card px-3 py-1.5 text-sm outline-none focus:border-accent"
        />
        <button type="submit" className="shrink-0 rounded-lg border border-line bg-card px-3 py-1.5 text-sm hover:border-accent">
          {t("Go")}
        </button>
        {current && (
          <a
            href={current}
            target="_blank"
            rel="noopener noreferrer"
            className="shrink-0 rounded-lg border border-line bg-card px-3 py-1.5 text-sm hover:border-accent"
          >
            {t("Open in a new tab")}
          </a>
        )}
      </form>
      {error && (
        <p role="alert" className="text-xs text-warn">
          {error}
        </p>
      )}
      {current ? (
        <iframe
          key={current}
          src={current}
          title={current}
          sandbox="allow-scripts allow-forms allow-popups"
          referrerPolicy="no-referrer"
          className="min-h-[360px] flex-1 rounded-lg border border-line bg-card"
        />
      ) : (
        <p className="text-sm text-soft">
          {t("Enter an HTTPS address to show the page here. Some sites do not allow embedding; use Open in a new tab for those.")}
        </p>
      )}
    </div>
  );
}
